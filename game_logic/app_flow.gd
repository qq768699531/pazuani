class_name AppFlow
extends Node

signal screen_requested(screen_id: StringName)

const INITIAL_SCREEN: StringName = &"framework_index"

func start() -> void:
	screen_requested.emit(INITIAL_SCREEN)

func request_screen(screen_id: StringName) -> void:
	screen_requested.emit(screen_id)
