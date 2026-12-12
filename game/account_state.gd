class_name AccountState
extends RefCounted

enum Status { UNCONFIRMED }

var status: Status = Status.UNCONFIRMED
var error_code: StringName = &""
