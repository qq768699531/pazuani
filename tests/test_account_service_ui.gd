extends SceneTree

var failures: int = 0

func _initialize() -> void:
	call_deferred("_run")

func _run() -> void:
	var screen: AccountDebug = load("res://content/screens/account_debug.tscn").instantiate()
	root.add_child(screen)
	await process_frame
	var account: String = "user%d" % Time.get_ticks_usec()
	screen.account_username.text = account
	screen.account_password.text = "test-password-123"
	screen.register_button.pressed.emit()
	var registration: Array = await screen.account_service.completed
	_check(registration == [&"register", &"ok"], "UI registration succeeds")
	_check(screen.account_password.text.is_empty(), "registration clears the password field")
	screen.account_password.text = "test-password-123"
	screen.login_button.pressed.emit()
	var login: Array = await screen.account_service.completed
	_check(login == [&"login", &"ok"], "UI login succeeds")
	_check(screen.account_service.username == account, "UI login keeps the returned account")
	_check(screen.account_password.text.is_empty(), "login clears the password field")
	screen.logout_button.pressed.emit()
	var logout_result: Array = await screen.account_service.completed
	_check(logout_result == [&"logout", &"ok"], "UI logout succeeds")
	_check(screen.account_service.session_token.is_empty(), "UI logout clears the session")
	print("account service UI checks: %d failures" % failures)
	quit(1 if failures else 0)

func _check(condition: bool, message: String) -> void:
	if not condition:
		failures += 1
		print("FAIL: " + message)
