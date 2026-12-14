"""角色详情读取；资料由集成方提供，不合成原版技能或描述。"""

import copy
import math


MIN_INT = -(2 ** 31)
MAX_INT = 2 ** 31 - 1
STATUS_FIELDS = frozenset(("em_spat", "em_cnat", "em_cnat2", "em_cnat3",
                           "em_cnat4", "has_description"))
SPECIAL_STRINGS = frozenset(("em_spatname", "em_spatinst"))
SPECIAL_INTS = frozenset(("em_geo", "em_spattribute", "em_spaticonid", "em_spateffectid"))
SKILL_STRINGS = frozenset(("em_cnatname", "em_cnatinst"))
SKILL_INTS = frozenset(("em_cnattypeid", "em_cnat_pink", "em_cnat_countup", "em_cnat_ci"))
SKILL_NUMBERS = frozenset((
    "em_cnat_red", "em_cnat_blue", "em_cnat_green", "em_cnat_yellow",
    "em_cnat_purple", "em_cnat_leaderat", "em_cnat_friendat", "em_cnat_leaderdf",
    "em_cnat_dropdaruma", "em_cnat_dropitem", "em_cnat_dropbox", "em_cnat_bossget",
    "em_cnat_cf",
))


def _integer(value):
    return type(value) is int and MIN_INT <= value <= MAX_INT


def _record(payload, catalog, kind):
    if not isinstance(payload, dict) or not _integer(payload.get("em_id")):
        raise ValueError("invalid character identifier")
    if not isinstance(catalog, dict):
        raise ValueError("invalid character detail catalog")
    record = catalog.get(payload["em_id"])
    if record is None:
        raise LookupError("character detail unavailable")
    if not isinstance(record, dict):
        raise ValueError("invalid character detail")
    value = record.get(kind)
    if value is None:
        raise LookupError("character detail unavailable")
    return value


def _parameters(value, strings, integers, numbers=()):
    if not isinstance(value, dict) or set(value) != strings | integers | set(numbers):
        raise ValueError("invalid character parameters")
    if any(not isinstance(value[key], str) for key in strings):
        raise ValueError("invalid character parameters")
    if any(not _integer(value[key]) for key in integers):
        raise ValueError("invalid character parameters")
    for key in numbers:
        number = value[key]
        if type(number) not in (int, float):
            raise ValueError("invalid character parameters")
        try:
            if not math.isfinite(number):
                raise ValueError("invalid character parameters")
        except OverflowError:
            raise ValueError("invalid character parameters") from None


def status(payload, catalog):
    """catalog 按 em_id 提供已核实的客户端响应字段。"""
    value = _record(payload, catalog, "status")
    if (not isinstance(value, dict) or set(value) != STATUS_FIELDS
            or type(value["has_description"]) is not bool):
        raise ValueError("invalid character status")
    _parameters(value["em_spat"], SPECIAL_STRINGS, SPECIAL_INTS)
    for key in ("em_cnat", "em_cnat2", "em_cnat3", "em_cnat4"):
        _parameters(value[key], SKILL_STRINGS, SKILL_INTS, SKILL_NUMBERS)
    if (not value["em_spat"]["em_spatname"].strip()
            or not value["em_spat"]["em_spatinst"].strip()
            or not value["em_cnat"]["em_cnatname"].strip()
            or not value["em_cnat"]["em_cnatinst"].strip()):
        raise ValueError("incomplete character status")
    return copy.deepcopy(value)


def description(payload, catalog):
    value = _record(payload, catalog, "description")
    if (not isinstance(value, dict) or set(value) != {"name", "description"}
            or any(not isinstance(value[key], str) or not value[key].strip()
                   for key in ("name", "description"))):
        raise ValueError("invalid character description")
    return copy.deepcopy(value)
