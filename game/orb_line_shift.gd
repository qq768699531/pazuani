class_name OrbLineShift
extends RefCounted

# 仅处理数据映射；原版操作、时机和消除流程尚未确认。
var types: PackedInt32Array = PackedInt32Array()
var enhanced: PackedByteArray = PackedByteArray()

static func apply(source_types: PackedInt32Array, source_enhanced: PackedByteArray,
		combined: PackedByteArray, amount: int) -> OrbLineShift:
	var length: int = source_types.size()
	if length == 0 or source_enhanced.size() != length or combined.size() != length:
		push_error("Orb line shift requires equally sized non-empty line arrays.")
		return null
	if amount < -2147483647 or amount > 2147483647:
		push_error("Orb line shift excludes offsets outside the supported signed 32-bit range.")
		return null
	var movable: Array[int] = []
	for index: int in range(length):
		if source_enhanced[index] > 1 or combined[index] > 1:
			push_error("Orb line shift requires binary enhanced and combined flags.")
			return null
		if combined[index] == 0:
			movable.append(index)
	var result := OrbLineShift.new()
	result.types = source_types.duplicate()
	result.enhanced = source_enhanced.duplicate()
	if amount == 0 or movable.is_empty():
		return result
	for index: int in range(movable.size()):
		var source: int = movable[index]
		var destination: int = movable[posmod(index + amount, movable.size())]
		result.types[destination] = source_types[source]
		result.enhanced[destination] = source_enhanced[source]
	return result
