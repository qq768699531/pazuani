extends SceneTree

var failures: int = 0
var checks: int = 0

func _initialize() -> void:
	if _run() != true:
		failures += 1
		push_error("Character shake test did not finish.")
	if "--verify-failure" in OS.get_cmdline_user_args():
		_check(false, "intentional runner failure")
	print("character shake checks: %d checks, %d failures" % [checks, failures])
	quit(1 if failures else 0)

func _check(condition: bool, message: String) -> void:
	checks += 1
	if not condition:
		failures += 1
		push_error("FAIL: " + message)

func _run() -> bool:
	var random := RandomNumberGenerator.new()
	random.seed = 42
	var motion := CharacterShake.new()
	var target := Node3D.new()
	target.position = Vector3(10.0, 20.0, 30.0)
	var original: Vector3 = target.position
	_check(not motion.is_active(), "new model is inactive")
	_check(motion.advance(original, 0.125, random) == original, "idle does not move the target")
	_check(motion.start(original, 0.25, 2.0), "start accepts supported input")
	_check(motion.is_active(), "positive duration is active")
	for frame: int in range(3):
		target.position.z = 31.0 + frame
		target.position = motion.advance(target.position, 0.1, random)
		_check(target.position.x >= 8.0 and target.position.x <= 12.0
			and target.position.y >= 18.0 and target.position.y <= 22.0,
			"both coordinates remain inside the original bounds")
		_check(target.position.z == 31.0 + frame, "sampling preserves the current depth")
	_check(motion.remaining < 0.0 and not motion.is_active(), "overshoot remains negative this frame")
	target.position = motion.advance(target.position, 0.1, random)
	_check(target.position == original and motion.remaining == 0.0, "next frame restores all original coordinates")
	_check(motion.start(original, 0.125, 0.0), "zero amplitude accepted")
	target.position = motion.advance(Vector3(11.0, 21.0, 99.0), 0.125, random)
	_check(target.position == Vector3(10.0, 20.0, 99.0), "zero amplitude samples the original plane")
	_check(motion.remaining == 0.0 and not motion.is_active(), "exact expiration is inactive")
	var idle_random_state: int = random.state
	_check(motion.advance(target.position, 0.5, random) == target.position,
		"exact zero does not take the negative-time restoration branch")
	_check(random.state == idle_random_state, "idle does not consume random samples")
	_check(motion.start(Vector3(40.0, 50.0, 60.0), 0.5, 0.0), "restart accepted")
	target.position = motion.advance(target.position, 0.25, random)
	_check(target.position == Vector3(40.0, 50.0, 99.0), "restart replaces the saved plane")
	_check(motion.start(original, -0.125, 0.0), "finite negative duration retained")
	_check(motion.advance(target.position, 0.0, random) == original, "negative initial duration restores immediately")
	_check(motion.start(original, 0.0, 2.0), "zero duration accepted")
	_check(motion.advance(Vector3.ONE, 0.25, random) == Vector3.ONE, "zero duration never moves target")
	var expected := RandomNumberGenerator.new()
	expected.seed = 7
	random.seed = 7
	_check(motion.start(original, 1.0, 2.0), "sampling order test starts")
	var x: float = expected.randf_range(8.0, 12.0)
	var y: float = expected.randf_range(18.0, 22.0)
	_check(motion.advance(original, 0.0, random) == Vector3(x, y, 30.0), "horizontal sample precedes vertical sample")
	_check(motion.start(original, 0.3, 0.0), "single-precision timing test starts")
	_check(motion.remaining == PackedFloat32Array([0.3])[0], "duration storage uses single precision")
	var expected_time: float = PackedFloat32Array([motion.remaining - PackedFloat32Array([0.1])[0]])[0]
	motion.advance(original, 0.1, random)
	_check(motion.remaining == expected_time, "frame subtraction uses single precision")
	var small_origin := Vector3(0.123, 0.456, 0.789)
	_check(motion.start(small_origin, 0.25, 0.234), "single-precision amplitude test starts")
	var width: float = PackedFloat32Array([0.234])[0]
	_check(motion.horizontal_range == Vector2(small_origin.x - width, small_origin.x + width)
		and motion.vertical_range == Vector2(small_origin.y - width, small_origin.y + width),
		"amplitude rounds before bound arithmetic")
	target.free()
	return true
