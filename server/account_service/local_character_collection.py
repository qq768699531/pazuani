"""本地图鉴模拟；资源模型与角色身份的映射尚未确认。"""

import re


import tutorial_fixture


_RESOURCE = re.compile(
    r"^/~app03/AssetBundles/v63000/Android/UI/"
    r"(img_character/texture_char/No_|img_character_s/texture_char_s/S_No_)"
    r"([1-9][0-9]*)\.assetbundle$"
)
_SYNTHETIC_ID_BASE = 1_000_000_000


def resource_models(paths):
    full, small = set(), set()
    for path in paths:
        match = _RESOURCE.fullmatch(path)
        if match:
            target = small if match.group(1).startswith("img_character_s") else full
            target.add(int(match.group(2)))
    return full & small


def from_stock(stock, catalog=None, resource_paths=(), *, show_all=False):
    owned = {}
    for character in stock["stock_array"]:
        character_id = character["char_id"]
        owned.setdefault(character_id, character["param"])

    template = tutorial_fixture.build_tutorial_battle(0)["friendChara"]["param"]
    parameters = {}
    synthetic = set()
    for character_id, row in (catalog or {}).items():
        if character_id < 0:
            raise ValueError("invalid collection character identifier")
        parameters[character_id] = {
            **template, "em_id": character_id, "model_id": row["model_id"],
            "em_name": row["name"], "rarity_id": row["rarity"],
        }
    parameters.update(owned)
    known_models = {param.get("model_id") for param in parameters.values()}
    for model_id in sorted(resource_models(resource_paths) - known_models):
        character_id = _SYNTHETIC_ID_BASE + model_id
        if character_id > 2 ** 31 - 1 or character_id in parameters:
            raise ValueError("synthetic collection identifier conflicts")
        parameters[character_id] = {
            **template, "em_id": character_id, "model_id": model_id,
            "em_name": f"Local model {model_id}", "rarity_id": 0,
        }
        synthetic.add(character_id)

    entries = []
    for character_id, param in sorted(parameters.items()):
        is_owned = show_all or character_id in owned
        entries.append({
            "param": param,
            "collection_no": param["model_id"] if character_id in synthetic else character_id,
            "got_flag": is_owned,
            "find_flag": is_owned,
        })
    return {"chara_array": entries}


def detail_stock(stock, catalog, resource_paths, character_id):
    if any(item["param"].get("em_id") == character_id for item in stock["stock_array"]):
        return stock
    collection = from_stock(stock, catalog, resource_paths)
    for entry in collection["chara_array"]:
        if entry["param"]["em_id"] == character_id:
            return {"stock_array": [*stock["stock_array"], {"param": entry["param"]}]}
    return stock
