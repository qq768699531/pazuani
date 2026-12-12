class_name AccountService
extends Node

signal completed(operation: StringName, result: StringName)

const Address = preload("res://game/service_address.gd")

var account_id: int = 0
var username: String = ""
var session_token: String = ""
var request: HTTPRequest
var operation: StringName = &""
var request_base_url: String = ""
var authenticated_base_url: String = ""

func _ready() -> void:
	request = HTTPRequest.new()
	request.timeout = 10.0
	request.max_redirects = 0
	request.body_size_limit = 16384
	add_child(request)
	request.request_completed.connect(_on_request_completed)

# 新服务的账号契约不代表原版登录协议；凭据只允许发送到本机 HTTP 或 HTTPS。
func submit(action: StringName, account: String, password: String) -> void:
	if not operation.is_empty():
		completed.emit(action, &"busy")
		return
	var base_url: String = Address.configured()
	if base_url.is_empty():
		completed.emit(action, &"service_not_configured")
		return
	var parsed: Dictionary = Address.parse(base_url)
	var host: String = parsed["host"]
	if parsed["scheme"] != "https" and host != "localhost" and host != "::1" \
			and not (host.is_valid_ip_address() and host.begins_with("127.")):
		completed.emit(action, &"secure_transport_required")
		return
	if action not in [&"register", &"login"]:
		push_error(error_string(ERR_INVALID_PARAMETER))
		completed.emit(action, &"invalid_request")
		return
	var path: String = "/api/accounts" if action == &"register" else "/api/sessions"
	var headers := PackedStringArray(["Content-Type: application/json", "Accept: application/json"])
	var body: String = JSON.stringify({"username": account, "password": password})
	operation = action
	request_base_url = base_url.trim_suffix("/")
	var error: Error = request.request(request_base_url + path, headers, HTTPClient.METHOD_POST, body)
	if error != OK:
		push_error(error_string(error))
		operation = &""
		completed.emit(action, &"request_error")

func logout() -> void:
	if not operation.is_empty():
		completed.emit(&"logout", &"busy")
		return
	if session_token.is_empty():
		completed.emit(&"logout", &"not_signed_in")
		return
	operation = &"logout"
	var headers := PackedStringArray(["Authorization: Bearer " + session_token])
	var error: Error = request.request(authenticated_base_url + "/api/session", headers, HTTPClient.METHOD_DELETE)
	if error != OK:
		push_error(error_string(error))
		operation = &""
		completed.emit(&"logout", &"request_error")

func _on_request_completed(
	result: int,
	response_code: int,
	_headers: PackedStringArray,
	body: PackedByteArray
) -> void:
	var action: StringName = operation
	operation = &""
	if result != HTTPRequest.RESULT_SUCCESS:
		completed.emit(action, &"transport_error")
		return
	if action == &"logout":
		if response_code == 204 or response_code == 401:
			account_id = 0
			username = ""
			session_token = ""
			authenticated_base_url = ""
			completed.emit(action, &"ok" if response_code == 204 else &"invalid_session")
		else:
			completed.emit(action, &"rejected")
		return
	if response_code != (201 if action == &"register" else 200):
		match response_code:
			400:
				completed.emit(action, &"invalid_credentials_format")
			401:
				completed.emit(action, &"invalid_credentials")
			409:
				completed.emit(action, &"account_exists")
			429:
				completed.emit(action, &"rate_limited")
			_:
				completed.emit(action, &"unexpected_response")
		return
	var payload: Variant = JSON.parse_string(body.get_string_from_utf8())
	if not payload is Dictionary or not payload.has("account_id") or not payload.has("username") \
			or not payload["account_id"] is float or payload["account_id"] < 1 \
			or payload["account_id"] != floor(payload["account_id"]) or not payload["username"] is String:
		completed.emit(action, &"invalid_response")
		return
	if action == &"login":
		if not payload.has("token") or not payload["token"] is String or payload["token"].is_empty():
			completed.emit(action, &"invalid_response")
			return
		account_id = int(payload["account_id"])
		username = payload["username"]
		session_token = payload["token"]
		authenticated_base_url = request_base_url
	completed.emit(action, &"ok")
