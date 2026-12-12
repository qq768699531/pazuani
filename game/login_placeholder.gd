class_name LoginPlaceholder
extends Node

signal attempt_finished(error_code: StringName)

const PROVIDER_UNAVAILABLE: StringName = &"provider_unavailable"

var account_state: AccountState = AccountState.new()
var error_code: StringName = &""

# 外部 Mobage 授权缺少匹配版本的完整证据；此入口不发起请求或建立会话。
func begin_mobage_login() -> StringName:
	error_code = PROVIDER_UNAVAILABLE
	attempt_finished.emit(error_code)
	return error_code
