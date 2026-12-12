class_name ServiceAddress
extends RefCounted

# 验证服务地址；认证由新服务客户端处理。
const SETTING: String = "network/service/base_url"
const ENVIRONMENT: String = "PAZUANI_SERVER_URL"

static func configured() -> String:
	var value: String = OS.get_environment(ENVIRONMENT) if OS.has_environment(ENVIRONMENT) else \
		str(ProjectSettings.get_setting(SETTING))
	if not is_valid(value):
		push_error(error_string(ERR_INVALID_PARAMETER))
		return ""
	return value

static func is_valid(value: String) -> bool:
	if value.is_empty():
		return true
	return not parse(value).is_empty()

static func parse(value: String) -> Dictionary:
	var pattern := RegEx.new()
	var error: Error = pattern.compile("^(https?)://(\\[[0-9A-Fa-f:.]+\\]|[A-Za-z0-9][A-Za-z0-9.-]*)(?::([0-9]{1,5}))?(/[^\\s?#]*)?$")
	if error != OK:
		push_error(error_string(error))
		return {}
	var result: RegExMatch = pattern.search(value)
	if result == null:
		return {}
	var host: String = result.get_string(2)
	if host.begins_with("["):
		host = host.substr(1, host.length() - 2)
		if not host.is_valid_ip_address():
			return {}
	var port: String = result.get_string(3)
	if not port.is_empty() and (port.to_int() < 1 or port.to_int() > 65535):
		return {}
	return {"scheme": result.get_string(1), "host": host, "port": port.to_int(), "path": result.get_string(4)}
