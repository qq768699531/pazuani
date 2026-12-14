"""v63000 客户端 request_equip 参数解码；状态与限制由本地服务决定。"""

import re


MAX_INT = 2 ** 31 - 1
IDENTITY_FIELDS = frozenset(("user_id", "session_id", "device_id"))
SLOT_FIELD = re.compile(r"tbl_id(0|[1-9][0-9]*)_(id|sn)(0|[1-9][0-9]*)\Z", re.ASCII)


def decode(payload):
    """返回可交给 save_formation 的选中表和变更表；None 表示不修改选中表。"""
    if not isinstance(payload, dict):
        raise ValueError("invalid formation request")
    selected = None
    fields = {}
    for key, value in payload.items():
        if key in IDENTITY_FIELDS:
            continue
        if key == "equip_tbl_id":
            if type(value) is not int or not 0 <= value <= MAX_INT:
                raise ValueError("invalid selected formation")
            selected = value
            continue
        if not isinstance(key, str):
            raise ValueError("invalid formation field")
        match = SLOT_FIELD.fullmatch(key)
        if match is None:
            raise ValueError("invalid formation field")
        table_text, part, slot_text = match.groups()
        if len(table_text) > 10 or len(slot_text) > 10:
            raise ValueError("invalid formation index")
        table, slot = int(table_text), int(slot_text)
        if (table > MAX_INT or slot > MAX_INT or type(value) is not int
                or not -2 ** 31 <= value <= MAX_INT):
            raise ValueError("invalid formation value")
        fields.setdefault(table, {}).setdefault(slot, {})[part] = value
    tables = []
    for table_id, slots in sorted(fields.items()):
        if sorted(slots) != list(range(len(slots))):
            raise ValueError("missing formation slot")
        entries = []
        for index in range(len(slots)):
            pair = slots[index]
            if set(pair) != {"id", "sn"}:
                raise ValueError("incomplete formation slot")
            if pair["id"] == -1 and pair["sn"] == 0:
                entries.append(None)
            elif pair["id"] >= 0 and pair["sn"] >= 0:
                entries.append(pair)
            else:
                raise ValueError("invalid formation slot")
        tables.append({"tblId": table_id, "slotList": entries})
    return selected, tables
