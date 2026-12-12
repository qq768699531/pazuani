extends SceneTree

var failures: int = 0
var checks: int = 0

func _initialize() -> void:
	if _run() != true:
		failures += 1
		push_error("Battle attack test did not finish.")
	if "--verify-failure" in OS.get_cmdline_user_args():
		_check(false, "intentional runner failure")
	print("battle attack checks: %d checks, %d failures" % [checks, failures])
	quit(1 if failures else 0)

func _check(condition: bool, message: String) -> void:
	checks += 1
	if not condition:
		failures += 1
		push_error("FAIL: " + message)

func _run() -> bool:
	_check(BattleAttack.calculate(100, 2.5, 1, 0, 7) == {"effective_level": 1, "value": 107},
		"first level has no growth and includes flat bonus")
	_check(BattleAttack.calculate(100, 2.5, 4, 0, 7)["value"] == 114,
		"fractional growth truncates before base and bonus addition")
	_check(BattleAttack.calculate(100, 2.5, 4, 2, 7) == {"effective_level": 6, "value": 119},
		"level adjustment precedes growth calculation")
	_check(BattleAttack.calculate(100, -2.5, 4, 0, 0)["value"] == 93,
		"negative product truncates towards zero rather than floor")
	_check(BattleAttack.calculate(100, 2.5, 0, 0, 0) == {"effective_level": 0, "value": 98},
		"zero level is not clamped upward")
	_check(BattleAttack.calculate(100, 2.5, -2, 0, 0)["value"] == 93,
		"negative effective level is not clamped upward")
	_check(BattleAttack.calculate(100, 1.0, 9998, 0, 0) == {"effective_level": 9998, "value": 10097},
		"level below upper limit is unchanged")
	_check(BattleAttack.calculate(100, 1.0, 9999, 0, 0) == {"effective_level": 9999, "value": 10098},
		"level at upper limit is accepted")
	_check(BattleAttack.calculate(100, 1.0, 10000, 0, 0) == {"effective_level": 9999, "value": 10098},
		"level above upper limit is capped")
	_check(BattleAttack.calculate(100, 1.0, 9998, 2, 0)["effective_level"] == 9999,
		"adjustment is included before upper cap")
	_check(BattleAttack.calculate(0, 1.99999999, 2, 0, 0)["value"] == 2,
		"double rate converts to single precision before multiplication")
	_check(BattleAttack.calculate(0, 0.33333333, 4, 0, 0)["value"] == 1,
		"single-precision product rounds before integer conversion")
	_check(BattleAttack.calculate(2147483647, 0.0, 1, 0, 1)["value"] == -2147483648,
		"final addition wraps as signed 32-bit")
	_check(BattleAttack.calculate(-2147483648, 0.0, 1, 0, -1)["value"] == 2147483647,
		"negative final addition wraps as signed 32-bit")
	_check(BattleAttack.calculate(1, 0.0, 2147483647, 1, 0) == {"effective_level": -2147483648, "value": 1},
		"level sum wraps before signed comparison and level subtraction wraps")
	_check(BattleAttack.calculate(0, 1.0, -2147483648, -1, 0) == {"effective_level": 9999, "value": 9998},
		"negative level sum wraps before upper cap")
	_check(BattleAttack.calculate(100, 0.0, 20, 0, -30)["value"] == 70,
		"negative flat bonus is retained")
	var earlier: Dictionary[String, int] = BattleAttack.calculate(100, 2.5, 4, 0, 7)
	BattleAttack.calculate(200, 3.0, 7, 2, 8)
	_check(earlier == BattleAttack.calculate(100, 2.5, 4, 0, 7),
		"repeated evaluation is independent of earlier calls")
	if "--verify-invalid" in OS.get_cmdline_user_args():
		_check(BattleAttack.calculate(2147483648, 1.0, 1, 0, 0).is_empty(),
			"out-of-range input explicitly returns no result")
		_check(BattleAttack.calculate(0, NAN, 1, 0, 0).is_empty(),
			"non-finite rate explicitly returns no result")
		_check(BattleAttack.calculate(0, 2147483648.0, 2, 0, 0).is_empty(),
			"unsupported conversion explicitly returns no result")
	return true
