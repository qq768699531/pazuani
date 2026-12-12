class_name AccountDebug
extends Control

@onready var account_username: LineEdit = $Margin/Body/Username
@onready var account_password: LineEdit = $Margin/Body/Password
@onready var register_button: Button = $Margin/Body/Actions/Register
@onready var login_button: Button = $Margin/Body/Actions/Login
@onready var logout_button: Button = $Margin/Body/Actions/Logout
@onready var mobage_button: Button = $Margin/Body/Mobage
@onready var notice: Label = $Margin/Body/Notice
@onready var account_service: AccountService = $AccountService
@onready var login_placeholder: LoginPlaceholder = $LoginPlaceholder
@onready var screen_navigation: AppScreen = $AppScreen

func _ready() -> void:
	register_button.pressed.connect(_submit_account.bind(&"register"))
	login_button.pressed.connect(_submit_account.bind(&"login"))
	logout_button.pressed.connect(_logout_account)
	mobage_button.pressed.connect(_request_mobage)
	$Margin/Body/Back.pressed.connect(_return_to_catalog)
	account_service.completed.connect(_on_account_completed)
	login_placeholder.attempt_finished.connect(_on_mobage_finished)
	account_username.grab_focus()

func _submit_account(action: StringName) -> void:
	register_button.disabled = true
	login_button.disabled = true
	logout_button.disabled = true
	var password: String = account_password.text
	account_password.clear()
	account_service.submit(action, account_username.text, password)

func _logout_account() -> void:
	register_button.disabled = true
	login_button.disabled = true
	logout_button.disabled = true
	account_service.logout()

func _on_account_completed(action: StringName, result: StringName) -> void:
	register_button.disabled = false
	login_button.disabled = false
	logout_button.disabled = false
	if result == &"ok":
		match action:
			&"register":
				notice.text = "Account created. Please log in."
			&"login":
				notice.text = "Signed in to new service, not Mobage."
			&"logout":
				notice.text = "Signed out of the new service."
	elif result == &"service_not_configured":
		notice.text = "Service URL is not configured."
	elif result == &"secure_transport_required":
		notice.text = "Remote services require HTTPS."
	elif result == &"invalid_session":
		notice.text = "The service session is no longer valid."
	elif result == &"invalid_credentials_format":
		notice.text = "Account: 3-32 letters, digits or _. Password: 8-128 characters."
	elif result == &"invalid_credentials":
		notice.text = "Account or password is incorrect."
	elif result == &"account_exists":
		notice.text = "This account already exists."
	elif result == &"rate_limited":
		notice.text = "Too many requests. Try again later."
	elif result == &"transport_error":
		notice.text = "Could not connect to the account service."
	else:
		notice.text = "Account service request failed."

func _request_mobage() -> void:
	login_placeholder.begin_mobage_login()

func _on_mobage_finished(_result: StringName) -> void:
	notice.text = "Mobage is not implemented. Account state is unconfirmed."

func _return_to_catalog() -> void:
	screen_navigation.screen_requested.emit(&"framework_index")
