extends Node

signal completed(action: String, status: int, message: String)

const Address = preload("res://game/service_address.gd")

@onready var request: HTTPRequest = $Request
var token: String = ""
var username: String = ""
var account_id: int = 0
var action: String = ""
var web_pending: bool = false


func _ready() -> void:
	request.request_completed.connect(_on_request_completed)


func open_login() -> void:
	var base: String = Address.configured()
	if not _valid_base(base):
		push_error(error_string(ERR_INVALID_PARAMETER))
		completed.emit("login", 0, "Invalid service URL. Remote services require HTTPS.")
		return
	if not OS.has_feature("web"):
		push_error(error_string(ERR_UNAVAILABLE))
		completed.emit("login", 0, "Embedded login requires the Web build.")
		return
	var source: String = """
(() => {
  const url = $URL;
  const origin = new URL(url).origin;
  if (!window.isSecureContext || !window.crypto || !window.crypto.getRandomValues) {
    window.__pazuaniLoginResult = JSON.stringify({type:"pazuani-error"});
    return;
  }
  const nonce = Array.from(crypto.getRandomValues(new Uint8Array(16)), x => x.toString(16).padStart(2, "0")).join("");
  const overlay = document.createElement("div");
  const frame = document.createElement("iframe");
  overlay.style.cssText = "position:fixed;inset:0;background:#0009;z-index:2147483647;display:flex;align-items:center;justify-content:center";
  frame.style.cssText = "box-sizing:content-box;border:2px solid white;border-radius:4px;max-width:94vw;max-height:90vh;background:white";
  const resize = () => {
    const portrait = innerHeight > innerWidth;
    const tablet = innerWidth * .75 >= (portrait ? 560 : 880) && innerHeight * .75 >= (portrait ? 880 : 560);
    frame.style.width = (portrait ? (tablet ? 560 : 280) : (tablet ? 880 : 440)) + "px";
    frame.style.height = (portrait ? (tablet ? 880 : 440) : (tablet ? 560 : 280)) + "px";
  };
  resize();
  window.addEventListener("resize", resize);
  frame.title = "Account login";
  frame.src = url + "/login";
  overlay.appendChild(frame);
  document.body.appendChild(overlay);
  const timer = setTimeout(() => finish({type:"pazuani-error"}), 20000);
  function finish(data) {
    clearTimeout(timer);
    window.removeEventListener("message", listener);
    window.removeEventListener("resize", resize);
    overlay.remove();
    window.__pazuaniLoginResult = JSON.stringify(data);
  }
  const listener = event => {
    if (event.origin !== origin || event.source !== frame.contentWindow || !event.data) return;
    if (event.data.type === "pazuani-ready") {
      frame.contentWindow.postMessage({type:"pazuani-init", nonce}, origin);
      return;
    }
    if (event.data.type === "pazuani-ack" && event.data.nonce === nonce) {
      clearTimeout(timer);
      return;
    }
    if (event.data.nonce !== nonce || !["pazuani-login","pazuani-cancel"].includes(event.data.type)) return;
    finish(event.data);
  };
  window.addEventListener("message", listener);
})();
""".replace("$URL", JSON.stringify(base.trim_suffix("/")))
	JavaScriptBridge.eval(source)
	web_pending = true


func _process(_delta: float) -> void:
	if not web_pending:
		return
	var result: Variant = JavaScriptBridge.eval("(()=>{const r=window.__pazuaniLoginResult;delete window.__pazuaniLoginResult;return r||''})()")
	if not result is String or result.is_empty():
		return
	web_pending = false
	var data: Variant = JSON.parse_string(result)
	if data is Dictionary and data.get("type") == "pazuani-cancel":
		completed.emit("login", 0, "Login cancelled.")
		return
	if data is Dictionary and data.get("type") == "pazuani-error":
		push_error(error_string(ERR_CANT_CONNECT))
		completed.emit("login", 0, "Login page unavailable or insecure.")
		return
	if not data is Dictionary or data.get("type") != "pazuani-login" or not data.get("account") is Dictionary:
		push_error(error_string(ERR_INVALID_DATA))
		completed.emit("login", 0, "Invalid response from the login page.")
		return
	var account: Dictionary = data["account"]
	if not account.get("account_id") is float or not account.get("username") is String or not _valid_token(account.get("token")):
		push_error(error_string(ERR_INVALID_DATA))
		completed.emit("login", 0, "Invalid response from the login page.")
		return
	account_id = int(account["account_id"])
	username = account["username"]
	token = account["token"]
	completed.emit("login", 200, "Logged in: " + username)


func _valid_base(base: String) -> bool:
	var parsed: Dictionary = Address.parse(base)
	return not parsed.is_empty() and parsed["path"] in ["", "/"] and \
			(parsed["scheme"] == "https" or parsed["host"].to_lower() in ["localhost", "127.0.0.1", "::1"])


func send(next_action: String) -> void:
	var base: String = Address.configured()
	if not _valid_base(base):
		push_error(error_string(ERR_INVALID_PARAMETER))
		completed.emit(next_action, 0, "Invalid service URL. Remote services require HTTPS.")
		return
	var headers: PackedStringArray = ["Accept: application/json", "Authorization: Bearer " + token]
	var method: HTTPClient.Method = HTTPClient.METHOD_GET
	if next_action == "logout":
		method = HTTPClient.METHOD_DELETE
	action = next_action
	var error: Error = request.request(base.trim_suffix("/") + "/api/session", headers, method)
	if error != OK:
		push_error(error_string(error))
		completed.emit(action, 0, "Could not start the request.")


func _on_request_completed(result: int, status: int, _headers: PackedStringArray, body: PackedByteArray) -> void:
	if result != HTTPRequest.RESULT_SUCCESS:
		push_error(error_string(ERR_CONNECTION_ERROR))
		completed.emit(action, 0, "Connection failed. Check the service and network.")
		return
	if status == 401 and action in ["status", "logout"]:
		token = ""
		username = ""
		account_id = 0
		completed.emit(action, status, "Session expired. Please log in again.")
		return
	if status not in [200, 201, 204]:
		var message: String = "Service error (HTTP %d)." % status
		if status == 400:
			message = "Invalid account or password format."
		elif status == 401:
			message = "Incorrect account or password."
		elif status == 409:
			message = "Account already exists."
		completed.emit(action, status, message)
		return
	if action == "logout" and status == 204:
		token = ""
		username = ""
		account_id = 0
		completed.emit(action, status, "Logged out.")
		return
	var data: Variant = JSON.parse_string(body.get_string_from_utf8())
	if status != 200 or not data is Dictionary or \
			not data.get("account_id") is float or not data.get("username") is String or \
			int(data["account_id"]) != account_id:
		push_error(error_string(ERR_INVALID_DATA))
		completed.emit(action, 0, "Invalid response from the service.")
		return
	username = data["username"]
	completed.emit(action, status, "Logged in: " + username)


func _valid_token(value: Variant) -> bool:
	if not value is String:
		return false
	var pattern := RegEx.new()
	pattern.compile("^[A-Za-z0-9_-]{43}$")
	return pattern.search(value) != null
