extends SceneTree

const Address = preload("res://game/service_address.gd")
var checks: int = 0
var failures: int = 0

func _initialize() -> void:
	if _run() != true:
		failures += 1
		print("Service address test did not finish.")
	if "--verify-failure" in OS.get_cmdline_user_args():
		_check(false, "intentional runner failure")
	print("service address checks: %d checks, %d failures" % [checks, failures])
	quit(1 if failures else 0)

func _check(condition: bool, message: String) -> void:
	checks += 1
	if not condition:
		failures += 1
		print("FAIL: " + message)

func _run() -> bool:
	for address: String in ["", "http://localhost:8080", "http://127.0.0.1:8080",
			"https://game.example.com", "https://game.example.com:443/base/",
			"http://[::1]:8080"]:
		_check(Address.is_valid(address), "accepted: " + address)
	for address: String in ["ftp://example.com", "https://", "https://user@example.com",
			"https://example.com:0", "https://example.com:65536",
			"http://[:::1]:80", "https://example.com/?token=x", "https://example.com/a b"]:
		_check(not Address.is_valid(address), "rejected: " + address)
	var parsed: Dictionary = Address.parse("https://game.example.com:8443/base/")
	_check(parsed["host"] == "game.example.com" and parsed["port"] == 8443 \
		and parsed["scheme"] == "https" and parsed["path"] == "/base/", "extract URL components")
	var had_environment: bool = OS.has_environment(Address.ENVIRONMENT)
	var previous_environment: String = OS.get_environment(Address.ENVIRONMENT)
	var previous_setting: Variant = ProjectSettings.get_setting(Address.SETTING)
	ProjectSettings.set_setting(Address.SETTING, "http://127.0.0.1:8080")
	OS.unset_environment(Address.ENVIRONMENT)
	_check(Address.configured() == "http://127.0.0.1:8080", "project setting is used")
	OS.set_environment(Address.ENVIRONMENT, "https://game.example.com")
	_check(Address.configured() == "https://game.example.com", "environment takes precedence")
	OS.set_environment(Address.ENVIRONMENT, "")
	_check(Address.configured().is_empty(), "empty environment disables configured address")
	ProjectSettings.set_setting(Address.SETTING, previous_setting)
	if had_environment:
		OS.set_environment(Address.ENVIRONMENT, previous_environment)
	else:
		OS.unset_environment(Address.ENVIRONMENT)
	return true
