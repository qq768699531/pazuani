"""仅供客户端回环测试的虚构教程战斗数据。"""

# 教程查询物品 22；图集存在 item_22，原版参数与对应关系尚未确认。
TUTORIAL_ITEM_ID = 22
TUTORIAL_ITEM_PARAMETERS = {
    "use_item_id": 22, "name": "Local test", "txt": "", "ctgry_id": 0, "icon_id": 22,
}


def build_home_menu(party, gauge_limits):
    # 主页背景、阈值及属性为本地测试设计，不代表原版配置。
    return {
        "name": "Local test",
        "msn": 0,
        "neko": 0,
        "bgno": 0,
        "fpno": 0,
        "reduced_flag": 0,
        **gauge_limits,
        "dscr": [],
        "btn": [],
        "pp": party,
    }


def build_tutorial_home(character_id, bp, mail_count, tutorial_step, new_tutorial, topics):
    return {
        "user_status": {
            "lv": 1,
            "tutorial_step": tutorial_step,
            "new_tutorial": new_tutorial,
            "chara_id": character_id,
            "bp": bp,
            "bp_max": 1,
        },
        "lv_status": {},
        "campaign": {},
        "new_mail_num": mail_count,
        "saw_tutorial_topics": topics,
        "shop_items": [],
        "medal_boost_text": "",
    }


def build_tutorial_equip(character_id):
    character = build_tutorial_battle(character_id)["friendChara"]
    return {"equipData": {"equip_tbl_id": 0, "tbl_list": [
        {"tbl_id": 0, "charaList": [character]}
    ]}}


def build_tutorial_composition(character_id):
    character = build_tutorial_battle(character_id)["friendChara"]
    return {
        "equip_array": [character] + [{"char_id": -1} for _ in range(4)],
        "user_level": 1,
        "help_user_level": 1,
    }


def build_tutorial_level_data():
    return {
        "rarity": [{
            "rarity_id": 0,
            "em_uptableid": 0,
            "em_getexprate": 1.0,
            "rarity_name": "Local test",
        }],
        "lvupNew": [{"em_uptableid": 0, "exp_array": [0, 100]}],
    }


def build_tutorial_story():
    return {
        "top_event_id": 1,
        "start_event_id": 1,
        "end_event_id": 2,
        "home_event_id": 1,
        "area_id": -1,
        "advPartId": 1,
    }


def build_tutorial_boss_result(damage, bp, character_id):
    hp = max(0, 100 - damage)
    return {
        "resultType": 1 if hp == 0 else 2,
        "ryo": 0,
        "exp": 0,
        "lv_param": [{
            "pl_lv": 1, "pl_nextexp": 100, "pl_maxconsumption": 0,
            "pl_maxcost": 0, "pl_maxfriend": 0,
        }],
        "findPoint": 0,
        "damagePoint": 0,
        "beforeTotalPoint": 0,
        "bossParam": {
            "name": "Local test", "lv": 1, "modelID": character_id, "attributeID": 0,
            "raceName": "", "hp": hp, "hpMax": 100, "currentTime": 0,
            "escapeTime": 0, "escaped": False, "finderID": 0,
            "finderName": "Local test", "helpUsable": False, "uniqueID": "local-tutorial",
        },
        "activeBoss": 0,
        "now_stamina": 0,
        "now_bp": bp,
    }


def build_tutorial_battle(character_id):
    character = {
        "em_id": character_id,
        "model_id": character_id,
        "em_name": "Local test",
        "em_race_name": "",
        "em_attribute": 0,
        "em_cnt": 3,
        "em_maxlv": 1,
        "em_hpmini": 100,
        "em_hpmax": 100,
        "em_hprate": 1.0,
        "em_atmini": 10,
        "em_atmax": 10,
        "em_atrate": 1.0,
        "em_remini": 5,
        "em_remax": 5,
        "em_rerate": 1.0,
        "em_def": 0,
        "em_defrate": 1.0,
        "atk_num": 1,
    }
    rates = {f"block_{color}_reat": 1.0 for color in (
        "red", "blue", "green", "yellow", "purple", "pink"
    )}
    return {
        "battleSeq": {
            "battle_sequence": [{
                "slot_array": [{
                    "chara_id": character_id,
                    "lv": 1,
                    "em_startcnt": 3,
                    "em_serif_start": "",
                    "em_serif_common": "",
                    "em_serif_dead": "",
                    "param": character.copy(),
                    "slot": 0,
                    "boss": False,
                }],
                "tile": {"block_count_num": 1, "block_rate_array": [rates]},
                "drop_array": [],
                "drop_array_survival": [],
            }],
            "block_y": [{"block_x": [(x + 2 * y) % 6 for x in range(6)]}
                        for y in range(5)],
            "use_block_flags": {f"use_{color}": True for color in (
                "red", "blue", "green", "yellow", "purple", "pink"
            )},
            "boss_get_info": {"get_flag": False, "lv": 1, "boss_gacha_free": False},
            "atk_rate": 1.0,
            "return_key": "synthetic-local-test",
            "puzzle_mission": [],
            "medal_boost_rate": 1.0,
        },
        "areaParam": {
            "area_id": 1,
            "area_name": "Local test",
            "battle_array": [{"area_id": 1, "bg_id": 1}],
        },
        "chara_id": character_id,
        "friendChara": {
            "char_id": character_id,
            "lv": 1,
            "param": character.copy(),
            "awake_param": {},
            "grace": [],
            "skill": [],
        },
    }
