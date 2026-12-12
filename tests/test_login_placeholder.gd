extends SceneTree

const Placeholder = preload("res://game/login_placeholder.gd")

var failures: int = 0
var checks: int = 0

func _initialize() -> void:
	var placeholder := Placeholder.new()
	root.add_child(placeholder)
	_check(placeholder.account_state.status == AccountState.Status.UNCONFIRMED,
		"account starts unconfirmed")
	_check(placeholder.error_code.is_empty(), "opening the placeholder does not attempt login")
	var result: StringName = placeholder.begin_mobage_login()
	_check(result == Placeholder.PROVIDER_UNAVAILABLE, "Mobage entry reports its unsupported boundary")
	_check(placeholder.account_state.status == AccountState.Status.UNCONFIRMED,
		"placeholder does not create an authenticated account")
	_check(placeholder.error_code == Placeholder.PROVIDER_UNAVAILABLE,
		"placeholder records its bounded result")
	print("login placeholder checks: %d checks, %d failures" % [checks, failures])
	quit(1 if failures else 0)

func _check(condition: bool, message: String) -> void:
	checks += 1
	if not condition:
		failures += 1
		print("FAIL: " + message)
