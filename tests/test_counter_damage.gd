extends SceneTree

var failures: int = 0
var checks: int = 0

func _initialize() -> void:
	if _run() != true:
		failures += 1
		push_error("Counter arithmetic test did not finish.")
	if "--verify-failure" in OS.get_cmdline_user_args():
		_check(false, "intentional runner failure")
	print("counter damage checks: %d checks, %d failures" % [checks, failures])
	quit(1 if failures else 0)

func _check(condition: bool, message: String) -> void:
	checks += 1
	if not condition:
		failures += 1
		push_error("FAIL: " + message)

func _same_float(actual: float, expected_bits: int) -> bool:
	var bytes := PackedByteArray()
	bytes.resize(4)
	bytes.encode_u32(0, expected_bits)
	var expected: float = bytes.decode_float(0)
	return PackedFloat64Array([actual]).to_byte_array() == PackedFloat64Array([expected]).to_byte_array()

func _verify_vector(vector: Dictionary) -> bool:
	var inputs: Dictionary = vector["inputs"]
	var result: Dictionary[String, Variant] = CounterDamage.calculate(
		int(inputs["player_attack"]), int(inputs["sampled_percent"]), float(inputs["counter_rate"]),
		int(inputs["attribute_relation"]), float(inputs["selected_attribute_rate"]),
		float(inputs["skill_rate"]), float(inputs["sequence_rate"]), float(inputs["boost_rate"]),
		int(inputs["defense"]))
	_check(not result.is_empty(), str(vector["label"]) + " produces a result")
	if result.is_empty():
		return false
	var expected: Dictionary = vector["expected"]
	_check(_same_float(float(result["before_defense"]), int(expected["before_defense_bits"])), str(vector["label"]) + " before defense")
	_check(_same_float(float(result["after_defense"]), int(expected["after_defense_bits"])), str(vector["label"]) + " after defense")
	_check(result["raw_damage"] == str(expected["raw_damage"]).to_int(), str(vector["label"]) + " raw integer")
	_check(result["capped_damage"] == str(expected["capped_damage"]).to_int(), str(vector["label"]) + " capped integer")
	return true

func _run() -> bool:
	var parser := JSON.new()
	var error: Error = parser.parse(FileAccess.get_file_as_string("res://tests/fixtures/counter_damage_vectors.json"))
	_check(error == OK, "vector fixture parses")
	if error != OK:
		push_error(parser.get_error_message())
		return false
	var fixture: Dictionary = parser.data
	var vectors: Array = fixture["vectors"]
	_check(vectors.size() == 279, "complete counter vector fixture")
	for vector: Dictionary in vectors:
		if _verify_vector(vector) != true:
			failures += 1
			push_error("Counter vector did not finish.")
	var neutral: Dictionary[String, Variant] = CounterDamage.calculate(100, 100, 1.0, 0, NAN, 1.0, 1.0, 1.0, 20)
	_check(not neutral.is_empty() and neutral["raw_damage"] == 80, "neutral branch does not read unused attribute rate")
	var other: Dictionary[String, Variant] = CounterDamage.calculate(100, 100, 1.0, -1, NAN, 1.0, 1.0, 1.0, 20)
	_check(not other.is_empty() and other["raw_damage"] == 80, "other relation omits attribute multiplication")
	if "--verify-invalid" in OS.get_cmdline_user_args():
		_check(CounterDamage.calculate(2147483648, 100, 1.0, 0, 1.0, 1.0, 1.0, 1.0, 0).is_empty(), "attack outside integer range")
		_check(CounterDamage.calculate(100, -2147483649, 1.0, 0, 1.0, 1.0, 1.0, 1.0, 0).is_empty(), "sample outside integer range")
		_check(CounterDamage.calculate(100, 100, 1.0, 2147483648, 1.0, 1.0, 1.0, 1.0, 0).is_empty(), "relation outside integer range")
		_check(CounterDamage.calculate(100, 100, 1.0, 0, 1.0, 1.0, 1.0, 1.0, 2147483648).is_empty(), "defense outside integer range")
		_check(CounterDamage.calculate(100, 100, NAN, 0, 1.0, 1.0, 1.0, 1.0, 0).is_empty(), "nonfinite counter rate")
		_check(CounterDamage.calculate(100, 100, 1.0, 1, NAN, 1.0, 1.0, 1.0, 0).is_empty(), "missing selected attribute rate")
		_check(CounterDamage.calculate(100, 100, 1.0, 0, 1.0, 1.0, 1.0e300, 1.0, 0).is_empty(), "sequence conversion overflow")
		_check(CounterDamage.calculate(100, 100, 1.0e40, 0, 1.0, 1.0, 1.0, 1.0, 0).is_empty(), "rate conversion overflow")
		_check(CounterDamage.calculate(100, 100, 1.0, 0, 1.0, 1.0e30, 1.0e30, 1.0, 0).is_empty(), "intermediate damage overflow")
		_check(CounterDamage.calculate(1, 100, 1.0, 0, 1.0, 9223372036854775808.0, 1.0, 1.0, 0).is_empty(), "positive integer conversion overflow")
		_check(CounterDamage.calculate(1, 100, 1.0, 0, 1.0, -1.0e19, 1.0, 1.0, 0).is_empty(), "negative integer conversion overflow")
	return true
