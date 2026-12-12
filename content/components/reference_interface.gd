class_name ReferenceInterface
extends Control

enum Category { PRE_LOGIN, HOME, SECONDARY }

const LoadingAtlas: Texture2D = preload("res://content/art/UI_loading.png")
const WindowAtlas: Texture2D = preload("res://content/art/UI_subWindow.png")
const FRAME_SIZE: Vector2 = Vector2(720, 1232)

@export var category: Category = Category.PRE_LOGIN

@onready var heading: Label = $Margin/Body/Heading
@onready var boundary: Label = $Margin/Body/Boundary
@onready var catalog: Button = $Margin/Body/Navigation/Catalog
@onready var toggle: Button = $Margin/Body/Navigation/Toggle
@onready var frame: Control = $Margin/Body/Aspect/ReferenceFrame
@onready var canvas: Control = $Margin/Body/Aspect/ReferenceFrame/Communication
@onready var notice: Label = $Margin/Body/ActionNotice
@onready var screen_navigation: AppScreen = $AppScreen

var error_panel: Control
var retry_button: Button
var exit_button: Button
var loading_progress: LoadingProgress = LoadingProgress.new()

func _ready() -> void:
	if category == Category.PRE_LOGIN:
		heading.hide()
		boundary.hide()
		$Margin/Body/Navigation.hide()
		notice.hide()
		for side: String in ["margin_left", "margin_right", "margin_top", "margin_bottom"]:
			$Margin.add_theme_constant_override(side, 0)
		frame.focus_mode = Control.FOCUS_ALL
	match category:
		Category.PRE_LOGIN:
			heading.text = "进入游戏前 · 登录"
			boundary.text = "已观察启动通信错误；平台登录画面及出现时机未确认。"
		Category.HOME:
			heading.text = "游戏前 · 主界面"
			boundary.text = "目前只观察到通信加载层；尚未显示原版主页内容。"
		Category.SECONDARY:
			heading.text = "游戏中 · 次要界面"
			boundary.text = "复原可见的通用通信界面；不能据此认定其游戏内挂接时机。"
	catalog.pressed.connect(_return_to_catalog)
	toggle.pressed.connect(_toggle_error)
	frame.resized.connect(_fit_reference)
	_build_loading_layer()
	_build_error_panel()
	error_panel.visible = category != Category.HOME
	_fit_reference()
	if category == Category.PRE_LOGIN:
		frame.grab_focus()
	else:
		catalog.grab_focus()

func _unhandled_input(event: InputEvent) -> void:
	if category == Category.PRE_LOGIN and event.is_action_pressed("ui_cancel"):
		get_viewport().set_input_as_handled()
		_return_to_catalog()

func _atlas(texture: Texture2D, region: Rect2) -> AtlasTexture:
	var result := AtlasTexture.new()
	result.atlas = texture
	result.region = region
	return result

func _image(parent: Control, node_name: String, texture: AtlasTexture, rectangle: Rect2) -> TextureRect:
	var image := TextureRect.new()
	image.name = node_name
	image.texture = texture
	image.position = rectangle.position
	image.size = rectangle.size
	image.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	image.mouse_filter = Control.MOUSE_FILTER_IGNORE
	parent.add_child(image)
	return image

# 原版加载动画时序尚未确认，预览图案暂保持静态。
func _build_loading_layer() -> void:
	var background := ColorRect.new()
	background.name = "BlackBackground"
	background.color = Color.BLACK
	background.size = FRAME_SIZE
	background.mouse_filter = Control.MOUSE_FILTER_IGNORE
	canvas.add_child(background)
	for row: int in [0, 1152]:
		for column: int in range(8):
			var width: int = mini(96, 720 - column * 96)
			_image(canvas, "Wave%d_%d" % [row, column],
				_atlas(LoadingAtlas, Rect2(289, 4, width, 80)), Rect2(column * 96, row, width, 80))
	_image(canvas, "Cloud", _atlas(LoadingAtlas, Rect2(2, 104, 155, 111)), Rect2(565, 1041, 155, 111))
	_image(canvas, "LoadingText", _atlas(LoadingAtlas, Rect2(20, 2, 104, 26)), Rect2(292, 1044, 104, 26))
	_image(canvas, "Mascot", _atlas(LoadingAtlas, Rect2(126, 2, 64, 65)), Rect2(607, 1042, 70, 71))

func _label(text: String, rectangle: Rect2, font_size: int, color: Color) -> Label:
	var label := Label.new()
	label.text = text
	label.position = rectangle.position
	label.size = rectangle.size
	label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	label.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	label.add_theme_font_size_override("font_size", font_size)
	label.add_theme_color_override("font_color", color)
	label.add_theme_color_override("font_outline_color", Color(0.15, 0.08, 0.02))
	label.add_theme_constant_override("outline_size", 3)
	label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	return label

func _build_error_panel() -> void:
	error_panel = Control.new()
	error_panel.name = "CommunicationError"
	error_panel.size = FRAME_SIZE
	error_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	canvas.add_child(error_panel)
	var border := NinePatchRect.new()
	border.texture = _atlas(WindowAtlas, Rect2(2, 214, 120, 120))
	border.position = Vector2(0, 334)
	border.size = Vector2(720, 564)
	border.patch_margin_left = 40
	border.patch_margin_right = 40
	border.patch_margin_top = 40
	border.patch_margin_bottom = 40
	border.mouse_filter = Control.MOUSE_FILTER_IGNORE
	error_panel.add_child(border)
	var header := TextureRect.new()
	header.texture = _atlas(WindowAtlas, Rect2(2, 376, 482, 39))
	header.position = Vector2(22, 353)
	header.size = Vector2(676, 54)
	header.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	header.mouse_filter = Control.MOUSE_FILTER_IGNORE
	error_panel.add_child(header)
	error_panel.add_child(_label("通信エラー", Rect2(22, 346, 676, 66), 44, Color(1, 0.95, 0.45)))
	error_panel.add_child(_label(
		"ネットワークに\n接続できませんでした。\n電波の良いところで\n再度お試しください。",
		Rect2(48, 449, 624, 200), 32, Color.WHITE))
	exit_button = _error_button("終了する", Rect2(76, 764, 280, 96), _atlas(WindowAtlas, Rect2(2, 417, 248, 88)))
	retry_button = _error_button("リトライ", Rect2(368, 764, 280, 96), _atlas(WindowAtlas, Rect2(252, 417, 248, 88)))
	exit_button.pressed.connect(_return_to_catalog)
	retry_button.pressed.connect(_retry_preview)

func _error_button(text: String, rectangle: Rect2, texture: AtlasTexture) -> Button:
	var button := Button.new()
	button.text = text
	button.position = rectangle.position
	button.size = rectangle.size
	button.add_theme_font_size_override("font_size", 42)
	button.add_theme_constant_override("outline_size", 6)
	button.add_theme_color_override("font_outline_color", Color(0.2, 0.08, 0.02))
	var style := StyleBoxTexture.new()
	style.texture = texture
	style.texture_margin_left = 70
	style.texture_margin_right = 70
	style.content_margin_left = 8
	style.content_margin_right = 8
	style.content_margin_top = 0
	style.content_margin_bottom = 0
	for state: String in ["normal", "hover", "pressed"]:
		button.add_theme_stylebox_override(state, style)
	error_panel.add_child(button)
	return button

func _fit_reference() -> void:
	canvas.scale = Vector2.ONE * minf(frame.size.x / FRAME_SIZE.x, frame.size.y / FRAME_SIZE.y)

func _toggle_error() -> void:
	error_panel.visible = not error_panel.visible
	notice.text = "开发预览：仅切换可见层，不代表原版转场或连接结果。"

func _retry_preview() -> void:
	error_panel.hide()
	notice.text = "本地演示：已关闭错误弹窗；未连接服务，也未完成登录。"
	if category == Category.PRE_LOGIN:
		frame.grab_focus()
	else:
		toggle.grab_focus()

func _return_to_catalog() -> void:
	screen_navigation.screen_requested.emit(&"framework_index")
