class_name AppFlow
extends Node

# 参考版本为 6.30；预览导航不代表原版流程，登录和玩法等尚未完成。
signal screen_requested(screen_id: StringName)

const INITIAL_SCREEN: StringName = &"framework_index"

func start() -> void:
	screen_requested.emit(INITIAL_SCREEN)

func request_screen(screen_id: StringName) -> void:
	screen_requested.emit(screen_id)
