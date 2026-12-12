extends Node

signal completed(action: String, status: int, message: String)

const Address = preload("res://game/service_address.gd")

@onready var request: HTTPRequest = $Request
var token: String = ""
var username: String = ""
var account_id: int = 0
var action: String = ""
var requested_username: String = ""
var pending: bool = false


func _ready() -> void:
	request.request_completed.connect(_on_request_completed)


func _valid_base(base: String) -> bool:
	var parsed: Dictionary = Address.parse(base)
	return not parsed.is_empty() and parsed["path"] in ["", "/"] and \
			(parsed["scheme"] == "https" or parsed["host"].to_lower() in ["localhost", "127.0.0.1", "::1"])


func send(next_action: String, account: String = "", password: String = "") -> void:
	if pending:
		push_error(error_string(ERR_BUSY))
		completed.emit(next_action, 0, "ACCOUNT_BUSY")
		return
	if next_action not in ["register", "login", "status", "logout"]:
		push_error(error_string(ERR_INVALID_PARAMETER))
		completed.emit(next_action, 0, "ACCOUNT_INVALID_ACTION")
		return
	var base: String = Address.configured()
	if not _valid_base(base):
		push_error(error_string(ERR_INVALID_PARAMETER))
		completed.emit(next_action, 0, "ACCOUNT_INVALID_URL")
		return
	var headers: PackedStringArray = ["Accept: application/json"]
	var method: HTTPClient.Method = HTTPClient.METHOD_GET
	var path: String = "/api/session"
	var body: String = ""
	if next_action in ["register", "login"]:
		var pattern := RegEx.new()
		pattern.compile("^[A-Za-z0-9_]{3,32}$")
		if pattern.search(account) == null or password.length() < 8 or password.length() > 128:
			completed.emit(next_action, 0, "ACCOUNT_INVALID_FORMAT")
			return
		path = "/api/accounts" if next_action == "register" else "/api/sessions"
		method = HTTPClient.METHOD_POST
		headers.append("Content-Type: application/json")
		body = JSON.stringify({"username": account, "password": password})
	else:
		headers.append("Authorization: Bearer " + token)
		if next_action == "logout":
			method = HTTPClient.METHOD_DELETE
	action = next_action
	requested_username = account
	pending = true
	var error: Error = request.request(base.trim_suffix("/") + path, headers, method, body)
	if error != OK:
		pending = false
		push_error(error_string(error))
		completed.emit(action, 0, "ACCOUNT_REQUEST_ERROR")


func _on_request_completed(result: int, status: int, _headers: PackedStringArray, body: PackedByteArray) -> void:
	pending = false
	if result != HTTPRequest.RESULT_SUCCESS:
		push_error(error_string(ERR_CONNECTION_ERROR))
		completed.emit(action, 0, "ACCOUNT_CONNECTION_ERROR")
		return
	if status == 401 and action in ["status", "logout"]:
		token = ""
		username = ""
		account_id = 0
		completed.emit(action, status, "ACCOUNT_SESSION_EXPIRED")
		return
	if status not in [200, 201, 204]:
		var message: String = "ACCOUNT_SERVICE_ERROR"
		if status == 400:
			message = "ACCOUNT_INVALID_FORMAT"
		elif status == 401:
			message = "ACCOUNT_INCORRECT_PASSWORD"
		elif status == 409:
			message = "ACCOUNT_EXISTS"
		completed.emit(action, status, message)
		return
	if action == "logout" and status == 204:
		token = ""
		username = ""
		account_id = 0
		completed.emit(action, status, "ACCOUNT_LOGGED_OUT")
		return
	var data: Variant = JSON.parse_string(body.get_string_from_utf8())
	if not data is Dictionary or not data.get("account_id") is float or \
			not is_finite(data["account_id"]) or data["account_id"] < 1 or \
			data["account_id"] > 9007199254740991.0 or data["account_id"] != floor(data["account_id"]) or \
			not data.get("username") is String or \
			(action == "register" and (status != 201 or data["username"] != requested_username)) or \
			(action == "login" and (status != 200 or data["username"] != requested_username or not _valid_token(data.get("token")))) or \
			(action == "status" and (status != 200 or int(data["account_id"]) != account_id or data["username"] != username)) or \
			action == "logout":
		push_error(error_string(ERR_INVALID_DATA))
		completed.emit(action, 0, "ACCOUNT_INVALID_RESPONSE")
		return
	if action == "register":
		completed.emit(action, status, "ACCOUNT_REGISTERED")
		return
	if action == "login":
		account_id = int(data["account_id"])
		username = data["username"]
		token = data["token"]
	completed.emit(action, status, "ACCOUNT_LOGGED_IN")


func _valid_token(value: Variant) -> bool:
	if not value is String:
		return false
	var pattern := RegEx.new()
	pattern.compile("^[A-Za-z0-9_-]{43}$")
	return pattern.search(value) != null
