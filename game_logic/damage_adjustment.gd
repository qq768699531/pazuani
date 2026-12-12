class_name DamageAdjustment
extends RefCounted

const MAX_DAMAGE: int = 999999999999999999

static func against_defense(value: float, defense: int) -> float:
	if not is_finite(value) or defense < ScalarMath.MIN_INTEGER or defense > ScalarMath.MAX_INTEGER:
		push_error("Damage adjustment requires finite damage and signed 32-bit defense.")
		return NAN
	var incoming: float = ScalarMath.single_precision(value)
	if not is_finite(incoming):
		push_error("Damage adjustment requires damage representable as finite single precision.")
		return NAN
	if defense == ScalarMath.MAX_INTEGER:
		return 1.0
	var converted_defense: float = ScalarMath.single_precision(float(defense))
	return ScalarMath.single_precision(incoming - converted_defense)

static func cap_integer_damage(damage: int) -> int:
	return mini(damage, MAX_DAMAGE)
