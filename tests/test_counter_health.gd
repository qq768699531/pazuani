extends SceneTree

var failures: int = 0
var checks: int = 0

func _initialize() -> void:
	if _run() != true:
		failures += 1
		push_error("Counter health test did not finish.")
	if "--verify-failure" in OS.get_cmdline_user_args():
		_check(false, "intentional runner failure")
	print("counter health checks: %d checks, %d failures" % [checks, failures])
	quit(1 if failures else 0)

func _check(condition: bool, message: String) -> void:
	checks += 1
	if not condition:
		failures += 1
		push_error("FAIL: " + message)

func _verify_vector(vector: Dictionary) -> bool:
	var health: int = str(vector["health"]).to_int()
	var raw: int = str(vector["raw_damage"]).to_int()
	if vector.has("counter_inputs"):
		var inputs: Dictionary = vector["counter_inputs"]
		var damage: Dictionary[String, Variant] = CounterDamage.calculate(
			int(inputs["player_attack"]), int(inputs["sampled_percent"]), float(inputs["counter_rate"]),
			int(inputs["attribute_relation"]), float(inputs["selected_attribute_rate"]),
			float(inputs["skill_rate"]), float(inputs["sequence_rate"]), float(inputs["boost_rate"]),
			int(inputs["defense"]))
		_check(not damage.is_empty(), str(vector["label"]) + " counter result")
		if damage.is_empty():
			return false
		_check(damage["raw_damage"] == raw, str(vector["label"]) + " raw counter input")
		raw = int(damage["raw_damage"])
	var result: Dictionary[String, int] = CounterHealth.apply(health, raw)
	var expected: Dictionary = vector["expected"]
	_check(result.size() == 4, str(vector["label"]) + " result shape")
	_check(result["raw_damage"] == raw, str(vector["label"]) + " raw damage preserved")
	_check(result["applied_damage"] == str(expected["applied_damage"]).to_int(), str(vector["label"]) + " capped damage")
	_check(result["wrapped_health"] == str(expected["wrapped_health"]).to_int(), str(vector["label"]) + " wrapped subtraction")
	_check(result["health"] == str(expected["health"]).to_int(), str(vector["label"]) + " zero clamp")
	return true

func _run() -> bool:
	var parser := JSON.new()
	var error: Error = parser.parse(FileAccess.get_file_as_string("res://tests/fixtures/counter_health_vectors.json"))
	_check(error == OK, "health fixture parses")
	if error != OK:
		push_error(parser.get_error_message())
		return false
	var fixture: Dictionary = parser.data
	var vectors: Array = fixture["vectors"]
	_check(vectors.size() == 42, "complete health fixture")
	for vector: Dictionary in vectors:
		if _verify_vector(vector) != true:
			failures += 1
			push_error("Counter health vector did not finish.")
	return true
