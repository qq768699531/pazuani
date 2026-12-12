extends SceneTree

var failures: int = 0
var checks: int = 0

func _initialize() -> void:
	if _run() != true:
		failures += 1
		push_error("Orb line shift test did not finish.")
	if "--verify-failure" in OS.get_cmdline_user_args():
		_check(false, "intentional runner failure")
	print("orb line shift checks: %d checks, %d failures" % [checks, failures])
	quit(1 if failures else 0)

func _check(condition: bool, message: String) -> void:
	checks += 1
	if not condition:
		failures += 1
		push_error("FAIL: " + message)

func _run() -> bool:
	var types := PackedInt32Array([10, 20, 30, 40])
	var enhanced := PackedByteArray([1, 0, 1, 0])
	var combined := PackedByteArray([0, 1, 0, 0])
	var shifted: OrbLineShift = OrbLineShift.apply(types, enhanced, combined, 1)
	_check(shifted != null, "supported line accepted")
	if shifted == null:
		return false
	_check(shifted.types == PackedInt32Array([40, 20, 10, 30]), "positive movement skips combined cells")
	_check(shifted.enhanced == PackedByteArray([0, 0, 1, 1]), "enhancement travels with its type")
	_check(types == PackedInt32Array([10, 20, 30, 40]) and enhanced == PackedByteArray([1, 0, 1, 0]),
		"input snapshots remain unchanged")
	shifted = OrbLineShift.apply(types, enhanced, combined, -1)
	_check(shifted.types == PackedInt32Array([30, 20, 40, 10]), "negative movement wraps in reverse")
	_check(OrbLineShift.apply(types, enhanced, combined, 3).types == types,
		"one movable cycle returns the original line")
	_check(OrbLineShift.apply(types, enhanced, combined, 0).types == types, "zero offset preserves data")
	_check(OrbLineShift.apply(types, enhanced, PackedByteArray([1, 1, 1, 1]), 1).types == types,
		"fully combined line does not move")
	_check(OrbLineShift.apply(types, enhanced, PackedByteArray([1, 1, 0, 1]), 2147483647).types == types,
		"one movable cell remains in place for large offsets")
	_check(OrbLineShift.apply(types, enhanced, combined, -2147483647).types
		== OrbLineShift.apply(types, enhanced, combined, -1).types,
		"large negative offset preserves cyclic mapping")
	var exhaustive_cases: int = 0
	for length: int in range(1, 6):
		for mask: int in range(1 << length):
			var line := PackedInt32Array()
			var plus := PackedByteArray()
			var marked := PackedByteArray()
			for index: int in range(length):
				line.append(index + 1)
				plus.append(index % 2)
				marked.append((mask >> index) & 1)
			for offset: int in range(-5, 6):
				var actual: OrbLineShift = OrbLineShift.apply(line, plus, marked, offset)
				var expected: OrbLineShift = _step_reference(line, plus, marked, offset)
				_check(actual != null and actual.types == expected.types and actual.enhanced == expected.enhanced,
					"bounded direct-step equivalence n=%d mask=%d offset=%d" % [length, mask, offset])
				exhaustive_cases += 1
	print("orb line direct-step cases: %d" % exhaustive_cases)
	if "--verify-invalid" in OS.get_cmdline_user_args():
		_check(OrbLineShift.apply(PackedInt32Array(), PackedByteArray(), PackedByteArray(), 1) == null,
			"empty input explicitly fails")
		_check(OrbLineShift.apply(types, PackedByteArray([0]), combined, 1) == null,
			"mismatched lengths explicitly fail")
		_check(OrbLineShift.apply(types, enhanced, PackedByteArray([0, 2, 0, 0]), 1) == null,
			"non-binary combined flag explicitly fails")
		_check(OrbLineShift.apply(types, PackedByteArray([0, 0, 2, 0]), combined, 1) == null,
			"non-binary enhanced flag explicitly fails")
		_check(OrbLineShift.apply(types, enhanced, combined, -2147483648) == null,
			"unsupported absolute-value boundary explicitly fails")
	return true

func _step_reference(types: PackedInt32Array, enhanced: PackedByteArray,
		combined: PackedByteArray, amount: int) -> OrbLineShift:
	var result := OrbLineShift.new()
	result.types = types.duplicate()
	result.enhanced = enhanced.duplicate()
	if amount == 0:
		return result
	for source: int in range(types.size()):
		if combined[source] != 0:
			continue
		var destination: int = source
		var steps: int = 0
		while steps < absi(amount):
			destination += 1 if amount > 0 else -1
			if destination < 0:
				destination += types.size()
			elif destination >= types.size():
				destination -= types.size()
			if combined[destination] == 0:
				steps += 1
		result.types[destination] = types[source]
		result.enhanced[destination] = enhanced[source]
	return result
