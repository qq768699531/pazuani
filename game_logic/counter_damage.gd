class_name CounterDamage
extends RefCounted

static func calculate(
	player_attack: int,
	sampled_percent: int,
	counter_rate: float,
	attribute_relation: int,
	selected_attribute_rate: float,
	skill_rate: float,
	sequence_rate: float,
	boost_rate: float,
	defense: int
) -> Dictionary[String, Variant]:
	for value: int in [player_attack, sampled_percent, attribute_relation, defense]:
		if value < ScalarMath.MIN_INTEGER or value > ScalarMath.MAX_INTEGER:
			push_error("Counter arithmetic requires actual signed 32-bit integer inputs.")
			return {}
	for value: float in [counter_rate, skill_rate, sequence_rate, boost_rate]:
		if not is_finite(value):
			push_error("Counter arithmetic requires actual finite rate inputs.")
			return {}
	var rates := PackedFloat32Array([counter_rate, skill_rate, boost_rate])
	for value: float in rates:
		if not is_finite(value):
			push_error("Counter arithmetic requires finite single precision rate inputs.")
			return {}
	var attack: float = ScalarMath.single_precision(float(player_attack))
	var percent: float = ScalarMath.single_precision(float(sampled_percent))
	var value: float = ScalarMath.single_precision(percent * ScalarMath.single_precision(0.01))
	value = ScalarMath.single_precision(value * attack)
	value = ScalarMath.single_precision(value * rates[0])
	if attribute_relation == 1 or attribute_relation == 2:
		var attribute_rate: float = ScalarMath.single_precision(selected_attribute_rate)
		if not is_finite(attribute_rate):
			push_error("Counter arithmetic requires the actual selected attribute rate.")
			return {}
		value = ScalarMath.single_precision(value * attribute_rate)
	value = ScalarMath.single_precision(rates[1] * value)
	var sequence_single: float = ScalarMath.single_precision(sequence_rate)
	if not is_finite(sequence_single):
		push_error("Counter arithmetic requires a sequence rate convertible to finite single precision.")
		return {}
	value = ScalarMath.single_precision(value * sequence_single)
	value = ScalarMath.single_precision(value * rates[2])
	if not is_finite(value):
		push_error("Counter arithmetic does not support nonfinite intermediate damage.")
		return {}
	var adjusted: float = DamageAdjustment.against_defense(value, defense)
	if not is_finite(adjusted):
		return {}
	if adjusted < -9223372036854775808.0 or adjusted >= 9223372036854775808.0:
		push_error("Counter arithmetic supports only damage convertible to a signed 64-bit integer.")
		return {}
	var raw_damage: int = int(adjusted)
	return {
		"before_defense": value,
		"after_defense": adjusted,
		"raw_damage": raw_damage,
		"capped_damage": DamageAdjustment.cap_integer_damage(raw_damage),
	}
