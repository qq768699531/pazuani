class_name ExperienceProgress
extends RefCounted

# 阈值必须来自实际数据；结果为 1 不代表已经升级。
static func calculate(experience: int, current_threshold: int, next_threshold: int) -> float:
	for value: int in [experience, current_threshold, next_threshold]:
		if value < ScalarMath.MIN_INTEGER or value > ScalarMath.MAX_INTEGER:
			push_error("Experience progress requires actual signed 32-bit experience and thresholds.")
			return NAN
	var interval: int = ScalarMath.signed_integer(next_threshold - current_threshold)
	if interval < 1:
		return 1.0
	var gained: int = ScalarMath.signed_integer(experience - current_threshold)
	var numerator: float = ScalarMath.single_precision(float(gained))
	var denominator: float = ScalarMath.single_precision(float(interval))
	return minf(ScalarMath.single_precision(numerator / denominator), 1.0)
