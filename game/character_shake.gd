class_name CharacterShake
extends RefCounted

# 触发条件及原版随机序列尚未确认。
var remaining: float = 0.0
var origin: Vector3 = Vector3.ZERO
var horizontal_range: Vector2 = Vector2.ZERO
var vertical_range: Vector2 = Vector2.ZERO

func start(position: Vector3, duration: float, amplitude: float) -> bool:
	if not position.is_finite() or not is_finite(duration) or not is_finite(amplitude) or amplitude < 0.0:
		push_error("Character shake requires finite inputs and a non-negative amplitude.")
		return false
	var time: float = _single(duration)
	var width: float = _single(amplitude)
	var horizontal := Vector2(position.x - width, position.x + width)
	var vertical := Vector2(position.y - width, position.y + width)
	if not is_finite(time) or not is_finite(width) or not horizontal.is_finite() or not vertical.is_finite():
		push_error("Character shake inputs exceed the supported single-precision range.")
		return false
	origin = position
	horizontal_range = horizontal
	vertical_range = vertical
	remaining = time
	return true

func is_active() -> bool:
	return remaining > 0.0

func advance(position: Vector3, delta: float, random: RandomNumberGenerator) -> Vector3:
	if not position.is_finite() or not is_finite(delta) or delta < 0.0 or random == null:
		push_error("Character shake requires a finite position, non-negative frame time and random source.")
		return position
	var frame_time: float = _single(delta)
	if not is_finite(frame_time):
		push_error("Character shake frame time exceeds the supported single-precision range.")
		return position
	if remaining < 0.0:
		remaining = 0.0
		return origin
	if remaining > 0.0:
		remaining = _single(remaining - frame_time)
		return Vector3(
			random.randf_range(horizontal_range.x, horizontal_range.y),
			random.randf_range(vertical_range.x, vertical_range.y),
			position.z
		)
	return position

func _single(value: float) -> float:
	return PackedFloat32Array([value])[0]
