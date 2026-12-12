extends SceneTree

# 监听器只关闭连接；原版协议和 TLS 尚未实现。
const BattleCalculations = preload("res://server/battle_calculations.gd")
const Address = preload("res://game/service_address.gd")

var listener := TCPServer.new()

func _initialize() -> void:
	if not OS.has_environment("PAZUANI_LISTEN_URL"):
		push_error(error_string(ERR_INVALID_PARAMETER))
		quit(1)
		return
	var url: String = OS.get_environment("PAZUANI_LISTEN_URL")
	var parsed: Dictionary = Address.parse(url)
	if parsed.is_empty() or parsed["scheme"] != "http" or not String(parsed["host"]).is_valid_ip_address() \
			or parsed["port"] == 0 or parsed["path"] not in ["", "/"]:
		push_error(error_string(ERR_INVALID_PARAMETER))
		quit(1)
		return
	var address: String = parsed["host"]
	var port: int = parsed["port"]
	var error: Error = listener.listen(port, address)
	if error != OK:
		push_error(error_string(error))
		quit(1)
		return
	print("Server skeleton listening on %s:%d; game protocol and persistent state are not implemented." % [address, port])
	if "--check" in OS.get_cmdline_user_args():
		quit()

func _process(_delta: float) -> bool:
	while listener.is_connection_available():
		var connection: StreamPeerTCP = listener.take_connection()
		if connection != null:
			connection.disconnect_from_host()
	return false

func _finalize() -> void:
	listener.stop()
