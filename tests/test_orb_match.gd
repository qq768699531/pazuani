extends SceneTree

var failures: int = 0
var checks: int = 0

func _initialize() -> void:
	if _run() != true:
		failures += 1
		push_error("Orb match test did not finish.")
	if "--verify-failure" in OS.get_cmdline_user_args():
		_check(false, "intentional runner failure")
	print("orb match checks: %d checks, %d failures" % [checks, failures])
	quit(1 if failures else 0)

func _check(condition: bool, message: String) -> void:
	checks += 1
	if not condition:
		failures += 1
		push_error("FAIL: " + message)

func _run() -> bool:
	var result: OrbMatch = OrbMatch.evaluate(PackedInt32Array([7]), 1, 1, Vector2i.ZERO)
	_check(result != null, "valid board accepted")
	if result == null:
		return false
	_check(not result.matched and result.edge_count == 0, "single cell has no equal neighbor")
	result = OrbMatch.evaluate(PackedInt32Array([7, 7]), 2, 1, Vector2i.ZERO)
	_check(not result.matched and result.edge_count == 1, "two cells do not immediately reverse")
	result = OrbMatch.evaluate(PackedInt32Array([7, 7, 7]), 3, 1, Vector2i.ZERO)
	_check(not result.matched and result.edge_count == 2, "three cells are below the observed threshold")
	result = OrbMatch.evaluate(PackedInt32Array([7, 7, 7, 7]), 4, 1, Vector2i.ZERO)
	_check(result.matched and result.edge_count == 3, "third counted neighbor succeeds")
	_check(result.visited_cells == [Vector2i(0, 0), Vector2i(1, 0), Vector2i(2, 0)],
		"threshold succeeds before a fourth recursive invocation")
	result = OrbMatch.evaluate(PackedInt32Array([7, 0, 0, 7]), 2, 2, Vector2i.ZERO)
	_check(not result.matched and result.edge_count == 0, "diagonal equality is not adjacency")
	result = OrbMatch.evaluate(PackedInt32Array([7, 7, 7, 7]), 2, 2, Vector2i.ZERO)
	_check(result.matched and result.edge_count == 3, "square loop terminates at threshold")
	_check(result.visited_cells == [Vector2i(0, 0), Vector2i(0, 1), Vector2i(1, 1)],
		"loop follows down then right without immediate reversal")
	var branched := PackedInt32Array([0, 7, 0, 7, 7, 0, 0, 7, 0])
	result = OrbMatch.evaluate(branched, 3, 3, Vector2i(1, 1))
	_check(result.matched and result.edge_count == 3, "failed branches keep accumulated count")
	_check(result.visited_cells == [Vector2i(1, 1), Vector2i(1, 0), Vector2i(1, 2)],
		"up and down precede left; threshold prevents left recursion")
	result = OrbMatch.evaluate(PackedInt32Array([0, 7, 0, 7, 7, 0, 0, 0, 0]), 3, 3, Vector2i(1, 1))
	_check(not result.matched and result.edge_count == 2, "two failed branches do not gain a spurious count")
	result = OrbMatch.evaluate(PackedInt32Array([7, 7, 0, 7, 0, 0, 7, 0, 0]), 3, 3, Vector2i.ZERO)
	_check(result.matched and result.edge_count == 3, "bent connected arrangement is inspected without straight-line assumption")
	var types := PackedInt32Array([7, 7, 7, 7])
	var marked := PackedByteArray([0, 0, 0, 0])
	result = OrbMatch.scan(types, 2, 2, marked)
	_check(result.status == 2 and result.combined == PackedByteArray([1, 1, 1, 1]), "scan marks each successful current cell")
	_check(marked == PackedByteArray([0, 0, 0, 0]) and types == PackedInt32Array([7, 7, 7, 7]),
		"scan inputs remain unchanged")
	_check(result.visited_cells.count(Vector2i.ZERO) > 1, "separate scan probes can revisit the same cell")
	var shifted: OrbLineShift = OrbLineShift.apply(types.slice(0, 2), PackedByteArray([0, 1]),
		result.combined.slice(0, 2), 1)
	_check(shifted != null and shifted.types == types.slice(0, 2), "scan markers are compatible with line-shift skipping")
	var rescanned: OrbMatch = OrbMatch.scan(types, 2, 2, result.combined)
	_check(rescanned.status == 1 and rescanned.visited_cells.is_empty(), "already marked scan skips probes and reports existing marks")
	result = OrbMatch.scan(types, 2, 2, PackedByteArray([1, 0, 0, 0]))
	_check(result.status == 2 and result.combined == PackedByteArray([1, 1, 1, 1]),
		"already marked neighbors still participate in unmarked probes")
	result = OrbMatch.scan(PackedInt32Array([1, 2, 3, 4]), 2, 2, marked)
	_check(result.status == 0 and result.combined == marked, "no equality reports no marks")
	result = OrbMatch.scan(PackedInt32Array([1, 2, 3, 4]), 2, 2, PackedByteArray([0, 1, 0, 0]))
	_check(result.status == 1, "isolated existing mark is distinguished from new matches")
	var exhaustive: int = 0
	for mask: int in range(1 << 6):
		var board := PackedInt32Array()
		for index: int in range(6):
			board.append((mask >> index) & 1)
		for index: int in range(6):
			var origin := Vector2i(index % 3, index / 3)
			var actual: OrbMatch = OrbMatch.evaluate(board, 3, 2, origin)
			var expected := _reference(board, origin)
			_check(actual.matched == expected["matched"] and actual.edge_count == expected["count"]
				and actual.visited_cells == expected["trace"], "explicit direction reference mask=%d origin=%d" % [mask, index])
			exhaustive += 1
	print("orb match reference cases: %d" % exhaustive)
	if "--verify-invalid" in OS.get_cmdline_user_args():
		_check(OrbMatch.evaluate(PackedInt32Array(), 0, 0, Vector2i.ZERO) == null, "empty board explicitly rejected")
		_check(OrbMatch.evaluate(types, 3, 2, Vector2i.ZERO) == null, "dimension mismatch explicitly rejected")
		_check(OrbMatch.evaluate(types, 2, 2, Vector2i(-1, 0)) == null, "negative origin explicitly rejected")
		_check(OrbMatch.evaluate(types, 2, 2, Vector2i(2, 0)) == null, "outside origin explicitly rejected")
		_check(OrbMatch.scan(types, 2, 2, PackedByteArray([0])) == null, "short flag array explicitly rejected")
		_check(OrbMatch.scan(types, 2, 2, PackedByteArray([0, 2, 0, 0])) == null, "invalid flag explicitly rejected")
	return true

func _reference(board: PackedInt32Array, origin: Vector2i) -> Dictionary:
	var state: Dictionary = {"count": 0, "trace": []}
	state["matched"] = _reference_walk(board, origin, true, true, true, true, state)
	return state

func _reference_walk(board: PackedInt32Array, point: Vector2i, up: bool, down: bool,
		left: bool, right: bool, state: Dictionary) -> bool:
	state["trace"].append(point)
	if up and point.y > 0 and board[point.y * 3 + point.x] == board[(point.y - 1) * 3 + point.x]:
		state["count"] += 1
		if state["count"] > 2 or _reference_walk(board, point + Vector2i.UP, true, false, true, true, state):
			return true
	if down and point.y < 1 and board[point.y * 3 + point.x] == board[(point.y + 1) * 3 + point.x]:
		state["count"] += 1
		if state["count"] > 2 or _reference_walk(board, point + Vector2i.DOWN, false, true, true, true, state):
			return true
	if left and point.x > 0 and board[point.y * 3 + point.x] == board[point.y * 3 + point.x - 1]:
		state["count"] += 1
		if state["count"] > 2 or _reference_walk(board, point + Vector2i.LEFT, true, true, true, false, state):
			return true
	if right and point.x < 2 and board[point.y * 3 + point.x] == board[point.y * 3 + point.x + 1]:
		state["count"] += 1
		if state["count"] > 2 or _reference_walk(board, point + Vector2i.RIGHT, true, true, false, true, state):
			return true
	return false
