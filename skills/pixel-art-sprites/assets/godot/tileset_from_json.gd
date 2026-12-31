extends SceneTree
## Creates a Godot TileSet (.tres) from any "pixel-atlas" JSON of type "tileset". It is saved next to the JSON.
## godot --headless --path . --script scripts/tileset_from_json.gd -- res://house/house_tiles.json

const SIDES := {"row_minus_1": TileSet.CELL_NEIGHBOR_TOP_RIGHT_SIDE, "col_plus_1": TileSet.CELL_NEIGHBOR_BOTTOM_RIGHT_SIDE,
	"row_plus_1": TileSet.CELL_NEIGHBOR_BOTTOM_LEFT_SIDE, "col_minus_1": TileSet.CELL_NEIGHBOR_TOP_LEFT_SIDE}


func _init() -> void:
	var args := OS.get_cmdline_user_args()
	if args.is_empty():
		push_error("Give the path of a tileset JSON")
		quit(1)
		return
	for path in args:
		if not convert_file(path):
			quit(1)
			return
	quit()


func convert_file(path: String) -> bool:
	var json: JSON = load(path)
	if json == null or json.data.get("format") != "pixel-atlas" or json.data.get("type") != "tileset":
		push_error("%s is not a pixel-atlas of type 'tileset'" % path)
		return false
	var info: Dictionary = json.data
	var size := int(info.cell)
	var ts := TileSet.new()
	ts.tile_shape = TileSet.TILE_SHAPE_ISOMETRIC
	ts.tile_layout = TileSet.TILE_LAYOUT_DIAMOND_DOWN
	ts.tile_size = Vector2i(int(info.grid.tile_width), int(info.grid.tile_height))
	ts.add_physics_layer()
	ts.add_custom_data_layer()
	ts.set_custom_data_layer_name(0, "name")
	ts.set_custom_data_layer_type(0, TYPE_STRING)
	ts.add_terrain_set()
	ts.set_terrain_set_mode(0, TileSet.TERRAIN_MODE_MATCH_SIDES)
	var terrains: Array[String] = []
	for n: String in info.tiles:
		var t: Dictionary = info.tiles[n].get("terrain", {})
		if t and t.name not in terrains:
			terrains.append(t.name)
			ts.add_terrain(0)
			ts.set_terrain_name(0, terrains.size() - 1, t.name)
			ts.set_terrain_color(0, terrains.size() - 1, Color.from_hsv(fmod(0.62 * (terrains.size() - 1), 1.0), 0.7, 0.8))
	var src := TileSetAtlasSource.new()
	src.texture = load(path.get_base_dir().path_join(info.image))
	src.texture_region_size = Vector2i(size, size)
	ts.add_source(src, 0)
	for n: String in info.tiles:
		var t: Dictionary = info.tiles[n]
		var cell := Vector2i(int(t.x), int(t.y)) / size
		src.create_tile(cell)
		var d := src.get_tile_data(cell, 0)
		d.set_custom_data("name", n)
		# the diamond fills the bottom of the cell, so the picture moves up by the difference of the centers
		d.texture_origin = Vector2i(0, (size - ts.tile_size.y) / 2 + int(t.get("raise", 0)))
		d.y_sort_origin = int(t.get("y_sort", 0))
		for poly: Array in t.get("solid", []):
			var points := PackedVector2Array()
			for i in range(0, poly.size(), 2):
				points.append(Vector2(poly[i], poly[i + 1]))
			d.add_collision_polygon(0)
			d.set_collision_polygon_points(0, d.get_collision_polygons_count(0) - 1, points)
		if t.has("terrain"):
			d.terrain_set = 0
			d.terrain = terrains.find(t.terrain.name)
			for side: String in SIDES:
				if int(t.terrain.sides) & int(info.terrain_sides[side]):
					d.set_terrain_peering_bit(SIDES[side], d.terrain)
	var out := path.get_basename() + ".tres"
	var err := ResourceSaver.save(ts, out)
	if err != OK:
		push_error("Cannot save %s: %s" % [out, error_string(err)])
		return false
	print("%s: %d tiles, terrains %s" % [out, src.get_tiles_count(), terrains])
	return true
