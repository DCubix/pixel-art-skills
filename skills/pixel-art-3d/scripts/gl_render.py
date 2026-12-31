#!/usr/bin/env python3
"""Headless OpenGL ES 2.0 renderer via Python ctypes (libEGL.so.1 + libGLESv2.so.2).

Uses EGL_PLATFORM_SURFACELESS_MESA + FBO (falling back to EGL pbuffer surface if needed)
and shares exact GLSL ES 1.00 shaders with the inline WebGL 1.0 HTML player.
"""

from __future__ import annotations

import ctypes
import math
import os
from typing import Any

from PIL import Image, ImageDraw

from p3d_core import (
    CompiledModel,
    Mat4,
    Vec3,
    compute_model_bounds,
    evaluate_pose,
    mat3_normal_from_mat4,
    mat4_from_trs,
    mat4_look_at,
    mat4_mul,
    mat4_perspective,
    v_len,
    v_sub,
)

# EGL constants
EGL_PLATFORM_SURFACELESS_MESA = 0x31DD
EGL_NO_DISPLAY = ctypes.c_void_p(0)
EGL_NO_CONTEXT = ctypes.c_void_p(0)
EGL_NO_SURFACE = ctypes.c_void_p(0)
EGL_SURFACE_TYPE = 0x3033
EGL_PBUFFER_BIT = 0x0001
EGL_RED_SIZE = 0x3024
EGL_GREEN_SIZE = 0x3023
EGL_BLUE_SIZE = 0x3022
EGL_ALPHA_SIZE = 0x3021
EGL_DEPTH_SIZE = 0x3025
EGL_RENDERABLE_TYPE = 0x3040
EGL_OPENGL_ES2_BIT = 0x0004
EGL_NONE = 0x3038
EGL_WIDTH = 0x3057
EGL_HEIGHT = 0x3056
EGL_CONTEXT_CLIENT_VERSION = 0x3098
EGL_OPENGL_ES_API = 0x30A0

# GLES 2.0 constants
GL_COLOR_BUFFER_BIT = 0x4000
GL_DEPTH_BUFFER_BIT = 0x0100
GL_DEPTH_TEST = 0x0B71
GL_CULL_FACE = 0x0B44
GL_FRONT = 0x0404
GL_BACK = 0x0405
GL_BLEND = 0x0BE2
GL_SRC_ALPHA = 0x0302
GL_ONE_MINUS_SRC_ALPHA = 0x0303
GL_POLYGON_OFFSET_FILL = 0x8037
GL_TEXTURE_2D = 0x0DE1
GL_TEXTURE0 = 0x84C0
GL_TEXTURE1 = 0x84C1
GL_TEXTURE_MIN_FILTER = 0x2801
GL_TEXTURE_MAG_FILTER = 0x2800
GL_TEXTURE_WRAP_S = 0x2802
GL_TEXTURE_WRAP_T = 0x2803
GL_NEAREST = 0x2600
GL_CLAMP_TO_EDGE = 0x812F
GL_RGBA = 0x1908
GL_UNSIGNED_BYTE = 0x1401
GL_UNSIGNED_INT = 0x1405
GL_UNSIGNED_SHORT = 0x1403
GL_FLOAT = 0x1406
GL_TRIANGLES = 0x0004
GL_LINES = 0x0001
GL_TRIANGLE_FAN = 0x0006
GL_VERTEX_SHADER = 0x8B31
GL_FRAGMENT_SHADER = 0x8B30
GL_COMPILE_STATUS = 0x8B81
GL_LINK_STATUS = 0x8B82
GL_FRAMEBUFFER = 0x8D40
GL_RENDERBUFFER = 0x8D41
GL_COLOR_ATTACHMENT0 = 0x8CE0
GL_DEPTH_ATTACHMENT = 0x8D00
GL_DEPTH_COMPONENT16 = 0x81A5
GL_DEPTH_COMPONENT24_OES = 0x81A6
GL_FRAMEBUFFER_COMPLETE = 0x8CD5
GL_UNPACK_ALIGNMENT = 0x0CF5
GL_PACK_ALIGNMENT = 0x0D05


# ---------------------------------------------------------------------------
# GLSL ES 1.00 Shaders (Exact Parity with Inline WebGL 1.0 Player)
# ---------------------------------------------------------------------------

MAIN_VERT = b"""
attribute vec3 aPos;
attribute vec3 aNorm;
attribute vec2 aUv;
uniform mat4 uModel;
uniform mat4 uViewProj;
uniform mat3 uNormalMat;
varying vec3 vNorm;
varying vec2 vUv;
void main() {
    vec4 wp = uModel * vec4(aPos, 1.0);
    vNorm = normalize(uNormalMat * aNorm);
    vUv = aUv;
    gl_Position = uViewProj * wp;
}
"""

MAIN_FRAG = b"""
precision mediump float;
uniform sampler2D uTex;
uniform sampler2D uEmissiveTex;
uniform float uHasEmissive;
uniform float uAlphaMask;
uniform int uStyle;
uniform float uGrayscale;
uniform vec3 uKeyDir;
varying vec3 vNorm;
varying vec2 vUv;
void main() {
    vec4 tex = texture2D(uTex, vUv);
    if (uAlphaMask > 0.5 && tex.a < 0.5) {
        discard;
    }
    vec3 em = uHasEmissive > 0.5 ? texture2D(uEmissiveTex, vUv).rgb : vec3(0.0);
    float isEm = max(em.r, max(em.g, em.b));
    vec3 n = normalize(vNorm);
    if (!gl_FrontFacing) {
        n = -n;
    }
    vec3 rgb = tex.rgb;
    if (isEm > 0.02) {
        rgb = max(rgb, em);
    } else if (uStyle == 0) {
        float ndl = max(dot(n, normalize(uKeyDir)), 0.0);
        float hemi = 0.5 + 0.5 * n.y;
        vec3 amb = mix(vec3(0.36, 0.34, 0.44), vec3(0.62, 0.65, 0.72), hemi);
        float rim = pow(max(0.0, 1.0 - abs(n.z)), 2.5) * 0.14;
        vec3 lit = amb * 0.78 + vec3(0.56, 0.54, 0.48) * ndl + vec3(0.18, 0.22, 0.28) * rim;
        rgb = clamp(rgb * lit, 0.0, 1.0);
    } else if (uStyle == 2) {
        float ndl = dot(n, normalize(uKeyDir));
        float band = ndl > 0.42 ? 1.06 : (ndl > 0.0 ? 0.80 : 0.56);
        rgb = clamp(rgb * band, 0.0, 1.0);
    }
    if (uGrayscale > 0.5) {
        float l = dot(rgb, vec3(0.2126, 0.7152, 0.0722));
        rgb = vec3(l, l, l);
    }
    gl_FragColor = vec4(rgb, tex.a);
}
"""

OUTLINE_VERT = b"""
attribute vec3 aPos;
attribute vec3 aOutlineNorm;
uniform mat4 uMVP;
uniform float uOutlineWidth;
void main() {
    vec3 extruded = aPos + aOutlineNorm * uOutlineWidth;
    gl_Position = uMVP * vec4(extruded, 1.0);
}
"""

OUTLINE_FRAG = b"""
precision mediump float;
uniform vec4 uColor;
void main() {
    gl_FragColor = uColor;
}
"""

FLAT_VERT = b"""
attribute vec3 aPos;
uniform mat4 uMVP;
void main() {
    gl_Position = uMVP * vec4(aPos, 1.0);
}
"""

FLAT_FRAG = b"""
precision mediump float;
uniform vec4 uColor;
void main() {
    gl_FragColor = uColor;
}
"""


def _load_gl_libs() -> tuple[ctypes.CDLL, ctypes.CDLL]:
    egl = ctypes.CDLL("libEGL.so.1")
    gles = ctypes.CDLL("libGLESv2.so.2")

    # EGL prototypes
    egl.eglGetPlatformDisplay.restype = ctypes.c_void_p
    egl.eglGetPlatformDisplay.argtypes = [ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
    egl.eglGetDisplay.restype = ctypes.c_void_p
    egl.eglGetDisplay.argtypes = [ctypes.c_void_p]
    egl.eglInitialize.restype = ctypes.c_uint
    egl.eglInitialize.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int)]
    egl.eglChooseConfig.restype = ctypes.c_uint
    egl.eglChooseConfig.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_void_p), ctypes.c_int, ctypes.POINTER(ctypes.c_int)]
    egl.eglBindAPI.restype = ctypes.c_uint
    egl.eglBindAPI.argtypes = [ctypes.c_uint]
    egl.eglCreateContext.restype = ctypes.c_void_p
    egl.eglCreateContext.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_int)]
    egl.eglCreatePbufferSurface.restype = ctypes.c_void_p
    egl.eglCreatePbufferSurface.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_int)]
    egl.eglMakeCurrent.restype = ctypes.c_uint
    egl.eglMakeCurrent.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    egl.eglDestroySurface.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    egl.eglDestroyContext.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    egl.eglTerminate.argtypes = [ctypes.c_void_p]

    # GLES prototypes
    gles.glGetString.restype = ctypes.c_char_p
    gles.glGetString.argtypes = [ctypes.c_uint]
    gles.glCreateShader.restype = ctypes.c_uint
    gles.glCreateShader.argtypes = [ctypes.c_uint]
    gles.glShaderSource.argtypes = [ctypes.c_uint, ctypes.c_int, ctypes.POINTER(ctypes.c_char_p), ctypes.c_void_p]
    gles.glCompileShader.argtypes = [ctypes.c_uint]
    gles.glGetShaderiv.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.POINTER(ctypes.c_int)]
    gles.glGetShaderInfoLog.argtypes = [ctypes.c_uint, ctypes.c_int, ctypes.POINTER(ctypes.c_int), ctypes.c_char_p]
    gles.glDeleteShader.argtypes = [ctypes.c_uint]
    gles.glCreateProgram.restype = ctypes.c_uint
    gles.glAttachShader.argtypes = [ctypes.c_uint, ctypes.c_uint]
    gles.glLinkProgram.argtypes = [ctypes.c_uint]
    gles.glGetProgramiv.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.POINTER(ctypes.c_int)]
    gles.glGetProgramInfoLog.argtypes = [ctypes.c_uint, ctypes.c_int, ctypes.POINTER(ctypes.c_int), ctypes.c_char_p]
    gles.glUseProgram.argtypes = [ctypes.c_uint]
    gles.glDeleteProgram.argtypes = [ctypes.c_uint]
    gles.glGetAttribLocation.restype = ctypes.c_int
    gles.glGetAttribLocation.argtypes = [ctypes.c_uint, ctypes.c_char_p]
    gles.glGetUniformLocation.restype = ctypes.c_int
    gles.glGetUniformLocation.argtypes = [ctypes.c_uint, ctypes.c_char_p]
    gles.glUniform1i.argtypes = [ctypes.c_int, ctypes.c_int]
    gles.glUniform1f.argtypes = [ctypes.c_int, ctypes.c_float]
    gles.glUniform3f.argtypes = [ctypes.c_int, ctypes.c_float, ctypes.c_float, ctypes.c_float]
    gles.glUniform4f.argtypes = [ctypes.c_int, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float]
    gles.glUniformMatrix3fv.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_uint, ctypes.c_void_p]
    gles.glUniformMatrix4fv.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_uint, ctypes.c_void_p]
    gles.glEnableVertexAttribArray.argtypes = [ctypes.c_uint]
    gles.glDisableVertexAttribArray.argtypes = [ctypes.c_uint]
    gles.glVertexAttribPointer.argtypes = [ctypes.c_uint, ctypes.c_int, ctypes.c_uint, ctypes.c_uint, ctypes.c_int, ctypes.c_void_p]
    gles.glDrawElements.argtypes = [ctypes.c_uint, ctypes.c_int, ctypes.c_uint, ctypes.c_void_p]
    gles.glDrawArrays.argtypes = [ctypes.c_uint, ctypes.c_int, ctypes.c_int]
    gles.glGenTextures.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_uint)]
    gles.glDeleteTextures.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_uint)]
    gles.glActiveTexture.argtypes = [ctypes.c_uint]
    gles.glBindTexture.argtypes = [ctypes.c_uint, ctypes.c_uint]
    gles.glTexParameteri.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_int]
    gles.glTexImage2D.argtypes = [ctypes.c_uint, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p]
    gles.glGenFramebuffers.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_uint)]
    gles.glDeleteFramebuffers.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_uint)]
    gles.glBindFramebuffer.argtypes = [ctypes.c_uint, ctypes.c_uint]
    gles.glFramebufferTexture2D.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_uint, ctypes.c_uint, ctypes.c_int]
    gles.glGenRenderbuffers.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_uint)]
    gles.glDeleteRenderbuffers.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_uint)]
    gles.glBindRenderbuffer.argtypes = [ctypes.c_uint, ctypes.c_uint]
    gles.glRenderbufferStorage.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_int, ctypes.c_int]
    gles.glFramebufferRenderbuffer.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_uint, ctypes.c_uint]
    gles.glCheckFramebufferStatus.restype = ctypes.c_uint
    gles.glCheckFramebufferStatus.argtypes = [ctypes.c_uint]
    gles.glViewport.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int]
    gles.glClearColor.argtypes = [ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float]
    gles.glClear.argtypes = [ctypes.c_uint]
    gles.glEnable.argtypes = [ctypes.c_uint]
    gles.glDisable.argtypes = [ctypes.c_uint]
    gles.glCullFace.argtypes = [ctypes.c_uint]
    gles.glBlendFunc.argtypes = [ctypes.c_uint, ctypes.c_uint]
    gles.glDepthMask.argtypes = [ctypes.c_uint]
    gles.glPolygonOffset.argtypes = [ctypes.c_float, ctypes.c_float]
    gles.glLineWidth.argtypes = [ctypes.c_float]
    gles.glPixelStorei.argtypes = [ctypes.c_uint, ctypes.c_int]
    gles.glReadPixels.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p]
    gles.glFinish.argtypes = []
    return egl, gles


class GLOffscreenContext:
    """Reusable headless OpenGL ES 2.0 context with automatic pure-Python software fallback."""

    def __init__(self, width: int = 280, height: int = 280, force_software: bool = False) -> None:
        self.egl: ctypes.CDLL | None = None
        self.gl: ctypes.CDLL | None = None
        self.width = width
        self.height = height
        self.force_software = force_software or os.environ.get("P3D_FORCE_SOFTWARE") == "1"
        self.is_software = False
        self.dpy: int | None = None
        self.surf: int | None = None
        self.ctx: int | None = None
        self.fbo = ctypes.c_uint(0)
        self.color_tex = ctypes.c_uint(0)
        self.depth_rb = ctypes.c_uint(0)
        self.use_fbo = False
        self.programs: dict[str, int] = {}
        self.dummy_tex = ctypes.c_uint(0)
        self.renderer_name = ""

    def _cleanup_gl(self) -> None:
        gl, egl = self.gl, self.egl
        if gl is not None:
            if self.dummy_tex.value:
                gl.glDeleteTextures(1, ctypes.byref(self.dummy_tex))
                self.dummy_tex = ctypes.c_uint(0)
            for prog in self.programs.values():
                gl.glDeleteProgram(prog)
            self.programs.clear()
            self._destroy_fbo()
        if egl is not None and self.dpy:
            try:
                egl.eglMakeCurrent(self.dpy, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT)
            except Exception:
                pass
            if self.surf:
                egl.eglDestroySurface(self.dpy, self.surf)
            if self.ctx:
                egl.eglDestroyContext(self.dpy, self.ctx)
            egl.eglTerminate(self.dpy)
        self.dpy = self.surf = self.ctx = None

    def _enable_software(self) -> None:
        self._cleanup_gl()
        self.egl = None
        self.gl = None
        self.is_software = True
        self.renderer_name = "Software Rasterizer (Python)"

    def __enter__(self) -> GLOffscreenContext:
        if self.force_software:
            self._enable_software()
            return self

        try:
            egl, gl = _load_gl_libs()
            self.egl, self.gl = egl, gl
            try:
                dpy = egl.eglGetPlatformDisplay(EGL_PLATFORM_SURFACELESS_MESA, None, None)
            except Exception:
                dpy = None
            if not dpy:
                dpy = egl.eglGetDisplay(None)
            if not dpy:
                raise RuntimeError("Failed to obtain EGL display")

            maj, minv = ctypes.c_int(), ctypes.c_int()
            if not egl.eglInitialize(dpy, ctypes.byref(maj), ctypes.byref(minv)):
                raise RuntimeError("eglInitialize failed")
            self.dpy = dpy

            cfg_attrs = (ctypes.c_int * 15)(
                EGL_SURFACE_TYPE, EGL_PBUFFER_BIT,
                EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8, EGL_BLUE_SIZE, 8, EGL_ALPHA_SIZE, 8,
                EGL_DEPTH_SIZE, 16,
                EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT,
                EGL_NONE,
            )
            cfg = ctypes.c_void_p()
            num = ctypes.c_int()
            egl.eglChooseConfig(dpy, cfg_attrs, ctypes.byref(cfg), 1, ctypes.byref(num))
            if num.value == 0:
                cfg_attrs2 = (ctypes.c_int * 13)(
                    EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8, EGL_BLUE_SIZE, 8, EGL_ALPHA_SIZE, 8,
                    EGL_DEPTH_SIZE, 16,
                    EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT,
                    EGL_NONE,
                )
                egl.eglChooseConfig(dpy, cfg_attrs2, ctypes.byref(cfg), 1, ctypes.byref(num))

            egl.eglBindAPI(EGL_OPENGL_ES_API)
            ctx_attrs = (ctypes.c_int * 3)(EGL_CONTEXT_CLIENT_VERSION, 2, EGL_NONE)
            ctx = egl.eglCreateContext(dpy, cfg if num.value > 0 else None, EGL_NO_CONTEXT, ctx_attrs)
            if not ctx:
                raise RuntimeError("eglCreateContext failed")
            self.ctx = ctx

            if egl.eglMakeCurrent(dpy, EGL_NO_SURFACE, EGL_NO_SURFACE, ctx):
                try:
                    self._create_fbo(self.width, self.height)
                    self.use_fbo = True
                except RuntimeError:
                    self._destroy_fbo()
                    self.use_fbo = False

            if not self.use_fbo:
                pbuf_attrs = (ctypes.c_int * 5)(EGL_WIDTH, self.width, EGL_HEIGHT, self.height, EGL_NONE)
                surf = egl.eglCreatePbufferSurface(dpy, cfg, pbuf_attrs)
                if not surf:
                    raise RuntimeError("Both surfaceless FBO and pbuffer surface failed")
                if not egl.eglMakeCurrent(dpy, surf, surf, ctx):
                    raise RuntimeError("eglMakeCurrent failed for pbuffer surface")
                self.surf = surf

            rstr = gl.glGetString(0x1F01)
            self.renderer_name = rstr.decode("utf-8", "ignore") if rstr else "GLES2"

            self.programs["main"] = self._link_program(MAIN_VERT, MAIN_FRAG)
            self.programs["outline"] = self._link_program(OUTLINE_VERT, OUTLINE_FRAG)
            self.programs["flat"] = self._link_program(FLAT_VERT, FLAT_FRAG)
            self.dummy_tex = self._upload_rgba_tex(1, 1, bytes([0, 0, 0, 255]))
            gl.glPixelStorei(GL_UNPACK_ALIGNMENT, 1)
            gl.glPixelStorei(GL_PACK_ALIGNMENT, 1)
        except (OSError, RuntimeError, AttributeError):
            self._enable_software()
        return self

    def __exit__(self, *args: Any) -> None:
        if self.is_software:
            return
        self._cleanup_gl()

    def _create_fbo(self, w: int, h: int) -> None:
        gl = self.gl
        gl.glGenFramebuffers(1, ctypes.byref(self.fbo))
        gl.glBindFramebuffer(GL_FRAMEBUFFER, self.fbo)
        gl.glGenTextures(1, ctypes.byref(self.color_tex))
        gl.glBindTexture(GL_TEXTURE_2D, self.color_tex)
        gl.glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST)
        gl.glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST)
        gl.glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
        gl.glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)
        gl.glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, w, h, 0, GL_RGBA, GL_UNSIGNED_BYTE, None)
        gl.glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, self.color_tex, 0)

        gl.glGenRenderbuffers(1, ctypes.byref(self.depth_rb))
        gl.glBindRenderbuffer(GL_RENDERBUFFER, self.depth_rb)
        gl.glRenderbufferStorage(GL_RENDERBUFFER, GL_DEPTH_COMPONENT24_OES, w, h)
        gl.glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_RENDERBUFFER, self.depth_rb)
        if gl.glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE:
            # Fallback to 16-bit depth
            gl.glRenderbufferStorage(GL_RENDERBUFFER, GL_DEPTH_COMPONENT16, w, h)
            gl.glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_RENDERBUFFER, self.depth_rb)
        status = gl.glCheckFramebufferStatus(GL_FRAMEBUFFER)
        if status != GL_FRAMEBUFFER_COMPLETE:
            raise RuntimeError(f"FBO incomplete: {hex(status)}")
        self.width, self.height = w, h

    def _destroy_fbo(self) -> None:
        gl = self.gl
        if gl is None:
            return
        if self.fbo.value:
            gl.glDeleteFramebuffers(1, ctypes.byref(self.fbo))
            self.fbo = ctypes.c_uint(0)
        if self.color_tex.value:
            gl.glDeleteTextures(1, ctypes.byref(self.color_tex))
            self.color_tex = ctypes.c_uint(0)
        if self.depth_rb.value:
            gl.glDeleteRenderbuffers(1, ctypes.byref(self.depth_rb))
            self.depth_rb = ctypes.c_uint(0)

    def ensure_size(self, w: int, h: int) -> None:
        if self.is_software:
            self.width, self.height = w, h
            return
        if w == self.width and h == self.height:
            return
        if self.use_fbo:
            self._destroy_fbo()
            self._create_fbo(w, h)
        else:
            # Resize via pbuffer recreation
            egl = self.egl
            if self.surf:
                egl.eglDestroySurface(self.dpy, self.surf)
            cfg_attrs = (ctypes.c_int * 15)(
                EGL_SURFACE_TYPE, EGL_PBUFFER_BIT,
                EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8, EGL_BLUE_SIZE, 8, EGL_ALPHA_SIZE, 8,
                EGL_DEPTH_SIZE, 16,
                EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT,
                EGL_NONE,
            )
            cfg = ctypes.c_void_p()
            num = ctypes.c_int()
            egl.eglChooseConfig(self.dpy, cfg_attrs, ctypes.byref(cfg), 1, ctypes.byref(num))
            pbuf_attrs = (ctypes.c_int * 5)(EGL_WIDTH, w, EGL_HEIGHT, h, EGL_NONE)
            self.surf = egl.eglCreatePbufferSurface(self.dpy, cfg, pbuf_attrs)
            egl.eglMakeCurrent(self.dpy, self.surf, self.surf, self.ctx)
            self.width, self.height = w, h

    def _compile_shader(self, src: bytes, stype: int) -> int:
        gl = self.gl
        sh = gl.glCreateShader(stype)
        c_src = ctypes.c_char_p(src)
        gl.glShaderSource(sh, 1, ctypes.byref(c_src), None)
        gl.glCompileShader(sh)
        ok = ctypes.c_int()
        gl.glGetShaderiv(sh, GL_COMPILE_STATUS, ctypes.byref(ok))
        if not ok.value:
            buf = ctypes.create_string_buffer(2048)
            gl.glGetShaderInfoLog(sh, 2048, None, buf)
            msg = buf.value.decode("utf-8", "ignore")
            gl.glDeleteShader(sh)
            raise RuntimeError(f"Shader compile error: {msg}")
        return sh

    def _link_program(self, vsrc: bytes, fsrc: bytes) -> int:
        gl = self.gl
        vs = self._compile_shader(vsrc, GL_VERTEX_SHADER)
        fs = self._compile_shader(fsrc, GL_FRAGMENT_SHADER)
        prog = gl.glCreateProgram()
        gl.glAttachShader(prog, vs)
        gl.glAttachShader(prog, fs)
        gl.glLinkProgram(prog)
        ok = ctypes.c_int()
        gl.glGetProgramiv(prog, GL_LINK_STATUS, ctypes.byref(ok))
        gl.glDeleteShader(vs)
        gl.glDeleteShader(fs)
        if not ok.value:
            buf = ctypes.create_string_buffer(2048)
            gl.glGetProgramInfoLog(prog, 2048, None, buf)
            msg = buf.value.decode("utf-8", "ignore")
            gl.glDeleteProgram(prog)
            raise RuntimeError(f"Program link error: {msg}")
        return prog

    def _upload_rgba_tex(self, w: int, h: int, raw: bytes) -> ctypes.c_uint:
        gl = self.gl
        tex = ctypes.c_uint(0)
        gl.glGenTextures(1, ctypes.byref(tex))
        gl.glBindTexture(GL_TEXTURE_2D, tex)
        gl.glPixelStorei(GL_UNPACK_ALIGNMENT, 1)
        gl.glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST)
        gl.glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST)
        gl.glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
        gl.glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)
        gl.glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, w, h, 0, GL_RGBA, GL_UNSIGNED_BYTE, raw)
        return tex

    def upload_image(self, im: Image.Image) -> ctypes.c_uint:
        rgba = im.convert("RGBA")
        return self._upload_rgba_tex(rgba.width, rgba.height, rgba.tobytes())


class UploadedModel:
    """Caches textures and flat ctypes arrays (or Python data in software fallback mode)."""

    def __init__(self, ctx: GLOffscreenContext, model: CompiledModel) -> None:
        self.ctx = ctx
        self.model = model
        self.atlas_tex = ctypes.c_uint(0)
        self.emissive_tex: ctypes.c_uint | None = None
        self.atlas_rgba: Image.Image | None = None
        self.atlas_bytes = b""
        self.atlas_size = (0, 0)
        self.emissive_bytes = b""
        self.emissive_size = (0, 0)
        self.batches: list[dict[str, Any]] = []

        if ctx.is_software:
            rgba = model.atlas_im.convert("RGBA")
            self.atlas_rgba = rgba
            self.atlas_bytes = rgba.tobytes()
            self.atlas_size = rgba.size
            if model.emissive_im is not None:
                em = model.emissive_im.convert("RGBA")
                self.emissive_bytes = em.tobytes()
                self.emissive_size = em.size
        else:
            self.atlas_tex = ctx.upload_image(model.atlas_im)
            self.emissive_tex = ctx.upload_image(model.emissive_im) if model.emissive_im is not None else None

        for node in model.nodes:
            for prim in node.primitives:
                if not prim.indices:
                    continue
                if ctx.is_software:
                    self.batches.append({
                        "node_id": node.id,
                        "alpha_mask": prim.alpha_mask,
                        "double_sided": prim.double_sided,
                        "no_outline": prim.no_outline,
                        "positions": prim.positions,
                        "normals": prim.normals,
                        "outline_normals": prim.outline_normals,
                        "uvs": prim.uvs,
                        "indices": prim.indices,
                    })
                else:
                    nv = len(prim.positions)
                    pos_arr = (ctypes.c_float * (nv * 3))(*[c for p in prim.positions for c in p])
                    norm_arr = (ctypes.c_float * (nv * 3))(*[c for n in prim.normals for c in n])
                    onorm_arr = (ctypes.c_float * (nv * 3))(*[c for n in prim.outline_normals for c in n])
                    uv_arr = (ctypes.c_float * (nv * 2))(*[c for u in prim.uvs for c in u])
                    idx_arr = (ctypes.c_uint * len(prim.indices))(*prim.indices)
                    edge_idxs: list[int] = []
                    for ti in range(0, len(prim.indices), 3):
                        a, b, c = prim.indices[ti], prim.indices[ti + 1], prim.indices[ti + 2]
                        edge_idxs.extend([a, b, b, c, c, a])
                    edge_arr = (ctypes.c_uint * len(edge_idxs))(*edge_idxs)
                    self.batches.append({
                        "node_id": node.id,
                        "alpha_mask": prim.alpha_mask,
                        "double_sided": prim.double_sided,
                        "no_outline": prim.no_outline,
                        "pos": pos_arr,
                        "norm": norm_arr,
                        "onorm": onorm_arr,
                        "uv": uv_arr,
                        "idx": idx_arr,
                        "idx_count": len(prim.indices),
                        "edge_idx": edge_arr,
                        "edge_count": len(edge_idxs),
                    })

        # Compute rest bounding center & radius for consistent auto-framing
        mn, mx = compute_model_bounds(model, evaluate_pose(model, None, 0.0))
        self.center: Vec3 = (
            (mn[0] + mx[0]) * 0.5,
            (mn[1] + mx[1]) * 0.5,
            (mn[2] + mx[2]) * 0.5,
        )
        diag = v_len(v_sub(mx, mn))
        self.radius = max(1.0, diag * 0.5)
        rx = max(2.0, (mx[0] - mn[0]) * 0.48)
        rz = max(2.0, (mx[2] - mn[2]) * 0.48)
        cx, cz = self.center[0], self.center[2]
        gy = min(-0.02, mn[1] - 0.02)
        self.shadow_params = (cx, cy_g := gy, cz, rx, rz)
        segs = 24
        self.shadow_ring: list[Vec3] = [
            (cx + math.cos(2.0 * math.pi * i / segs) * rx, cy_g, cz + math.sin(2.0 * math.pi * i / segs) * rz)
            for i in range(segs)
        ]
        if not ctx.is_software:
            fan: list[float] = [cx, cy_g, cz]
            for i in range(segs + 1):
                ang = 2.0 * math.pi * i / segs
                fan.extend([cx + math.cos(ang) * rx, cy_g, cz + math.sin(ang) * rz])
            self.shadow_fan = (ctypes.c_float * len(fan))(*fan)
            self.shadow_verts = segs + 2

    def close(self) -> None:
        if self.ctx.is_software or self.ctx.gl is None:
            return
        gl = self.ctx.gl
        if self.atlas_tex.value:
            gl.glDeleteTextures(1, ctypes.byref(self.atlas_tex))
            self.atlas_tex = ctypes.c_uint(0)
        if self.emissive_tex and self.emissive_tex.value:
            gl.glDeleteTextures(1, ctypes.byref(self.emissive_tex))
            self.emissive_tex = None


def _style_int(style: str) -> int:
    s = style.lower()
    if s == "unlit":
        return 1
    if s == "toon":
        return 2
    return 0


def _project_point(mvp: Mat4, p: Vec3, width: int, height: int) -> tuple[float, float, float, float] | None:
    x, y, z = p
    wc = mvp[3] * x + mvp[7] * y + mvp[11] * z + mvp[15]
    if wc <= 1e-4:
        return None
    xc = mvp[0] * x + mvp[4] * y + mvp[8] * z + mvp[12]
    yc = mvp[1] * x + mvp[5] * y + mvp[9] * z + mvp[13]
    zc = mvp[2] * x + mvp[6] * y + mvp[10] * z + mvp[14]
    inv_w = 1.0 / wc
    nx = xc * inv_w
    ny = yc * inv_w
    nz = zc * inv_w
    sx = (nx + 1.0) * 0.5 * width
    sy = (1.0 - ny) * 0.5 * height
    return sx, sy, nz, inv_w


def _render_view_software(
    uploaded: UploadedModel,
    view_proj: Mat4,
    width: int,
    height: int,
    mats: dict[str, Mat4],
    style_val: int,
    use_outline: bool,
    wireframe: bool,
    grayscale: bool,
    bg_rgba: tuple[int, int, int, int],
    transparent_bg: bool,
    draw_shadow: bool,
) -> Image.Image:
    """Pure-Python perspective-correct software rasterizer matching GLES2 shaders."""
    model = uploaded.model
    clear = (0, 0, 0, 0) if transparent_bg else bg_rgba
    base = Image.new("RGBA", (width, height), clear)

    # 1. Ground contact shadow ellipse (no depth write)
    if draw_shadow and not transparent_bg:
        pts: list[tuple[float, float]] = []
        ok = True
        for sp in uploaded.shadow_ring:
            pr = _project_point(view_proj, sp, width, height)
            if pr is None:
                ok = False
                break
            pts.append((pr[0], pr[1]))
        if ok and len(pts) >= 3:
            overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
            odraw = ImageDraw.Draw(overlay)
            sh_a = int(round((0.24 if grayscale else 0.34) * 255.0))
            odraw.polygon(pts, fill=(8, 10, 15, sh_a))
            base = Image.alpha_composite(base, overlay)

    fb = bytearray(base.tobytes())
    zbuf = [1.1] * (width * height)

    # Key light vector normalized (matches GL pass: (-0.45, 0.78, 0.52))
    kl = math.sqrt(0.45 * 0.45 + 0.78 * 0.78 + 0.52 * 0.52)
    kx, ky, kz = -0.45 / kl, 0.78 / kl, 0.52 / kl

    # 2. Inverted-hull outline pass (front-face culled => keep back-facing screen tris, area > 0)
    if use_outline:
        oc = model.outline_color
        if grayscale:
            lum = int(round(0.2126 * oc[0] + 0.7152 * oc[1] + 0.0722 * oc[2]))
            or_r, or_g, or_b = lum, lum, lum
        else:
            or_r, or_g, or_b = oc[0], oc[1], oc[2]
        ow = model.outline_width
        for b in uploaded.batches:
            if b["alpha_mask"] or b["no_outline"]:
                continue
            wm = mats.get(b["node_id"], mat4_from_trs((0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0)))
            mvp = mat4_mul(view_proj, wm)
            positions = b["positions"]
            onorms = b["outline_normals"]
            idxs = b["indices"]
            proj_verts = [
                _project_point(
                    mvp,
                    (p[0] + on[0] * ow, p[1] + on[1] * ow, p[2] + on[2] * ow),
                    width,
                    height,
                )
                for p, on in zip(positions, onorms)
            ]
            for ti in range(0, len(idxs), 3):
                p0 = proj_verts[idxs[ti]]
                p1 = proj_verts[idxs[ti + 1]]
                p2 = proj_verts[idxs[ti + 2]]
                if p0 is None or p1 is None or p2 is None:
                    continue
                x0, y0, z0, _ = p0
                x1, y1, z1, _ = p1
                x2, y2, z2, _ = p2
                area = (x1 - x0) * (y2 - y0) - (y1 - y0) * (x2 - x0)
                if area <= 1e-6:
                    continue  # cull front-facing (area < 0) and degenerate tris
                inv_area = 1.0 / area
                min_x = max(0, int(math.floor(min(x0, x1, x2))))
                max_x = min(width - 1, int(math.ceil(max(x0, x1, x2))))
                min_y = max(0, int(math.floor(min(y0, y1, y2))))
                max_y = min(height - 1, int(math.ceil(max(y0, y1, y2))))
                if min_x > max_x or min_y > max_y:
                    continue
                for py in range(min_y, max_y + 1):
                    cy = py + 0.5
                    row_off = py * width
                    for px in range(min_x, max_x + 1):
                        cx = px + 0.5
                        w0 = ((x1 - cx) * (y2 - cy) - (y1 - cy) * (x2 - cx)) * inv_area
                        w1 = ((x2 - cx) * (y0 - cy) - (y2 - cy) * (x0 - cx)) * inv_area
                        w2 = 1.0 - w0 - w1
                        if w0 >= 0.0 and w1 >= 0.0 and w2 >= 0.0:
                            z = w0 * z0 + w1 * z1 + w2 * z2
                            if -1.0 <= z <= 1.0:
                                zi = row_off + px
                                if z < zbuf[zi]:
                                    zbuf[zi] = z
                                    fi = zi * 4
                                    fb[fi] = or_r
                                    fb[fi + 1] = or_g
                                    fb[fi + 2] = or_b
                                    fb[fi + 3] = 255

    # 3. Main pixel-art pass
    ab = uploaded.atlas_bytes
    aw, ah = uploaded.atlas_size
    eb = uploaded.emissive_bytes
    has_em = bool(eb)
    ew, eh = uploaded.emissive_size

    for b in uploaded.batches:
        wm = mats.get(b["node_id"], mat4_from_trs((0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0)))
        mvp = mat4_mul(view_proj, wm)
        nm = mat3_normal_from_mat4(wm)
        positions = b["positions"]
        normals = b["normals"]
        uvs = b["uvs"]
        idxs = b["indices"]
        alpha_mask = b["alpha_mask"]
        double_sided = b["double_sided"]

        proj_verts = [_project_point(mvp, p, width, height) for p in positions]
        world_norms = [
            (
                nm[0] * n[0] + nm[3] * n[1] + nm[6] * n[2],
                nm[1] * n[0] + nm[4] * n[1] + nm[7] * n[2],
                nm[2] * n[0] + nm[5] * n[1] + nm[8] * n[2],
            )
            for n in normals
        ]
        norm_unit = []
        for nx, ny, nz in world_norms:
            nl = math.sqrt(nx * nx + ny * ny + nz * nz)
            if nl < 1e-8:
                norm_unit.append((0.0, 1.0, 0.0))
            else:
                norm_unit.append((nx / nl, ny / nl, nz / nl))

        for ti in range(0, len(idxs), 3):
            i0, i1, i2 = idxs[ti], idxs[ti + 1], idxs[ti + 2]
            p0 = proj_verts[i0]
            p1 = proj_verts[i1]
            p2 = proj_verts[i2]
            if p0 is None or p1 is None or p2 is None:
                continue
            x0, y0, z0, iw0 = p0
            x1, y1, z1, iw1 = p1
            x2, y2, z2, iw2 = p2
            area = (x1 - x0) * (y2 - y0) - (y1 - y0) * (x2 - x0)
            if abs(area) <= 1e-6:
                continue
            front_facing = area < 0.0
            if not double_sided and not front_facing:
                continue
            inv_area = 1.0 / area
            n_sign = 1.0 if front_facing else -1.0

            u0, v0 = uvs[i0]
            u1, v1 = uvs[i1]
            u2, v2 = uvs[i2]
            u0w, v0w = u0 * iw0, v0 * iw0
            u1w, v1w = u1 * iw1, v1 * iw1
            u2w, v2w = u2 * iw2, v2 * iw2

            n0 = norm_unit[i0]
            n1 = norm_unit[i1]
            n2 = norm_unit[i2]
            n0x, n0y, n0z = n0[0] * iw0, n0[1] * iw0, n0[2] * iw0
            n1x, n1y, n1z = n1[0] * iw1, n1[1] * iw1, n1[2] * iw1
            n2x, n2y, n2z = n2[0] * iw2, n2[1] * iw2, n2[2] * iw2

            min_x = max(0, int(math.floor(min(x0, x1, x2))))
            max_x = min(width - 1, int(math.ceil(max(x0, x1, x2))))
            min_y = max(0, int(math.floor(min(y0, y1, y2))))
            max_y = min(height - 1, int(math.ceil(max(y0, y1, y2))))
            if min_x > max_x or min_y > max_y:
                continue

            for py in range(min_y, max_y + 1):
                cy = py + 0.5
                row_off = py * width
                for px in range(min_x, max_x + 1):
                    cx = px + 0.5
                    # When area < 0, dividing by signed area keeps inside weights >= 0!
                    w0 = ((x1 - cx) * (y2 - cy) - (y1 - cy) * (x2 - cx)) * inv_area
                    w1 = ((x2 - cx) * (y0 - cy) - (y2 - cy) * (x0 - cx)) * inv_area
                    w2 = 1.0 - w0 - w1
                    if w0 >= 0.0 and w1 >= 0.0 and w2 >= 0.0:
                        z = w0 * z0 + w1 * z1 + w2 * z2
                        if -1.0 <= z <= 1.0:
                            zi = row_off + px
                            if z >= zbuf[zi]:
                                continue
                            inv_w = w0 * iw0 + w1 * iw1 + w2 * iw2
                            if inv_w <= 1e-8:
                                continue
                            pw = 1.0 / inv_w
                            uu = (w0 * u0w + w1 * u1w + w2 * u2w) * pw
                            vv = (w0 * v0w + w1 * v1w + w2 * v2w) * pw
                            tx = int(math.floor(uu * aw))
                            ty = int(math.floor(vv * ah))
                            if tx < 0:
                                tx = 0
                            elif tx >= aw:
                                tx = aw - 1
                            if ty < 0:
                                ty = 0
                            elif ty >= ah:
                                ty = ah - 1
                            ti4 = (ty * aw + tx) * 4
                            ta = ab[ti4 + 3]
                            if alpha_mask and ta < 128:
                                continue
                            rr = ab[ti4] / 255.0
                            gg = ab[ti4 + 1] / 255.0
                            bb = ab[ti4 + 2] / 255.0

                            em_hit = False
                            if has_em:
                                ex = tx if ew == aw else min(ew - 1, max(0, int(math.floor(uu * ew))))
                                ey = ty if eh == ah else min(eh - 1, max(0, int(math.floor(vv * eh))))
                                ei4 = (ey * ew + ex) * 4
                                er = eb[ei4] / 255.0
                                eg = eb[ei4 + 1] / 255.0
                                ebv = eb[ei4 + 2] / 255.0
                                if max(er, eg, ebv) > 0.02:
                                    rr = max(rr, er)
                                    gg = max(gg, eg)
                                    bb = max(bb, ebv)
                                    em_hit = True

                            if not em_hit and style_val != 1:
                                nx = (w0 * n0x + w1 * n1x + w2 * n2x) * pw
                                ny = (w0 * n0y + w1 * n1y + w2 * n2y) * pw
                                nz = (w0 * n0z + w1 * n1z + w2 * n2z) * pw
                                nl = math.sqrt(nx * nx + ny * ny + nz * nz)
                                if nl > 1e-8:
                                    nx = (nx / nl) * n_sign
                                    ny = (ny / nl) * n_sign
                                    nz = (nz / nl) * n_sign
                                else:
                                    nx, ny, nz = 0.0, n_sign, 0.0
                                if style_val == 0:
                                    ndl = nx * kx + ny * ky + nz * kz
                                    if ndl < 0.0:
                                        ndl = 0.0
                                    hemi = 0.5 + 0.5 * ny
                                    amb_r = 0.36 + (0.62 - 0.36) * hemi
                                    amb_g = 0.34 + (0.65 - 0.34) * hemi
                                    amb_b = 0.44 + (0.72 - 0.44) * hemi
                                    rim_base = max(0.0, 1.0 - abs(nz))
                                    rim = (rim_base ** 2.5) * 0.14
                                    rr = min(1.0, max(0.0, rr * (amb_r * 0.78 + 0.56 * ndl + 0.18 * rim)))
                                    gg = min(1.0, max(0.0, gg * (amb_g * 0.78 + 0.54 * ndl + 0.22 * rim)))
                                    bb = min(1.0, max(0.0, bb * (amb_b * 0.78 + 0.48 * ndl + 0.28 * rim)))
                                elif style_val == 2:
                                    ndl = nx * kx + ny * ky + nz * kz
                                    band = 1.06 if ndl > 0.42 else (0.80 if ndl > 0.0 else 0.56)
                                    rr = min(1.0, max(0.0, rr * band))
                                    gg = min(1.0, max(0.0, gg * band))
                                    bb = min(1.0, max(0.0, bb * band))

                            if grayscale:
                                lum = 0.2126 * rr + 0.7152 * gg + 0.0722 * bb
                                rr = gg = bb = lum

                            zbuf[zi] = z
                            fi = zi * 4
                            fb[fi] = int(round(rr * 255.0))
                            fb[fi + 1] = int(round(gg * 255.0))
                            fb[fi + 2] = int(round(bb * 255.0))
                            fb[fi + 3] = ta

    out = Image.frombytes("RGBA", (width, height), bytes(fb))

    # 4. Optional wireframe overlay
    if wireframe:
        wov = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        wdraw = ImageDraw.Draw(wov)
        for b in uploaded.batches:
            wm = mats.get(b["node_id"], mat4_from_trs((0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0)))
            mvp = mat4_mul(view_proj, wm)
            proj_verts = [_project_point(mvp, p, width, height) for p in b["positions"]]
            col = (115, 255, 166, 184) if b["alpha_mask"] else (13, 235, 255, 184)
            idxs = b["indices"]
            for ti in range(0, len(idxs), 3):
                p0 = proj_verts[idxs[ti]]
                p1 = proj_verts[idxs[ti + 1]]
                p2 = proj_verts[idxs[ti + 2]]
                if p0 is None or p1 is None or p2 is None:
                    continue
                pts = [(p0[0], p0[1]), (p1[0], p1[1]), (p2[0], p2[1])]
                wdraw.line([pts[0], pts[1], pts[2], pts[0]], fill=col, width=1)
        out = Image.alpha_composite(out, wov)

    return out


def render_view(
    ctx: GLOffscreenContext,
    uploaded: UploadedModel,
    yaw_deg: float = 35.0,
    pitch_deg: float = 20.0,
    width: int = 280,
    height: int = 280,
    pose_mats: dict[str, Mat4] | None = None,
    style_override: str | None = None,
    outline_override: bool | None = None,
    wireframe: bool = False,
    grayscale: bool = False,
    bg_rgba: tuple[int, int, int, int] = (30, 34, 42, 255),
    transparent_bg: bool = False,
    draw_shadow: bool = True,
) -> Image.Image:
    """Render one view of an UploadedModel through GLES2 or the software fallback."""
    ctx.ensure_size(width, height)
    model = uploaded.model
    mats = pose_mats if pose_mats is not None else evaluate_pose(model, None, 0.0)

    # Orbit camera around rest bounding center filling ~75% of viewport
    fov = 38.0
    dist = (uploaded.radius / math.sin(math.radians(fov * 0.5))) * 1.18
    yaw = math.radians(yaw_deg)
    pitch = math.radians(pitch_deg)
    cx, cy, cz = uploaded.center
    eye: Vec3 = (
        cx + dist * math.cos(pitch) * math.sin(yaw),
        cy + dist * math.sin(pitch),
        cz + dist * math.cos(pitch) * math.cos(yaw),
    )
    view = mat4_look_at(eye, uploaded.center, (0.0, 1.0, 0.0))
    proj = mat4_perspective(fov, width / max(1, height), max(0.1, dist * 0.05), dist * 4.0 + 100.0)
    view_proj = mat4_mul(proj, view)
    use_outline = model.outline_enabled if outline_override is None else outline_override
    style_val = _style_int(style_override or model.style)

    if ctx.is_software:
        return _render_view_software(
            uploaded,
            view_proj,
            width,
            height,
            mats,
            style_val,
            use_outline,
            wireframe,
            grayscale,
            bg_rgba,
            transparent_bg,
            draw_shadow,
        )

    gl = ctx.gl
    vp_arr = (ctypes.c_float * 16)(*view_proj)

    gl.glViewport(0, 0, width, height)
    if transparent_bg:
        gl.glClearColor(0.0, 0.0, 0.0, 0.0)
    else:
        gl.glClearColor(bg_rgba[0] / 255.0, bg_rgba[1] / 255.0, bg_rgba[2] / 255.0, bg_rgba[3] / 255.0)
    gl.glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
    gl.glEnable(GL_DEPTH_TEST)
    gl.glDepthMask(1)

    use_outline = model.outline_enabled if outline_override is None else outline_override
    style_val = _style_int(style_override or model.style)

    # 1. Ground contact shadow ellipse
    if draw_shadow and not transparent_bg:
        fp = ctx.programs["flat"]
        gl.glUseProgram(fp)
        gl.glEnable(GL_BLEND)
        gl.glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        gl.glDepthMask(0)
        gl.glDisable(GL_CULL_FACE)
        loc_mvp = gl.glGetUniformLocation(fp, b"uMVP")
        loc_col = gl.glGetUniformLocation(fp, b"uColor")
        loc_pos = gl.glGetAttribLocation(fp, b"aPos")
        gl.glUniformMatrix4fv(loc_mvp, 1, 0, vp_arr)
        gl.glUniform4f(loc_col, 0.03, 0.04, 0.06, 0.34 if not grayscale else 0.24)
        gl.glEnableVertexAttribArray(loc_pos)
        gl.glVertexAttribPointer(loc_pos, 3, GL_FLOAT, 0, 0, uploaded.shadow_fan)
        gl.glDrawArrays(GL_TRIANGLE_FAN, 0, uploaded.shadow_verts)
        gl.glDisableVertexAttribArray(loc_pos)
        gl.glDepthMask(1)
        gl.glDisable(GL_BLEND)

    # 2. Inverted-hull smooth-normal outline pass (front-face culled so only back faces draw)
    if use_outline:
        op = ctx.programs["outline"]
        gl.glUseProgram(op)
        gl.glEnable(GL_CULL_FACE)
        gl.glCullFace(GL_FRONT)
        loc_mvp = gl.glGetUniformLocation(op, b"uMVP")
        loc_w = gl.glGetUniformLocation(op, b"uOutlineWidth")
        loc_c = gl.glGetUniformLocation(op, b"uColor")
        loc_pos = gl.glGetAttribLocation(op, b"aPos")
        loc_on = gl.glGetAttribLocation(op, b"aOutlineNorm")
        oc = model.outline_color
        if grayscale:
            lum = (0.2126 * oc[0] + 0.7152 * oc[1] + 0.0722 * oc[2]) / 255.0
            gl.glUniform4f(loc_c, lum, lum, lum, 1.0)
        else:
            gl.glUniform4f(loc_c, oc[0] / 255.0, oc[1] / 255.0, oc[2] / 255.0, 1.0)
        gl.glUniform1f(loc_w, model.outline_width)
        gl.glEnableVertexAttribArray(loc_pos)
        gl.glEnableVertexAttribArray(loc_on)
        for b in uploaded.batches:
            if b["alpha_mask"] or b["no_outline"]:
                continue
            wm = mats.get(b["node_id"], mat4_from_trs((0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0)))
            mvp_arr = (ctypes.c_float * 16)(*mat4_mul(view_proj, wm))
            gl.glUniformMatrix4fv(loc_mvp, 1, 0, mvp_arr)
            gl.glVertexAttribPointer(loc_pos, 3, GL_FLOAT, 0, 0, b["pos"])
            gl.glVertexAttribPointer(loc_on, 3, GL_FLOAT, 0, 0, b["onorm"])
            gl.glDrawElements(GL_TRIANGLES, b["idx_count"], GL_UNSIGNED_INT, b["idx"])
        gl.glDisableVertexAttribArray(loc_pos)
        gl.glDisableVertexAttribArray(loc_on)

    # 3. Main pixel-art pass
    mp = ctx.programs["main"]
    gl.glUseProgram(mp)
    if wireframe:
        gl.glEnable(GL_POLYGON_OFFSET_FILL)
        gl.glPolygonOffset(1.0, 1.0)

    gl.glActiveTexture(GL_TEXTURE0)
    gl.glBindTexture(GL_TEXTURE_2D, uploaded.atlas_tex)
    gl.glUniform1i(gl.glGetUniformLocation(mp, b"uTex"), 0)

    gl.glActiveTexture(GL_TEXTURE1)
    gl.glBindTexture(GL_TEXTURE_2D, uploaded.emissive_tex if uploaded.emissive_tex else ctx.dummy_tex)
    gl.glUniform1i(gl.glGetUniformLocation(mp, b"uEmissiveTex"), 1)
    gl.glUniform1f(gl.glGetUniformLocation(mp, b"uHasEmissive"), 1.0 if uploaded.emissive_tex else 0.0)
    gl.glUniform1i(gl.glGetUniformLocation(mp, b"uStyle"), style_val)
    gl.glUniform1f(gl.glGetUniformLocation(mp, b"uGrayscale"), 1.0 if grayscale else 0.0)
    # Front-top-left light matching sprite/texture conventions
    gl.glUniform3f(gl.glGetUniformLocation(mp, b"uKeyDir"), -0.45, 0.78, 0.52)
    gl.glUniformMatrix4fv(gl.glGetUniformLocation(mp, b"uViewProj"), 1, 0, vp_arr)

    loc_m = gl.glGetUniformLocation(mp, b"uModel")
    loc_nm = gl.glGetUniformLocation(mp, b"uNormalMat")
    loc_am = gl.glGetUniformLocation(mp, b"uAlphaMask")
    loc_pos = gl.glGetAttribLocation(mp, b"aPos")
    loc_n = gl.glGetAttribLocation(mp, b"aNorm")
    loc_uv = gl.glGetAttribLocation(mp, b"aUv")
    gl.glEnableVertexAttribArray(loc_pos)
    gl.glEnableVertexAttribArray(loc_n)
    gl.glEnableVertexAttribArray(loc_uv)

    for b in uploaded.batches:
        if b["double_sided"]:
            gl.glDisable(GL_CULL_FACE)
        else:
            gl.glEnable(GL_CULL_FACE)
            gl.glCullFace(GL_BACK)
        gl.glUniform1f(loc_am, 1.0 if b["alpha_mask"] else 0.0)
        wm = mats.get(b["node_id"], mat4_from_trs((0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0)))
        nm = mat3_normal_from_mat4(wm)
        m_arr = (ctypes.c_float * 16)(*wm)
        nm_arr = (ctypes.c_float * 9)(*nm)
        gl.glUniformMatrix4fv(loc_m, 1, 0, m_arr)
        gl.glUniformMatrix3fv(loc_nm, 1, 0, nm_arr)
        gl.glVertexAttribPointer(loc_pos, 3, GL_FLOAT, 0, 0, b["pos"])
        gl.glVertexAttribPointer(loc_n, 3, GL_FLOAT, 0, 0, b["norm"])
        gl.glVertexAttribPointer(loc_uv, 2, GL_FLOAT, 0, 0, b["uv"])
        gl.glDrawElements(GL_TRIANGLES, b["idx_count"], GL_UNSIGNED_INT, b["idx"])

    gl.glDisableVertexAttribArray(loc_pos)
    gl.glDisableVertexAttribArray(loc_n)
    gl.glDisableVertexAttribArray(loc_uv)
    if wireframe:
        gl.glDisable(GL_POLYGON_OFFSET_FILL)

    # 4. Optional wireframe overlay
    if wireframe:
        fp = ctx.programs["flat"]
        gl.glUseProgram(fp)
        gl.glDisable(GL_CULL_FACE)
        gl.glEnable(GL_BLEND)
        gl.glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        gl.glLineWidth(1.0)
        loc_mvp = gl.glGetUniformLocation(fp, b"uMVP")
        loc_col = gl.glGetUniformLocation(fp, b"uColor")
        loc_pos = gl.glGetAttribLocation(fp, b"aPos")
        gl.glEnableVertexAttribArray(loc_pos)
        for b in uploaded.batches:
            wm = mats.get(b["node_id"], mat4_from_trs((0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0)))
            mvp_arr = (ctypes.c_float * 16)(*mat4_mul(view_proj, wm))
            gl.glUniformMatrix4fv(loc_mvp, 1, 0, mvp_arr)
            if b["alpha_mask"]:
                gl.glUniform4f(loc_col, 0.45, 1.0, 0.65, 0.72)
            else:
                gl.glUniform4f(loc_col, 0.05, 0.92, 1.0, 0.72)
            gl.glVertexAttribPointer(loc_pos, 3, GL_FLOAT, 0, 0, b["pos"])
            gl.glDrawElements(GL_LINES, b["edge_count"], GL_UNSIGNED_INT, b["edge_idx"])
        gl.glDisableVertexAttribArray(loc_pos)
        gl.glDisable(GL_BLEND)

    gl.glFinish()
    buf = (ctypes.c_ubyte * (width * height * 4))()
    gl.glReadPixels(0, 0, width, height, GL_RGBA, GL_UNSIGNED_BYTE, buf)
    im = Image.frombytes("RGBA", (width, height), bytes(buf))
    return im.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
