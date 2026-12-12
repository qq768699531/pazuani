class_name AppBootstrap
extends Node

# 这些入口仅供本地预览，不代表已确认的原版转场。
const CONTENT_SCENES: Dictionary[StringName, PackedScene] = {
	&"framework_index": preload("res://content/screens/framework_index.tscn"),
	&"framework_title": preload("res://content/screens/framework_title.tscn"),
	&"framework_first_play": preload("res://content/screens/framework_first_play.tscn"),
	&"framework_game": preload("res://content/screens/framework_game.tscn"),
	&"framework_home": preload("res://content/screens/framework_home.tscn"),
	&"pre_login": preload("res://content/screens/pre_login.tscn"),
	&"account_debug": preload("res://content/screens/account_debug.tscn"),
	&"home": preload("res://content/screens/home.tscn"),
	&"secondary_interface": preload("res://content/screens/secondary_interface.tscn"),
}

@onready var app_flow: AppFlow = $AppFlow
@onready var screen_host: Control = $ScreenHost

var current_screen: AppScreen

func _ready() -> void:
	app_flow.screen_requested.connect(_show_screen)
	app_flow.start()

func _show_screen(screen_id: StringName) -> void:
	if not CONTENT_SCENES.has(screen_id):
		push_error("Unknown framework preview screen: " + String(screen_id))
		return

	var next_screen: AppScreen = CONTENT_SCENES[screen_id].instantiate() as AppScreen
	if next_screen == null:
		push_error("Content scene is not an AppScreen: " + String(screen_id))
		return

	next_screen.screen_requested.connect(app_flow.request_screen)
	if is_instance_valid(current_screen):
		screen_host.remove_child(current_screen)
		current_screen.queue_free()

	current_screen = next_screen
	screen_host.add_child(current_screen)
