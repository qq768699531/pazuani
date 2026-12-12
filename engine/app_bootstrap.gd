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

var current_screen: Control

func _ready() -> void:
	app_flow.screen_requested.connect(_show_screen)
	app_flow.start()

func _show_screen(screen_id: StringName) -> void:
	if not CONTENT_SCENES.has(screen_id):
		push_error("Unknown framework preview screen: " + String(screen_id))
		return

	var scene_root: Node = CONTENT_SCENES[screen_id].instantiate()
	var next_screen: Control = scene_root as Control
	if next_screen == null:
		push_error("Content scene root is not a Control: " + String(screen_id))
		scene_root.free()
		return

	var screen_navigation: AppScreen = next_screen.get_node_or_null("AppScreen") as AppScreen
	if screen_navigation == null:
		push_error("Content scene is missing its AppScreen component: " + String(screen_id))
		next_screen.free()
		return

	screen_navigation.screen_requested.connect(app_flow.request_screen)
	if is_instance_valid(current_screen):
		screen_host.remove_child(current_screen)
		current_screen.queue_free()

	current_screen = next_screen
	screen_host.add_child(current_screen)
