class_name ScalarMath
extends RefCounted

const MIN_INTEGER: int = -2147483648
const MAX_INTEGER: int = 2147483647

static func single_precision(value: float) -> float:
	return PackedFloat32Array([value])[0]

static func signed_integer(value: int) -> int:
	return ((value + 2147483648) & 0xffffffff) - 2147483648
