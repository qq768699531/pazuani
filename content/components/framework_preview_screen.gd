class_name FrameworkPreviewScreen
extends Control

@export var screen_title: String = "界面框架预览"
@export_multiline var screen_description: String = ""
@export var is_catalog: bool = false

@onready var title_label: Label = $MarginContainer/CenterContainer/Body/ScreenTitle
@onready var description_label: Label = $MarginContainer/CenterContainer/Body/ScreenDescription
@onready var game_icon_center: CenterContainer = $MarginContainer/CenterContainer/Body/GameIconCenter
@onready var catalog_button: Button = $MarginContainer/CenterContainer/Body/CatalogButton
@onready var preview_title_button: Button = $MarginContainer/CenterContainer/Body/PreviewTitleButton
@onready var preview_first_play_button: Button = $MarginContainer/CenterContainer/Body/PreviewFirstPlayButton
@onready var preview_game_button: Button = $MarginContainer/CenterContainer/Body/PreviewGameButton
@onready var preview_home_button: Button = $MarginContainer/CenterContainer/Body/PreviewHomeButton
@onready var account_debug_button: Button = $MarginContainer/CenterContainer/Body/AccountDebugButton
@onready var boundary_label: Label = $MarginContainer/CenterContainer/Body/BoundaryNotice
@onready var screen_navigation: AppScreen = $AppScreen

func _ready() -> void:
	title_label.text = screen_title
	description_label.text = screen_description
	game_icon_center.visible = is_catalog
	catalog_button.visible = not is_catalog
	account_debug_button.visible = is_catalog
	preview_title_button.pressed.connect(_on_screen_selected.bind(&"pre_login"))
	preview_first_play_button.hide()
	preview_game_button.pressed.connect(_on_screen_selected.bind(&"secondary_interface"))
	preview_home_button.pressed.connect(_on_screen_selected.bind(&"home"))
	account_debug_button.pressed.connect(_on_screen_selected.bind(&"account_debug"))
	catalog_button.pressed.connect(_on_screen_selected.bind(&"framework_index"))
	boundary_label.text = "Preview only. New service accounts are separate from the original Mobage login."
	resized.connect(_fit_body)
	_fit_body()
	preview_title_button.grab_focus()

func _fit_body() -> void:
	var body := $MarginContainer/CenterContainer/Body as VBoxContainer
	body.custom_minimum_size.x = minf(560.0, maxf(0.0, size.x - 96.0))

func _on_screen_selected(screen_id: StringName) -> void:
	screen_navigation.screen_requested.emit(screen_id)
