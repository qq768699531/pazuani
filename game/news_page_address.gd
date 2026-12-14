class_name NewsPageAddress
extends RefCounted

const PATH: String = "/news"

static func configured_url() -> String:
	return for_service(ServiceAddress.configured())

static func for_service(base_url: String) -> String:
	if base_url.is_empty() or not ServiceAddress.is_valid(base_url):
		push_error(error_string(ERR_INVALID_PARAMETER))
		return ""
	return base_url.trim_suffix("/") + PATH
