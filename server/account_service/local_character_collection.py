"""本地图鉴模拟；仅列出现有库存中持有的角色。"""


def from_stock(stock):
    seen = set()
    entries = []
    for character in stock["stock_array"]:
        character_id = character["char_id"]
        if character_id in seen:
            continue
        seen.add(character_id)
        entries.append({
            "param": character["param"],
            "collection_no": character_id,
            "got_flag": True,
            "find_flag": True,
        })
    return {"chara_array": entries}
