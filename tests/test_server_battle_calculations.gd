extends SceneTree

const BattleCalculations = preload("res://server/battle_calculations.gd")

var failures: int = 0
var checks: int = 0

func _initialize() -> void:
	if _run() != true:
		failures += 1
		print("Server calculation test did not finish.")
	if "--verify-failure" in OS.get_cmdline_user_args():
		_check(false, "intentional runner failure")
	print("server calculation checks: %d checks, %d failures" % [checks, failures])
	quit(1 if failures else 0)

func _check(condition: bool, message: String) -> void:
	checks += 1
	if not condition:
		failures += 1
		print("FAIL: " + message)

func _run() -> bool:
	var normal: Dictionary = BattleCalculations.counter(100, 100, 100, 1.0, 0, 1.0, 1.0, 1.0, 1.0, 20)
	_check(not normal.is_empty(), "normal result")
	if normal.is_empty():
		return false
	_check(normal["damage"]["raw_damage"] == 80, "defense applied")
	_check(normal["health"]["health"] == 20, "health reduced")
	var lethal: Dictionary = BattleCalculations.counter(50, 100, 100, 1.0, 0, 1.0, 1.0, 1.0, 1.0, 20)
	_check(not lethal.is_empty(), "lethal result")
	if lethal.is_empty():
		return false
	_check(lethal["health"]["wrapped_health"] == -30, "unclamped health retained")
	_check(lethal["health"]["health"] == 0, "health clamped to zero")
	var invalid: Dictionary = BattleCalculations.counter(100, 100, 100, NAN, 0, 1.0, 1.0, 1.0, 1.0, 20)
	_check(invalid.is_empty(), "invalid damage does not produce health")
	return true
