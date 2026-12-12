class_name CounterHealth
extends RefCounted

const WORD_MASK: int = 0xffffffff
const WORD_BASE: int = 4294967296

static func apply(health: int, raw_damage: int) -> Dictionary[String, int]:
	var applied: int = DamageAdjustment.cap_integer_damage(raw_damage)
	# Word subtraction avoids overflowing a signed intermediate before wrapping.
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
