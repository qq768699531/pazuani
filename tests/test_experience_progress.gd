extends SceneTree

var failures: int = 0
var checks: int = 0

func _initialize() -> void:
	if _run() != true:
		failures += 1
		push_error("Experience progress test did not finish.")
	if "--verify-failure" in OS.get_cmdline_user_args():
		_check(false, "intentional runner failure")
	print("experience progress checks: %d checks, %d failures" % [checks, failures])
	quit(1 if failures else 0)

func _check(condition: bool, message: String) -> void:
	checks += 1
	if not condition:
		failures += 1
		push_error("FAIL: " + message)

func _run() -> bool:
	_check(ExperienceProgress.calculate(100, 100, 200) == 0.0, "current threshold has zero progress")
	_check(ExperienceProgress.calculate(150, 100, 200) == 0.5, "middle of interval")
	_check(ExperienceProgress.calculate(200, 100, 200) == 1.0, "next threshold has full progress")
	_check(ExperienceProgress.calculate(300, 100, 200) == 1.0, "progress caps at one")
	_check(ExperienceProgress.calculate(50, 100, 200) == -0.5, "negative progress is not clamped to zero")
	_check(ExperienceProgress.calculate(-100, 100, 200) == -2.0, "negative progress is not bounded below")
	_check(ExperienceProgress.calculate(0, 100, 100) == 1.0, "equal thresholds return one")
	_check(ExperienceProgress.calculate(0, 100, 99) == 1.0, "reversed interval returns one")
	_check(ExperienceProgress.calculate(100, 100, 101) == 0.0, "smallest positive interval is divided")
	_check(ExperienceProgress.calculate(1, 0, 3) == PackedFloat32Array([1.0 / 3.0])[0],
		"division rounds to single precision")
	_check(ExperienceProgress.calculate(16777217, 0, 16777218) == PackedFloat32Array([16777216.0 / 16777218.0])[0],
		"integer conversion rounds before division")
	_check(ExperienceProgress.calculate(0, -2147483648, 2147483647) == 1.0,
		"interval subtraction wraps to negative before branch")
	_check(ExperienceProgress.calculate(-2147483648, 2147483647, -2147483648) == 1.0,
		"both differences wrap to positive one")
	_check(ExperienceProgress.calculate(2147483647, -1, 0) == -2147483648.0,
		"experience subtraction wraps before signed conversion")
	_check(ExperienceProgress.calculate(0, 0, 0) == 1.0, "explicit zero thresholds take degenerate branch")
	var earlier: float = ExperienceProgress.calculate(150, 100, 200)
	ExperienceProgress.calculate(5, 0, 10)
	_check(earlier == ExperienceProgress.calculate(150, 100, 200), "calculation has no retained state")
	if "--verify-invalid" in OS.get_cmdline_user_args():
		_check(is_nan(ExperienceProgress.calculate(2147483648, 0, 1)), "invalid experience produces no finite result")
		_check(is_nan(ExperienceProgress.calculate(0, -2147483649, 1)), "invalid current threshold produces no finite result")
		_check(is_nan(ExperienceProgress.calculate(0, 0, 2147483648)), "invalid next threshold produces no finite result")
	return true
