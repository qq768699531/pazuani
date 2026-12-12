extends SceneTree

var failures: int = 0
var checks: int = 0

func _initialize() -> void:
	if _run() != true:
		failures += 1
		push_error("Damage adjustment test did not finish.")
	if "--verify-failure" in OS.get_cmdline_user_args():
		_check(false, "intentional runner failure")
	print("damage adjustment checks: %d checks, %d failures" % [checks, failures])
	quit(1 if failures else 0)

func _check(condition: bool, message: String) -> void:
	checks += 1
	if not condition:
		failures += 1
		push_error("FAIL: " + message)

func _expect(value: float, defense: int, expected: float, message: String) -> void:
	_check(DamageAdjustment.against_defense(value, defense) == expected, message)

func _run() -> bool:
	_expect(100.0, 20, 80.0, "ordinary defense subtraction")
	_expect(100.0, 100, 0.0, "equal defense preserves zero")
	_expect(100.0, 101, -1.0, "excess defense is not clamped")
	_expect(-5.0, 10, -15.0, "negative incoming value is retained")
	_expect(0.0, -10, 10.0, "negative defense increases the value")
	_expect(21.25, 2, 19.25, "fractional incoming damage remains fractional")
	_expect(0.0, 2147483647, 1.0, "special defense returns one")
	_expect(-100.0, 2147483647, 1.0, "special defense overrides negative incoming damage")
	_expect(1.0e30, 2147483647, 1.0, "special defense overrides large incoming damage")
	_expect(0.0, -2147483648, 2147483648.0, "minimum defense converts without integer subtraction")
	_expect(0.0, 2147483646, -2147483648.0, "ordinary large defense rounds before subtraction")
	_expect(16777217.0, 16777217, 0.0, "both operands round before subtraction")
	_expect(16777218.0, 16777217, 2.0, "defense conversion has single precision")
	_expect(16777216.0, -1, 16777216.0, "subtraction result rounds to single precision")
	_expect(1.00000006, 0, 1.0000001192092896, "incoming value rounds to single precision")
	_check(DamageAdjustment.cap_integer_damage(100) == 100, "small integer damage is unchanged")
	_check(DamageAdjustment.cap_integer_damage(999999999999999998) == 999999999999999998,
		"one below cap is unchanged")
	_check(DamageAdjustment.cap_integer_damage(999999999999999999) == 999999999999999999,
		"cap remains an exact integer")
	_check(DamageAdjustment.cap_integer_damage(1000000000000000000) == 999999999999999999,
		"one above cap does not lose integer precision")
	_check(DamageAdjustment.cap_integer_damage(9223372036854775807) == 999999999999999999,
		"maximum signed 64-bit damage is capped")
	_check(DamageAdjustment.cap_integer_damage(-9223372036854775807 - 1) == -9223372036854775807 - 1,
		"minimum signed 64-bit damage is not lower-clamped")
	_check(DamageAdjustment.cap_integer_damage(-5) == -5, "negative integer damage is retained")
	if "--verify-invalid" in OS.get_cmdline_user_args():
		_check(is_nan(DamageAdjustment.against_defense(NAN, 0)), "NaN has no valid result")
		_check(is_nan(DamageAdjustment.against_defense(INF, 2147483647)), "nonfinite input is outside supported scope")
		_check(is_nan(DamageAdjustment.against_defense(1.0e40, 0)), "single precision overflow has no valid result")
		_check(is_nan(DamageAdjustment.against_defense(100.0, -2147483649)), "defense below range is rejected")
		_check(is_nan(DamageAdjustment.against_defense(100.0, 2147483648)), "defense above range is rejected")
	return true
