#!/usr/bin/env python3
"""Validate portability/manifests and build deterministic Claude.ai-ready skill ZIPs."""

from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILLS_DIR = ROOT / "skills"
DIST_DIR = ROOT / "dist"

ALLOWED_FRONTMATTER_KEYS = {
    "name",
    "description",
    "license",
    "compatibility",
    "metadata",
    "allowed-tools",
}

FORBIDDEN_SUBSTRINGS = (
    "gstatic.com/antigravity",
    "$HOME/.gemini/skills",
    "/home/antigravity/upload",
)

IGNORED_HOOK_CLASSES = {
    "bg-btn",
    "speed-btn",
    "zoom-btn",
    "tile-btn",
    "style-btn",
    "cam-btn",
    "pixelated",
    "standalone-theme",
    "light",
}

MANIFEST_FILES = (
    ".antigravity-plugin/plugin.json",
    ".claude-plugin/plugin.json",
    ".claude-plugin/marketplace.json",
    "gemini-extension.json",
)


def parse_frontmatter(text: str) -> dict[str, str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("Missing opening YAML frontmatter delimiter '---'")
    end_idx = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end_idx = i
            break
    if end_idx is None:
        raise ValueError("Missing closing YAML frontmatter delimiter '---'")

    data: dict[str, str] = {}
    current_key: str | None = None
    for raw in lines[1:end_idx]:
        if not raw.strip() or raw.strip().startswith("#"):
            continue
        if raw.startswith((" ", "\t")) and current_key is not None:
            data[current_key] = (data[current_key] + " " + raw.strip()).strip()
            continue
        if ":" not in raw:
            raise ValueError(f"Invalid YAML frontmatter line: {raw!r}")
        key, val = raw.split(":", 1)
        key = key.strip()
        val = val.strip()
        if val in (">", ">-", "|", "|-"):
            val = ""
        elif (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
            val = val[1:-1]
        data[key] = val
        current_key = key
    return data


def _extract_css_classes(html: str) -> set[str]:
    cls: set[str] = set()
    parts = html.split("<script>", 1)
    html_part = parts[0]
    js_part = parts[1] if len(parts) > 1 else ""

    for m in re.finditer(r'class="([^"]+)"', html_part):
        cls.update(m.group(1).split())
    for m in re.finditer(r'className\s*=\s*"([^"]+)"', js_part):
        cls.update(m.group(1).split())
    for m in re.finditer(r"className\s*=\s*`([^`]+)`", js_part):
        val = m.group(1)
        static = re.sub(r"\$\{[^}]+\}", " ", val)
        cls.update(static.split())
        for inner in re.findall(r"\$\{([^}]+)\}", val):
            for lit in re.findall(r'["\']([^"\']+)["\']', inner):
                cls.update(lit.split())
    for m in re.finditer(r"classList\.(?:add|remove|toggle)\(([^)]+)\)", js_part):
        for lit in re.findall(r'["\']([^"\']+)["\']', m.group(1)):
            cls.update(lit.split())
    for m in re.finditer(r'class="([^"]+)"', js_part):
        cls.update(m.group(1).split())
    return {c for c in cls if c and c not in ("+", ">", "<", "?", ":")}


def _css_selector_unescape(raw: str) -> str:
    return re.sub(r"\\(.)", r"\1", raw)


def _extract_defined_classes(style_text: str) -> set[str]:
    defined: set[str] = set()
    # Grab selectors before '{'
    for block in re.finditer(r"([^{}]+)\{", style_text):
        sel = block.group(1)
        if "@" in sel:
            continue
        # Match class tokens allowing backslash escapes
        for m in re.finditer(r"\.((?:\\.|[A-Za-z0-9_-])+)", sel):
            defined.add(_css_selector_unescape(m.group(1)))
    return defined


def validate_all() -> list[Path]:
    errors: list[str] = []

    # 1. Validate root JSON manifests
    parsed_manifests: dict[str, dict] = {}
    for rel in MANIFEST_FILES:
        path = ROOT / rel
        if not path.is_file():
            errors.append(f"Missing manifest: {rel}")
            continue
        try:
            parsed_manifests[rel] = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f"Invalid JSON in {rel}: {exc}")

    cp = parsed_manifests.get(".claude-plugin/plugin.json")
    mp = parsed_manifests.get(".claude-plugin/marketplace.json")
    if cp and mp:
        plugins = mp.get("plugins", [])
        if not plugins or plugins[0].get("name") != cp.get("name"):
            errors.append(
                "marketplace.json plugins[0].name must match .claude-plugin/plugin.json name"
            )

    # 2. Validate every skill directory
    skill_dirs = sorted(p for p in SKILLS_DIR.iterdir() if p.is_dir())
    if not skill_dirs:
        errors.append("No skill directories found under skills/")

    for sdir in skill_dirs:
        skill_md = sdir / "SKILL.md"
        if not skill_md.is_file():
            errors.append(f"Missing {skill_md.relative_to(ROOT)}")
            continue
        try:
            fm = parse_frontmatter(skill_md.read_text(encoding="utf-8"))
        except ValueError as exc:
            errors.append(f"{skill_md.relative_to(ROOT)}: {exc}")
            continue

        bad_keys = sorted(set(fm.keys()) - ALLOWED_FRONTMATTER_KEYS)
        if bad_keys:
            errors.append(f"{sdir.name}/SKILL.md has disallowed frontmatter key(s): {bad_keys}")
        if fm.get("name") != sdir.name:
            errors.append(f"{sdir.name}/SKILL.md name {fm.get('name')!r} != directory {sdir.name!r}")
        desc = fm.get("description", "")
        if not (1 <= len(desc) <= 1024):
            errors.append(f"{sdir.name}/SKILL.md description length {len(desc)} not in 1..1024")
        compat = fm.get("compatibility", "")
        if compat and len(compat) > 500:
            errors.append(f"{sdir.name}/SKILL.md compatibility length {len(compat)} > 500")

        # 3. Scan markdown & HTML template for forbidden host-specific strings
        scan_targets = [skill_md]
        refs_dir = sdir / "references"
        if refs_dir.is_dir():
            scan_targets.extend(sorted(refs_dir.glob("*.md")))
        tmpl = sdir / "assets" / "player_template.html"
        if tmpl.is_file():
            scan_targets.append(tmpl)

        for target in scan_targets:
            content = target.read_text(encoding="utf-8")
            for bad in FORBIDDEN_SUBSTRINGS:
                if bad in content:
                    errors.append(f"Forbidden string {bad!r} in {target.relative_to(ROOT)}")

        # 4. Verify CSS class coverage inside assets/player_template.html
        if tmpl.is_file():
            html = tmpl.read_text(encoding="utf-8")
            m_style = re.search(r"<style>(.*?)</style>", html, re.DOTALL)
            if not m_style:
                errors.append(f"Missing inline <style> in {tmpl.relative_to(ROOT)}")
            else:
                used = _extract_css_classes(html) - IGNORED_HOOK_CLASSES
                defined = _extract_defined_classes(m_style.group(1))
                missing = sorted(used - defined)
                if missing:
                    errors.append(
                        f"{tmpl.relative_to(ROOT)} missing CSS rule(s) for: {', '.join(missing)}"
                    )

    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        raise SystemExit(1)

    print(f"Validation passed: {len(MANIFEST_FILES)} manifests, {len(skill_dirs)} skills.")
    return skill_dirs


def should_skip(path: Path) -> bool:
    for part in path.parts:
        if part in ("__pycache__", ".git", ".pytest_cache"):
            return True
    return path.name == ".DS_Store" or path.suffix == ".pyc"


def build_zip(skill_dir: Path, out_zip: Path) -> int:
    files = sorted(
        p for p in skill_dir.rglob("*") if p.is_file() and not should_skip(p.relative_to(skill_dir))
    )
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for f in files:
            rel = f.relative_to(skill_dir).as_posix()
            arcname = f"{skill_dir.name}/{rel}"
            zi = zipfile.ZipInfo(arcname, date_time=(2026, 1, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            mode = 0o755 if f.suffix == ".py" else 0o644
            zi.external_attr = mode << 16
            zf.writestr(zi, f.read_bytes())

    # Verify archive structure
    with zipfile.ZipFile(out_zip, "r") as zf:
        names = zf.namelist()
        expected_entry = f"{skill_dir.name}/SKILL.md"
        if expected_entry not in names:
            raise ValueError(f"{out_zip.name} missing required top-level entry {expected_entry}")
        for n in names:
            if not n.startswith(f"{skill_dir.name}/"):
                raise ValueError(f"{out_zip.name} has non-scoped root entry: {n}")
            if "__pycache__" in n or n.endswith(".pyc") or n.endswith(".DS_Store"):
                raise ValueError(f"{out_zip.name} contains unwanted file: {n}")
    return len(files)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate manifests/skills and package ZIP releases.")
    parser.add_argument("--check", action="store_true", help="Run validations only without creating ZIPs")
    args = parser.parse_args(argv)

    skill_dirs = validate_all()
    if args.check:
        return 0

    for sdir in skill_dirs:
        out_zip = DIST_DIR / f"{sdir.name}.zip"
        count = build_zip(sdir, out_zip)
        print(f"Packaged: {out_zip.relative_to(ROOT)} ({count} files, {out_zip.stat().st_size} B)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
