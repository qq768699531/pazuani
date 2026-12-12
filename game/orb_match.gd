class_name OrbMatch
extends RefCounted

# 共享计数记录遍历边而非不同格数；访问记录仅用于检查。
var matched: bool = false
var edge_count: int = 0
var status: int = 0
var combined: PackedByteArray = PackedByteArray()
var visited_cells: Array[Vector2i] = []

var _types: PackedInt32Array = PackedInt32Array()
var _width: int = 0
var _height: int = 0

static func evaluate(types: PackedInt32Array, width: int, height: int, origin: Vector2i) -> OrbMatch:
	var result: OrbMatch = _create(types, width, height)
	if result == null:
		return null
	if origin.x < 0 or origin.y < 0 or origin.x >= width or origin.y >= height:
		push_error("Orb match origin must be inside the supplied board.")
		return null
	result.matched = result._walk(origin, 15)
	return result

static func scan(types: PackedInt32Array, width: int, height: int, marked: PackedByteArray) -> OrbMatch:
	var result: OrbMatch = _create(types, width, height)
	if result == null:
		return null
	if marked.size() != types.size():
		push_error("Orb match requires one combined flag for each board cell.")
		return null
	for flag: int in marked:
		if flag > 1:
			push_error("Orb match combined flags must be binary.")
			return null
	result.combined = marked.duplicate()
	for y: int in range(height):
		for x: int in range(width):
			var index: int = y * width + x
			if result.combined[index] != 0:
				if result.status == 0:
					result.status = 1
				continue
			result.edge_count = 0
			if result._walk(Vector2i(x, y), 15):
				result.combined[index] = 1
				result.status = 2
	return result

static func _create(types: PackedInt32Array, width: int, height: int) -> OrbMatch:
	if width < 1 or height < 1 or width > 2147483647 or height > 2147483647 or width * height != types.size():
		push_error("Orb match requires a non-empty rectangular board with matching dimensions.")
		return null
	var result := OrbMatch.new()
	result._types = types.duplicate()
	result._width = width
	result._height = height
	return result

func _walk(origin: Vector2i, directions: int) -> bool:
	visited_cells.append(origin)
	var offsets: Array[Vector2i] = [Vector2i.UP, Vector2i.DOWN, Vector2i.LEFT, Vector2i.RIGHT]
	var inverse: Array[int] = [2, 1, 8, 4]
	for direction: int in range(4):
		if (directions & (1 << direction)) == 0:
			continue
		var next: Vector2i = origin + offsets[direction]
		if next.x < 0 or next.y < 0 or next.x >= _width or next.y >= _height:
			continue
		if _types[origin.y * _width + origin.x] != _types[next.y * _width + next.x]:
			continue
		# 失败分支不回退共享计数。
		edge_count += 1
		if edge_count > 2:
			return true
		if _walk(next, 15 & ~inverse[direction]):
			return true
	return false
