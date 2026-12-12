class_name DamageAdjustment
extends RefCounted

const MAX_DAMAGE: int = 999999999999999999

static func against_defense(value: float, defense: int) -> float:
	if not is_finite(value) or defense < ScalarMath.MIN_INTEGER or defense > ScalarMath.MAX_INTEGER:
		push_error(error_string(ERR_INVALID_PARAMETER))
		return NAN
	var incoming: float = PackedFloat32Array([value])[0]
	if not is_finite(incoming):
		push_error(error_string(ERR_INVALID_PARAMETER))
		return NAN
	if defense == ScalarMath.MAX_INTEGER:
		return 1.0
	var converted_defense: float = PackedFloat32Array([float(defense)])[0]
	return PackedFloat32Array([incoming - converted_defense])[0]

static func cap_integer_damage(damage: int) -> int:
	return mini(damage, MAX_DAMAGE)
