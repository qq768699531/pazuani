class_name CounterHealth
extends RefCounted

# 原版反击跳过禁用及非正生命值目标；此计算不负责选目标或判定死亡。
const WORD_MASK: int = 0xffffffff
const WORD_BASE: int = 4294967296

static func apply(health: int, raw_damage: int) -> Dictionary[String, int]:
	var applied: int = DamageAdjustment.cap_integer_damage(raw_damage)
	# 分字相减避免有符号中间值溢出，保留回绕结果。
	var low: int = (health & WORD_MASK) - (applied & WORD_MASK)
	var high: int = ((health >> 32) & WORD_MASK) - ((applied >> 32) & WORD_MASK)
	if low < 0:
		high -= 1
	var signed_high: int = ScalarMath.signed_integer(high)
	var wrapped: int = signed_high * WORD_BASE + (low & WORD_MASK)
	return {
		"raw_damage": raw_damage,
		"applied_damage": applied,
		"wrapped_health": wrapped,
		"health": maxi(wrapped, 0),
	}
