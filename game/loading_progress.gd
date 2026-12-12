class_name LoadingProgress
extends RefCounted

# 预览没有真实请求；调用方须提供数量并在每个周期结束时清零。
signal changed(completed: int, total: int)

const MAX_REQUEST_COUNT: int = 2147483647

var completed: int = 0
var total: int = 0

func observe_pending(io_pending: int, network_pending: int) -> bool:
	if io_pending < 0 or network_pending < 0 or io_pending > MAX_REQUEST_COUNT - network_pending:
		push_error("Pending request counts must be non-negative and fit a signed 32-bit total.")
		return false
	var pending: int = io_pending + network_pending
	var next_total: int = maxi(total, pending)
	var next_completed: int = maxi(completed, next_total - pending)
	if next_total != total or next_completed != completed:
		total = next_total
		completed = next_completed
		changed.emit(completed, total)
	return true

func reset() -> void:
	if completed != 0 or total != 0:
		completed = 0
		total = 0
		changed.emit(completed, total)
