class_name ServerBattleCalculations
extends RefCounted

# 本地计算接口不代表已确认的服务端权威或战斗顺序。
static func counter(
		health: int,
		player_attack: int,
		sampled_percent: int,
		counter_rate: float,
		attribute_relation: int,
		selected_attribute_rate: float,
		skill_rate: float,
		sequence_rate: float,
		boost_rate: float,
		defense: int
) -> Dictionary:
	var damage: Dictionary[String, Variant] = CounterDamage.calculate(
		player_attack, sampled_percent, counter_rate, attribute_relation,
		selected_attribute_rate, skill_rate, sequence_rate, boost_rate, defense)
	if damage.is_empty():
		return {}
	var health_result: Dictionary[String, int] = CounterHealth.apply(health, damage["raw_damage"])
	return {"damage": damage, "health": health_result}
