extends SceneTree

const Service = preload("res://game/account_service.gd")

var failures: int = 0

func _initialize() -> void:
	call_deferred("_run")

func _run() -> void:
	var service := Service.new()
	root.add_child(service)
	var account: String = "user%d" % Time.get_ticks_usec()
	var password: String = "test-password-123"
	service.submit(&"register", account, password)
	var registration: Array = await service.completed
	_check(registration == [&"register", &"ok"], "registration succeeds")
	_check(service.session_token.is_empty(), "registration does not log in")
	service.submit(&"login", account, "wrong-password")
	var bad_login: Array = await service.completed
	_check(bad_login == [&"login", &"invalid_credentials"], "wrong password is rejected")
	_check(service.session_token.is_empty(), "wrong password does not create a session")
	service.submit(&"login", account, password)
	var login: Array = await service.completed
	_check(login == [&"login", &"ok"], "login succeeds")
	_check(service.account_id > 0 and service.username == account and not service.session_token.is_empty(),
		"login retains the authenticated account and session")
	service.logout()
	var logout_result: Array = await service.completed
	_check(logout_result == [&"logout", &"ok"], "logout succeeds")
	_check(service.account_id == 0 and service.username.is_empty() and service.session_token.is_empty(),
		"logout clears the authenticated state")
	print("account service checks: %d failures" % failures)
	quit(1 if failures else 0)

func _check(condition: bool, message: String) -> void:
	if not condition:
		failures += 1
		print("FAIL: " + message)
