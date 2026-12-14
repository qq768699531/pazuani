"""自建角色详情模拟；实例身份由调用方提供的当前用户库存确定。"""

import copy

import character_detail


_SKILL_KEYS = ("em_cnat", "em_cnat2", "em_cnat3", "em_cnat4")
_DETAIL_KEYS = ("em_spat", *_SKILL_KEYS, "has_description")


def _owned_parameter(payload, stock):
    if (not isinstance(payload, dict)
            or not character_detail._integer(payload.get("em_id"))
            or payload["em_id"] < 0):
        raise ValueError("invalid character identifier")
    if not isinstance(stock, dict) or not isinstance(stock.get("stock_array"), list):
        raise ValueError("invalid character inventory")
    matches = []
    for character in stock["stock_array"]:
        if not isinstance(character, dict) or not isinstance(character.get("param"), dict):
            raise ValueError("invalid character inventory")
        param = character["param"]
        if not character_detail._integer(param.get("em_id")) or param["em_id"] < 0:
            raise ValueError("invalid character inventory")
        if param["em_id"] == payload["em_id"]:
            matches.append(param)
    if not matches:
        raise LookupError("character detail unavailable")
    first = matches[0]
    if (not character_detail._integer(first.get("model_id")) or first["model_id"] < 0
            or not isinstance(first.get("em_name"), str) or not first["em_name"].strip()):
        raise ValueError("invalid character identity")
    identity_keys = ("model_id", "em_name", *_DETAIL_KEYS)
    if any(not character_detail._integer(other.get("model_id"))
           or any(other.get(key) != first.get(key) for key in identity_keys)
           for other in matches[1:]):
        raise ValueError("conflicting character details")
    return first


def _known(catalog, em_id, kind):
    if not isinstance(catalog, dict):
        raise ValueError("invalid character detail catalog")
    if em_id not in catalog:
        return False
    record = catalog[em_id]
    if not isinstance(record, dict):
        raise ValueError("invalid character detail")
    return kind in record


def status(payload, catalog, stock):
    """真实目录优先；缺项仅为库存中的同一 em_id 生成本地占位。"""
    param = _owned_parameter(payload, stock)
    em_id = payload["em_id"]
    if _known(catalog, em_id, "status"):
        return character_detail.status(payload, catalog)

    special = {key: 0 for key in character_detail.SPECIAL_INTS}
    special.update({
        "em_spatname": "不明（ローカル仮設定）",
        "em_spatinst": "必殺技の詳細は未確認です。",
    })
    skill = {key: 0 for key in character_detail.SKILL_INTS | character_detail.SKILL_NUMBERS}
    skill.update({
        "em_cnatname": "不明（ローカル仮設定）",
        "em_cnatinst": "技能の詳細は未確認です。",
    })
    result = {
        "em_spat": copy.deepcopy(param.get("em_spat") if param.get("em_spat") is not None
                                 else special),
        "has_description": param.get("has_description")
        if param.get("has_description") is not None else True,
    }
    for key in _SKILL_KEYS:
        result[key] = copy.deepcopy(param[key] if param.get(key) is not None else skill)
    return character_detail.status(payload, {em_id: {"status": result}})


def description(payload, catalog, stock):
    """本地文案明确标注为模拟，不把模型编号当作角色编号。"""
    param = _owned_parameter(payload, stock)
    em_id = payload["em_id"]
    if _known(catalog, em_id, "description"):
        return character_detail.description(payload, catalog)
    return character_detail.description(payload, {em_id: {"description": {
        "name": param["em_name"],
        "description": "ローカル仮設定：この武将の詳細は未確認です。",
    }}})
