extends ColorRect

# 自建账号界面；登录成功后暂不推定游戏转场。
@onready var client: Node = $AccountClient
@onready var account_input: LineEdit = $Aspect/ViewportContainer/Viewport/Frame/LoginPanel/Username
@onready var password_input: LineEdit = $Aspect/ViewportContainer/Viewport/Frame/LoginPanel/Password
@onready var actions: HBoxContainer = $Aspect/ViewportContainer/Viewport/Frame/LoginPanel/Actions
@onready var session_actions: HBoxContainer = $Aspect/ViewportContainer/Viewport/Frame/LoginPanel/SessionActions
@onready var feedback: Label = $Aspect/ViewportContainer/Viewport/Frame/LoginPanel/Feedback


func _ready() -> void:
	TranslationServer.set_locale("ja")
	$Aspect/ViewportContainer/Viewport/Frame/Title.text = tr("ACCOUNT_TITLE")
	account_input.placeholder_text = tr("ACCOUNT_USERNAME")
	password_input.placeholder_text = tr("ACCOUNT_PASSWORD")
	actions.get_node("Login").text = tr("ACCOUNT_LOGIN")
	actions.get_node("Register").text = tr("ACCOUNT_REGISTER")
	session_actions.get_node("Status").text = tr("ACCOUNT_STATUS")
	session_actions.get_node("Logout").text = tr("ACCOUNT_LOGOUT")
	feedback.text = tr("ACCOUNT_PROMPT")
	client.completed.connect(_on_completed)
	actions.get_node("Login").pressed.connect(_on_credentials.bind("login"))
	actions.get_node("Register").pressed.connect(_on_credentials.bind("register"))
	account_input.text_submitted.connect(_on_account_submitted)
	password_input.text_submitted.connect(_on_password_submitted)
	session_actions.get_node("Status").pressed.connect(_on_session.bind("status"))
	session_actions.get_node("Logout").pressed.connect(_on_session.bind("logout"))
	account_input.grab_focus()


func _on_credentials(action: String) -> void:
	var password: String = password_input.text
	password_input.clear()
	_set_busy(true)
	client.send(action, account_input.text, password)


func _on_account_submitted(_text: String) -> void:
	password_input.grab_focus()


func _on_password_submitted(_text: String) -> void:
	_on_credentials("login")


func _on_session(action: String) -> void:
	_set_busy(true)
	client.send(action)


func _set_busy(busy: bool) -> void:
	account_input.editable = not busy
	password_input.editable = not busy
	for group: HBoxContainer in [actions, session_actions]:
		for button: Button in group.get_children():
			button.disabled = busy
	if busy:
		feedback.text = tr("ACCOUNT_CONNECTING")


func _on_completed(_action: String, _status: int, message: String) -> void:
	_set_busy(false)
	var logged_in: bool = not client.token.is_empty()
	account_input.visible = not logged_in
	password_input.visible = not logged_in
	actions.visible = not logged_in
	session_actions.visible = logged_in
	feedback.text = tr(message).format({"username": client.username, "status": _status})
	if logged_in:
		session_actions.get_node("Status").grab_focus()
	elif not account_input.text.is_empty():
		password_input.grab_focus()
	else:
		account_input.grab_focus()
