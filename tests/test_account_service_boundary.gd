extends SceneTree

const Service = preload("res://game/account_service.gd")
var failures: int = 0
var received: Array = []

func _initialize() -> void:
	var service := Service.new()
	root.add_child(service)
	service.completed.connect(func(action: StringName, result: StringName) -> void:
		received = [action, result]
	)
	var old_value: String = OS.get_environment("PAZUANI_SERVER_URL")
	var had_value: bool = OS.has_environment("PAZUANI_SERVER_URL")
	OS.set_environment("PAZUANI_SERVER_URL", "http://example.com:8080")
	service.submit(&"login", "user", "password")
	_check(received == [&"login", &"secure_transport_required"], "remote HTTP is rejected")
	_check(service.session_token.is_empty(), "rejected request cannot create a session")
	service.operation = &"login"
	service._on_request_completed(HTTPRequest.RESULT_SUCCESS, 200, PackedStringArray(), "{}".to_utf8_buffer())
	_check(received == [&"login", &"invalid_response"], "malformed success is rejected")
	_check(service.session_token.is_empty(), "malformed success cannot create a session")
	if had_value:
		OS.set_environment("PAZUANI_SERVER_URL", old_value)
	else:
		OS.unset_environment("PAZUANI_SERVER_URL")
	print("account service boundary checks: %d failures" % failures)
	quit(1 if failures else 0)

func _check(condition: bool, message: String) -> void:
	if not condition:
		failures += 1
		print("FAIL: " + message)
