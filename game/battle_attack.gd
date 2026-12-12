class_name BattleAttack
extends RefCounted

# 此处计算敌方槽位属性，不代表最终伤害或角色等级上限。
const MIN_INTEGER: int = ScalarMath.MIN_INTEGER
const MAX_INTEGER: int = ScalarMath.MAX_INTEGER
const MAX_EFFECTIVE_LEVEL: int = 9999

static func calculate(base: int, growth: float, level: int, adjustment: int, bonus: int) -> Dictionary[String, int]:
	for value: int in [base, level, adjustment, bonus]:
		if value < MIN_INTEGER or value > MAX_INTEGER:
			push_error("Battle attack requires signed 32-bit integer inputs.")
			return {}
	if not is_finite(growth):
		push_error("Battle attack requires a finite growth rate.")
		return {}
	var effective_level: int = mini(ScalarMath.signed_integer(level + adjustment), MAX_EFFECTIVE_LEVEL)
	var steps: int = ScalarMath.signed_integer(effective_level - 1)
	var rate: float = ScalarMath.single_precision(growth)
	var product: float = ScalarMath.single_precision(ScalarMath.single_precision(float(steps)) * rate)
	if not is_finite(product) or product < MIN_INTEGER or product >= 2147483648.0:
		push_error("Battle attack growth exceeds the supported integer conversion range.")
		return {}
	var growth_value: int = int(product)
	return {
		"effective_level": effective_level,
		"value": ScalarMath.signed_integer(base + bonus + growth_value),
	}
