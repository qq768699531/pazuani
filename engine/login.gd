extends ColorRect

# 自建账号界面；登录成功后暂不推定游戏转场。
@onready var client: Node = $AccountClient
@onready var panel: VBoxContainer = $Aspect/ViewportContainer/Viewport/Frame/LoginPanel
@onready var actions: HBoxContainer = $Aspect/ViewportContainer/Viewport/Frame/LoginPanel/Actions
@onready var session_actions: HBoxContainer = $Aspect/ViewportContainer/Viewport/Frame/LoginPanel/SessionActions
@onready var feedback: Label = $Aspect/ViewportContainer/Viewport/Frame/LoginPanel/Feedback


func _ready() -> void:
	client.completed.connect(_on_completed)
	actions.get_node("Login").pressed.connect(_on_login)
	session_actions.get_node("Status").pressed.connect(_on_session.bind("status"))
	session_actions.get_node("Logout").pressed.connect(_on_session.bind("logout"))
	actions.get_node("Login").grab_focus()


func _on_login() -> void:
	_set_busy(true)
	client.open_login()


func _on_session(action: String) -> void:
	_set_busy(true)
	client.send(action)


func _set_busy(busy: bool) -> void:
	for group: HBoxContainer in [actions, session_actions]:
		for button: Button in group.get_children():
			button.disabled = busy
	if busy:
		feedback.text = "Connecting..."


func _on_completed(_action: String, _status: int, message: String) -> void:
	_set_busy(false)
	var logged_in: bool = not client.token.is_empty()
	actions.visible = not logged_in
	session_actions.visible = logged_in
	feedback.text = message
	if logged_in:
		session_actions.get_node("Status").grab_focus()
	else:
		actions.get_node("Login").grab_focus()
