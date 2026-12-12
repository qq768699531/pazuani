class_name FrameworkPreviewScreen
extends AppScreen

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
@onready var boundary_label: Label = $MarginContainer/CenterContainer/Body/BoundaryNotice

func _ready() -> void:
	title_label.text = screen_title
	description_label.text = screen_description
	game_icon_center.visible = is_catalog
	catalog_button.visible = not is_catalog
	preview_title_button.pressed.connect(_on_screen_selected.bind(&"pre_login"))
	preview_first_play_button.hide()
	preview_game_button.pressed.connect(_on_screen_selected.bind(&"secondary_interface"))
	preview_home_button.pressed.connect(_on_screen_selected.bind(&"home"))
	catalog_button.pressed.connect(_on_screen_selected.bind(&"framework_index"))
	boundary_label.text = "原作可见的通信加载层与错误弹窗已接入。\n登录和主页内容尚未完整观察；不联网，也不生成登录结果。"
	resized.connect(_fit_body)
	_fit_body()
	preview_title_button.grab_focus()

func _fit_body() -> void:
	var body := $MarginContainer/CenterContainer/Body as VBoxContainer
	body.custom_minimum_size.x = minf(560.0, maxf(0.0, size.x - 96.0))

func _on_screen_selected(screen_id: StringName) -> void:
	screen_requested.emit(screen_id)
