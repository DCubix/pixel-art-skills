@tool
class_name ModularSprite
extends Node2D
## Draws any character from a "pixel-atlas" JSON of type "character". The node position is the ground point.
## play("walk", ["pant", "wag"]) starts a base clip with overlays on top.

signal finished(clip: String)  ## A base clip with loop = false reached its last frame.

const DIRECTIONS: Array[String] = ["E", "SE", "S", "SW", "W", "NW", "N", "NE"]  # clockwise on screen, from the right

## The atlas JSON. Its image must be in the same folder.
@export var atlas: JSON:
	set(v):
		atlas = v
		_load_atlas()
@export_enum("E", "SE", "S", "SW", "W", "NW", "N", "NE") var direction := "S":
	set(v):
		if v != direction:
			direction = v
			queue_redraw()
## A base clip or a combination from the atlas, for example "walk" or "sit_happy".
@export var base := "idle":
	set(v):
		base = v
		_rebuild()
## Overlay clips. A later clip replaces the parts that it drives.
@export var overlays: Array[String] = []:
	set(v):
		overlays = v
		_rebuild()
@export var speed_scale := 1.0

var _data := {}
var _texture: Texture2D
var _layers: Array[Dictionary] = []  # clip data, allowed parts, time, frame


func _ready() -> void:
	texture_filter = CanvasItem.TEXTURE_FILTER_NEAREST


func play(new_base: String, new_overlays: Array[String] = []) -> void:
	if new_base == base and new_overlays == overlays:
		return
	overlays = new_overlays.duplicate()
	base = new_base


## Starts the current clips from the first frame.
func restart() -> void:
	_layers.clear()
	_rebuild()


## Sets the direction from a movement vector on the screen (2:1 isometric).
func face(screen_vector: Vector2) -> void:
	var ground := Vector2(screen_vector.x, screen_vector.y * 2.0)
	direction = DIRECTIONS[posmod(roundi(ground.angle() / (PI / 4.0)), 8)]


func _load_atlas() -> void:
	_data = {}
	_texture = null
	if atlas:
		if atlas.data is Dictionary and atlas.data.get("format") == "pixel-atlas" and atlas.data.get("type") == "character":
			_data = atlas.data
			_texture = load(atlas.resource_path.get_base_dir().path_join(_data.image))
		else:
			push_error("ModularSprite: %s is not a pixel-atlas of type 'character'" % atlas.resource_path)
	restart()


func _expand(spec: Variant) -> Array:
	if spec is Dictionary:
		return [spec]
	if _data.combos.has(spec):
		var out := []
		for s in _data.combos[spec]:
			out.append_array(_expand(s))
		return out
	return [{"clip": spec}]


func _rebuild() -> void:
	var old := _layers
	_layers = []
	queue_redraw()
	if _data.is_empty():
		return
	var specs := _expand(base)
	for o in overlays:
		specs.append_array(_expand(o))
	for s: Dictionary in specs:
		if not _data.clips.has(s.clip):
			if not Engine.is_editor_hint():
				push_error("ModularSprite: unknown clip '%s'" % s.clip)
			continue
		var allowed := {}
		for ch: String in s.get("only", _data.channels.keys()):
			for part: String in _data.channels[ch]:
				allowed[part] = true
		var layer := {"name": s.clip, "clip": _data.clips[s.clip], "allowed": allowed, "time": 0.0, "frame": 0, "done": false}
		for o in old:  # clips that keep playing do not restart
			if o.name == s.clip and not o.done:
				layer.time = o.time
				layer.frame = o.frame
		_layers.append(layer)


func _process(delta: float) -> void:
	var ended := ""
	for i in _layers.size():
		var l := _layers[i]
		if l.done:
			continue
		l.time += delta * 1000.0 * (speed_scale if i == 0 else 1.0)
		var ms: Array = l.clip.ms
		while l.time >= ms[l.frame]:
			if l.frame == ms.size() - 1 and not l.clip.loop:
				l.done = true
				if i == 0:
					ended = l.name
				break
			l.time -= ms[l.frame]
			l.frame = (l.frame + 1) % ms.size()
			queue_redraw()
	if ended:
		finished.emit(ended)


func _draw() -> void:
	var pick := {}  # part -> track entry of the last layer that drives it
	var z := {}
	if _data.is_empty():
		return
	var order: Array = _data.z_order[direction]
	for l in _layers:
		var tracks: Dictionary = l.clip.tracks[direction]
		for part: String in tracks:
			if l.allowed.has(part):
				pick[part] = tracks[part][l.frame]
				z[part] = l.clip.z.get(direction, {}).get(part, order.find(part))
	if not pick.has("body"):
		return  # overlays need a base clip
	var body := Vector2(pick.body[1], pick.body[2]) - _vec(_data.origin)
	var anchors: Dictionary = _data.sprites[pick.body[0]].anchors
	var list := [[z.body, pick.body[0], body]]
	for p: String in anchors:  # legs, tail, neck
		if pick.has(p):
			list.append([z[p], pick[p][0], body + _vec(anchors[p]) + Vector2(pick[p][1], pick[p][2])])
	if pick.has("head"):
		var head := body + _vec(anchors.neck) + Vector2(pick.head[1], pick.head[2])
		var faces: Dictionary = _data.faces[direction][pick.head[0]]
		list.append([z.head, faces.head, head])
		for p: String in _data.face_parts:
			var track: String = _data.face_parts[p]
			if pick.has(track):
				list.append([order.find(p), faces[p][pick[track]], head])
		if pick.has("fx"):
			list.append([z.fx, pick.fx, head])
	list = list.filter(func(e): return e[1] != null)
	list.sort_custom(func(a, b): return a[0] < b[0])
	for e in list:
		var s: Dictionary = _data.sprites[e[1]]
		if s.w > 0:
			var size := Vector2(s.w, s.h)
			draw_texture_rect_region(_texture, Rect2(e[2] + Vector2(s.ox, s.oy), size), Rect2(Vector2(s.x, s.y), size))


func _vec(a: Array) -> Vector2:
	return Vector2(a[0], a[1])
