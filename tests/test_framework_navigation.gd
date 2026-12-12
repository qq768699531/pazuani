extends SceneTree

var failures: int = 0

func _initialize() -> void:
	call_deferred("_run")

func _run() -> void:
	var bootstrap_scene: PackedScene = load("res://engine/bootstrap.tscn")
	var app: AppBootstrap = bootstrap_scene.instantiate() as AppBootstrap
	root.add_child(app)
	await process_frame
	await process_frame
	var screen: FrameworkPreviewScreen = app.current_screen as FrameworkPreviewScreen
	_check(screen != null, "startup shows the developer directory")
	_check(screen.screen_title == "界面框架目录", "the directory is the initial preview")
	_check(screen.game_icon_center.visible, "the application icon is shown only in the directory")
	_check(root.gui_get_focus_owner() != null, "the directory supports keyboard focus")
	await _capture("directory")
	var page_routes: Array[Dictionary] = [
		{"button": "PreviewTitleButton", "category": ReferenceInterface.Category.PRE_LOGIN, "name": "pre-login"},
		{"button": "PreviewHomeButton", "category": ReferenceInterface.Category.HOME, "name": "home"},
		{"button": "PreviewGameButton", "category": ReferenceInterface.Category.SECONDARY, "name": "secondary"},
	]
	for route: Dictionary in page_routes:
		screen = app.current_screen as FrameworkPreviewScreen
		var button: Button = screen.get_node(
			"MarginContainer/CenterContainer/Body/" + String(route["button"])
		) as Button
		button.pressed.emit()
		await process_frame
		await process_frame
		var reference: ReferenceInterface = app.current_screen as ReferenceInterface
		_check(reference != null and reference.category == route["category"], "category opens its separate scene")
		_check(reference.canvas.scale.x > 0.0, "the reference is not collapsed")
		_check(reference.find_child("AccountService", true, false) == null
			and reference.find_child("Username", true, false) == null
			and reference.find_child("MobageLogin", true, false) == null,
			"unobserved account controls are absent from game previews")
		_check(reference.boundary.text.contains("未") or reference.boundary.text.contains("不能"), "unknown original behavior stays labelled")
		_check(reference.canvas.get_node("LoadingText") is TextureRect, "original loading art is integrated")
		_check(reference.canvas.get_node("Mascot") is TextureRect, "original loading mascot is integrated")
		var loading: TextureRect = reference.canvas.get_node("LoadingText") as TextureRect
		var loading_atlas: AtlasTexture = loading.texture as AtlasTexture
		_check(loading_atlas != null and loading_atlas.atlas == ReferenceInterface.LoadingAtlas \
			and loading_atlas.region == Rect2(20, 2, 104, 26), "loading atlas region is preserved")
		var button_style: StyleBoxTexture = reference.retry_button.get_theme_stylebox("normal") as StyleBoxTexture
		_check(button_style != null, "retry button has a texture style")
		if button_style != null:
			var button_atlas: AtlasTexture = button_style.texture as AtlasTexture
			_check(button_atlas != null and button_atlas.atlas == ReferenceInterface.WindowAtlas \
				and button_atlas.region == Rect2(252, 417, 248, 88), "retry button atlas region is preserved")
		_check(reference.error_panel.visible == (reference.category != ReferenceInterface.Category.HOME), "home does not invent a successful initialization")
		if reference.category == ReferenceInterface.Category.PRE_LOGIN:
			_check(not reference.heading.visible and not reference.boundary.visible \
				and not reference.notice.visible and not reference.catalog.is_visible_in_tree() \
				and not reference.toggle.is_visible_in_tree(), "pre-login hides developer chrome")
			_check(root.gui_get_focus_owner() == reference.frame, "pre-login keeps keyboard navigation available")
		else:
			_check(root.gui_get_focus_owner() == reference.catalog, "a newly opened category restores developer navigation focus")
		var font: Font = reference.get_theme_default_font()
		for character: String in ["通", "エ", "ネ", "接", "続", "電", "再", "試", "終", "リ"]:
			_check(font.has_char(character.unicode_at(0)), "reference text has a packaged glyph")
		await _capture(String(route["name"]))
		if not reference.error_panel.visible:
			reference.toggle.pressed.emit()
		reference.retry_button.grab_focus()
		reference.retry_button.pressed.emit()
		await process_frame
		_check(not reference.error_panel.visible, "local retry changes only the visible preview")
		_check(not reference.exit_button.get_global_rect().intersects(reference.retry_button.get_global_rect()), "reference buttons do not overlap")
		_check(reference.notice.text.contains("未完成登录"), "retry never claims account authentication")
		var expected_focus: Control = reference.frame if reference.category == ReferenceInterface.Category.PRE_LOGIN else reference.toggle
		_check(root.gui_get_focus_owner() == expected_focus, "hiding the error panel preserves keyboard navigation")
		reference.toggle.pressed.emit()
		_check(reference.error_panel.visible, "the observed error layer can be inspected again")
		reference.exit_button.pressed.emit()
		await process_frame
		_check(app.current_screen is FrameworkPreviewScreen, "local exit returns to the directory")
	screen = app.current_screen as FrameworkPreviewScreen
	screen.preview_title_button.pressed.emit()
	await process_frame
	var pre_login: ReferenceInterface = app.current_screen as ReferenceInterface
	var cancel := InputEventAction.new()
	cancel.action = &"ui_cancel"
	cancel.pressed = true
	pre_login._unhandled_input(cancel)
	await process_frame
	_check(app.current_screen is FrameworkPreviewScreen, "back returns from the pre-login preview")
	screen = app.current_screen as FrameworkPreviewScreen
	screen.account_debug_button.pressed.emit()
	await process_frame
	var account_screen: AccountDebug = app.current_screen as AccountDebug
	_check(account_screen != null, "account controls open on a separate developer page")
	_check(account_screen.login_placeholder.account_state.status == AccountState.Status.UNCONFIRMED,
		"Mobage state stays unconfirmed")
	account_screen.mobage_button.pressed.emit()
	_check(account_screen.login_placeholder.error_code == LoginPlaceholder.PROVIDER_UNAVAILABLE,
		"Mobage remains unavailable")
	account_screen.get_node("Margin/Body/Back").pressed.emit()
	await process_frame
	_check(app.current_screen is FrameworkPreviewScreen, "developer account page returns to directory")
	for id: StringName in AppBootstrap.CONTENT_SCENES:
		var scene: Node = AppBootstrap.CONTENT_SCENES[id].instantiate()
		_check(scene is Control and scene.get_node_or_null("AppScreen") is AppScreen,
			"%s has a navigation component" % id)
		scene.free()
	await _check_layouts()
	_finish()

func _check_layouts() -> void:
	var sizes: Array[Vector2i] = [
		Vector2i(720, 1280), Vector2i(720, 960), Vector2i(1280, 720),
		Vector2i(2560, 1080), Vector2i(1080, 2340),
	]
	for size: Vector2i in sizes:
		for id: StringName in [&"framework_index", &"pre_login", &"home", &"secondary_interface", &"account_debug"]:
			var viewport := SubViewport.new()
			viewport.size = size
			root.add_child(viewport)
			var ui: Control = AppBootstrap.CONTENT_SCENES[id].instantiate() as Control
			viewport.add_child(ui)
			await process_frame
			await process_frame
			var bounds := Rect2(Vector2(-1, -1), Vector2(size) + Vector2(2, 2))
			for child: Node in ui.find_children("*", "Control", true, false):
				var control := child as Control
				if control.is_visible_in_tree():
					_check(bounds.encloses(control.get_global_rect()),
						"%s remains inside %s: %s" % [id, size, ui.get_path_to(control)])
			if ui is ReferenceInterface:
				_check((ui as ReferenceInterface).canvas.scale.x > 0.0, "the reference remains visible at %s" % size)
			_check(viewport.gui_get_focus_owner() != null, "%s has keyboard focus at %s" % [id, size])
			viewport.free()

func _capture(image_name: String) -> void:
	var args: PackedStringArray = OS.get_cmdline_user_args()
	if args.is_empty():
		return
	_check(DisplayServer.get_name() != "headless", "screenshots require a real renderer")
	if DisplayServer.get_name() == "headless":
		return
	var directory: String = args[0]
	_check(DirAccess.make_dir_recursive_absolute(directory) == OK, "screenshot output exists")
	await process_frame
	await process_frame
	await RenderingServer.frame_post_draw
	await RenderingServer.frame_post_draw
	var image: Image = root.get_texture().get_image()
	_check(image.save_png(directory.path_join(image_name + ".png")) == OK, "rendered screenshot is saved")
	var app := root.get_child(0) as AppBootstrap
	if app.current_screen is ReferenceInterface:
		var reference := app.current_screen as ReferenceInterface
		var render_scale: Vector2 = Vector2(image.get_size()) / root.get_visible_rect().size
		for node_name: String in ["Wave0_0", "LoadingText"]:
			var texture_rect := reference.canvas.get_node(node_name) as TextureRect
			var rectangle: Rect2 = texture_rect.get_global_rect()
			var pixels := Rect2i(Rect2(rectangle.position * render_scale, rectangle.size * render_scale))
			pixels = pixels.intersection(Rect2i(Vector2i.ZERO, image.get_size()))
			var visible_pixels: int = 0
			for y: int in range(pixels.position.y, pixels.end.y, 2):
				for x: int in range(pixels.position.x, pixels.end.x, 2):
					if image.get_pixel(x, y).get_luminance() > 0.03:
						visible_pixels += 1
			_check(visible_pixels > 5, "original %s has rendered pixels in %s" % [node_name, image_name])

func _check(condition: bool, message: String) -> void:
	if condition:
		return
	failures += 1
	push_error("FAIL: " + message)

func _finish() -> void:
	print("framework navigation checks: %d failures" % failures)
	quit(1 if failures > 0 else 0)
