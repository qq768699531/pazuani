"""游戏服务及客户端兼容接口。"""

import json
import logging
import math
from pathlib import Path

import character_inventory
import save_storage
import wire_protocol
import tutorial_fixture


VERSION_PATH = "/~app03/v63000/request_app_version.php"
TEMPORARY_CREDENTIAL_PATH = "/~app03/v63000/request_temporary_credential.php"
TOKEN_CREDENTIAL_PATH = "/~app03/v63000/request_token_credential.php"
ROOT_FLAG_UPDATE_PATH = "/~app03/v63000/request_root_flag_update.php"
ASSET_UPDATE_PATH = "/~app03/v63000/request_exec_asset_update.php"
FINISH_ASSET_UPDATE_PATH = "/~app03/v63000/request_finish_asset_update.php"
TUTORIAL_PROGRESS_PATH = "/~app03/v63000/request_tutorial_progress.php"
TUTORIAL_PROGRESS_UPDATE_PATH = "/~app03/v63000/request_tutorial_progress_update.php"
TUTORIAL_TOPICS_UPDATE_PATH = "/~app03/v63000/request_update_tutorial_topics.php"
TUTORIAL_CLEAR_PATH = "/~app03/v63000/request_tutorial_clear.php"
UPDATE_DISPLAY_NAME_PATH = "/~app03/v63000/request_update_mobaname.php"
ACCOUNT_DELETE_CHECK_PATH = "/~app03/v63000/request_user_account_delete_check.php"
TITLE_PARAM_PATH = "/~app03/v63000/request_title_param.php"
SAVE_CHECK_PATH = "/~app03/v63000/request_savedata_check.php"
SAVE_CREATE_PATH = "/~app03/v63000/request_savedata_create.php"
TUTORIAL_BATTLE_PATH = "/~app03/v63000/request_new_tutorial.php"
BATTLE_COMPO_PATH = "/~app03/v63000/request_battle_compo.php"
USER_ITEM_PATH = "/~app03/v63000/request_user_item.php"
CHARACTER_COUNT_PATH = "/~app03/v63000/request_num_stock_chara.php"
CHARACTER_STOCK_PATH = "/~app03/v63000/request_stock.php"
CHARACTER_PAGE_PATH = "/~app03/v63000/request_mypage_chara.php"
CHARACTER_MYPAGE_STOCK_PATH = "/~app03/v63000/request_mypage_chara_stockchara.php"
CHARACTER_STATUS_PATH = "/~app03/v63000/request_chara_status.php"
CHARACTER_DESCRIPTION_PATH = "/~app03/v63000/request_chara_description.php"
CHARACTER_COLLECTION_PATH = "/~app03/v63000/request_dukan.php"
GACHA_PARAM_PATH = "/~app03/v63000/request_gacha_param2.php"
FRIEND_GACHA_PATH = "/~app03/v63000/request_friend_gacha.php"
ITEM_PARAM_PATH = "/~app03/v63000/request_item_param.php"
LOGIN_BONUS_PATH = "/~app03/v63000/request_loginbonus_itemget.php"
GIFT_PARAM_LIST_PATH = "/~app03/v63000/request_gift_param_list.php"
SUPPORT_NOTICE_PATH = "/~app03/v63000/request_support_notice.php"
OPTION_GET_PATH = "/~app03/v63000/request_option_get.php"
OPTION_SET_PATH = "/~app03/v63000/request_option_set.php"
REMOTE_GET_PATH = "/~app03/v63000/request_remote_get.php"
REMOTE_SET_PATH = "/~app03/v63000/request_remote_set.php"
RESTAURANT_HOME_PATH = "/~app03/v63000/request_restaurant_home.php"
RESTAURANT_EXIT_PATH = "/~app03/v63000/request_restaurant_exit.php"
RESTAURANT_DETAIL_PATH = "/~app03/v63000/request_restaurant.php"
RESTAURANT_GIVE_PATH = "/~app03/v63000/request_restaurant_give.php"
MAIL_NUM_PATH = "/~app03/v63000/request_mail_num.php"
MAIL_LIST_PATH = "/~app03/v63000/request_mail_list.php"
MAIL_OPEN_PATH = "/~app03/v63000/request_mail_open.php"
MAIL_ALL_OPEN_PATH = "/~app03/v63000/request_mail_all_open.php"
MONEY_PATH = "/~app03/v63000/request_update_money.php"
EVO_STOCK_PATH = "/~app03/v63000/request_evo_item_stock.php"
EVO_SELL_PATH = "/~app03/v63000/request_sell_evo_item.php"
MISSION_BATTLE_PATH = "/~app03/v63000/request_mission_update_battle_param.php"
USE_BP_PATH = "/~app03/v63000/request_useBp.php"
BIG_BOSS_RESULT_PATH = "/~app03/v63000/request_bigboss_result.php"
SAVE_INITIALIZE_PATH = "/~app03/v63000/request_init_savedata.php"
MY_PAGE_PATH = "/~app03/v63000/request_mypage.php"
HOME_PARAM_PATH = "/~app03/v63000/request_home_param.php"
MY_FRIENDS_PATH = "/~app03/v63000/request_my_friend_data.php"
EQUIP_DATA_PATH = "/~app03/v63000/request_equip_data.php"
EQUIP_SAVE_PATH = "/~app03/v63000/request_equip.php"
CHARA_BOOST_PATH = "/~app03/v63000/request_chara_boost_data.php"
CHARA_LEVEL_PATH = "/~app03/v63000/request_lvup_param.php"
ADV_PART_PATH = "/~app03/v63000/request_adv_part_data.php"
ADV_STOCK_HOME_PATH = "/~app03/v63000/request_adv_part_all_user_stock_home.php"
ADV_PRESENT_LIST_PATH = "/~app03/v63000/request_adv_part_present_item_list.php"
ADV_PRESENT_CLAIM_PATH = "/~app03/v63000/request_adv_part_present_item_user_add.php"
ADV_PLAY_FLAG_PATH = "/~app03/v63000/request_set_adv_part_play_flag.php"
CHARACTER_LIST_PATH = "/~app03/v63000/request_chara_name_model_id_list.php"
TEST_SESSION = {"user_id": "1", "session_id": "pazuani-local-session-1"}
# 进度枚举及标题分支来自客户端；状态转换为本地测试规则。
TUTORIAL_START = 0
TUTORIAL_CLEAR = save_storage.TUTORIAL_CLEAR
TITLE_FIRST_PLAY = 0
TITLE_OPEN_HOME = 1
TITLE_RESUME_TUTORIAL = 2
IMPLEMENTED_POST_PATHS = frozenset({
    TOKEN_CREDENTIAL_PATH,
    ROOT_FLAG_UPDATE_PATH,
    ASSET_UPDATE_PATH,
    FINISH_ASSET_UPDATE_PATH,
    TUTORIAL_PROGRESS_PATH,
    TUTORIAL_PROGRESS_UPDATE_PATH,
    TUTORIAL_TOPICS_UPDATE_PATH,
    TUTORIAL_CLEAR_PATH,
    UPDATE_DISPLAY_NAME_PATH,
    ACCOUNT_DELETE_CHECK_PATH,
    TITLE_PARAM_PATH,
    SAVE_CHECK_PATH,
    SAVE_CREATE_PATH,
    TUTORIAL_BATTLE_PATH,
    BATTLE_COMPO_PATH,
    USER_ITEM_PATH,
    CHARACTER_COUNT_PATH,
    CHARACTER_STOCK_PATH,
    CHARACTER_PAGE_PATH,
    CHARACTER_MYPAGE_STOCK_PATH,
    CHARACTER_STATUS_PATH,
    CHARACTER_DESCRIPTION_PATH,
    CHARACTER_COLLECTION_PATH,
    GACHA_PARAM_PATH,
    FRIEND_GACHA_PATH,
    ITEM_PARAM_PATH,
    LOGIN_BONUS_PATH,
    GIFT_PARAM_LIST_PATH,
    SUPPORT_NOTICE_PATH,
    OPTION_GET_PATH,
    OPTION_SET_PATH,
    REMOTE_GET_PATH,
    REMOTE_SET_PATH,
    RESTAURANT_HOME_PATH,
    RESTAURANT_EXIT_PATH,
    RESTAURANT_DETAIL_PATH,
    RESTAURANT_GIVE_PATH,
    MAIL_NUM_PATH,
    MAIL_LIST_PATH,
    MAIL_OPEN_PATH,
    MAIL_ALL_OPEN_PATH,
    MONEY_PATH,
    EVO_STOCK_PATH,
    EVO_SELL_PATH,
    MISSION_BATTLE_PATH,
    USE_BP_PATH,
    BIG_BOSS_RESULT_PATH,
    SAVE_INITIALIZE_PATH,
    MY_PAGE_PATH,
    HOME_PARAM_PATH,
    MY_FRIENDS_PATH,
    EQUIP_DATA_PATH,
    EQUIP_SAVE_PATH,
    CHARA_BOOST_PATH,
    CHARA_LEVEL_PATH,
    ADV_PART_PATH,
    ADV_STOCK_HOME_PATH,
    ADV_PRESENT_LIST_PATH,
    ADV_PRESENT_CLAIM_PATH,
    ADV_PLAY_FLAG_PATH,
    CHARACTER_LIST_PATH,
})


REQUEST_PATHS = IMPLEMENTED_POST_PATHS | {VERSION_PATH, TEMPORARY_CREDENTIAL_PATH}


def load_config(environ):
    names = ("PAZUANI_ORIGINAL_CIPHER_KEY_FILE", "PAZUANI_ORIGINAL_SIGNATURE_KEY_FILE",
             "PAZUANI_ORIGINAL_APP_VERSION")
    values = [environ.get(name) for name in names]
    if not any(values):
        return None
    if not all(values):
        raise ValueError("all original service settings are required")
    cipher_key = Path(values[0]).read_bytes()
    signature_key = Path(values[1]).read_bytes()
    if not cipher_key or not signature_key:
        raise ValueError("original service keys must not be empty")
    version = int(values[2])
    if not 1 <= version <= 2147483647:
        raise ValueError("invalid original app version")
    return cipher_key, signature_key, version


def load_character_catalog(path):
    if not path:
        return None
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError("invalid character catalog")
    result = {}
    for row in data:
        if (not isinstance(row, dict) or set(row) != {"id", "name", "model_id", "rarity"}
                or not isinstance(row["name"], str)
                or any(type(row[key]) is not int or not -(2 ** 31) <= row[key] < 2 ** 31
                       for key in ("id", "model_id", "rarity"))
                or row["id"] in result):
            raise ValueError("invalid character catalog")
        result[row["id"]] = row
    return result


def character_list(payload, catalog, allow_test_defaults=False):
    value = payload.get("chara_id_list")
    if not isinstance(value, str):
        raise ValueError("invalid character identifiers")
    try:
        identifiers = json.loads(value)
    except RecursionError:
        raise ValueError("invalid character identifiers") from None
    if (not isinstance(identifiers, list)
            or any(type(item) is not int or not -(2 ** 31) <= item < 2 ** 31
                   for item in identifiers)):
        raise ValueError("invalid character identifiers")
    if catalog is None and not allow_test_defaults:
        return None
    catalog = catalog if catalog is not None else {}
    missing = any(item not in catalog for item in identifiers)
    if missing:
        if not allow_test_defaults:
            raise LookupError("character data unavailable")
        logging.warning("Character data missing; using synthetic local test defaults")
    default = {"name": "1", "model_id": 1, "rarity": 1}
    rows = [catalog.get(item, default) for item in identifiers]
    return {
        "nameList": [row["name"] for row in rows],
        "modelIdList": [row["model_id"] for row in rows],
        "rarityList": [row["rarity"] for row in rows],
    }


def response(config, data):
    cipher_key, signature_key, _ = config
    header = '{"id":0,"statusCode":200,"description":"","bCompress":false}'
    body = "" if data is None else json.dumps(data, ensure_ascii=True, separators=(",", ":"))
    return wire_protocol.encode_response(header, body, cipher_key, signature_key).encode("ascii")


def version_response(config):
    return response(config, {"app_version": config[2]})


def test_tutorial_battle(db, payload):
    user_id = payload.get("user_id")
    if (not all(isinstance(payload.get(name), str) and payload[name]
                for name in ("session_id", "user_id", "device_id"))
            or len(user_id.encode("utf-8")) > 256 or type(payload.get("cam_mode")) is not bool):
        raise ValueError("invalid tutorial battle request")
    character_id = save_storage.tutorial_character(db, user_id)
    return tutorial_fixture.build_tutorial_battle(character_id) if character_id is not None else None


def test_tutorial_character(db, payload):
    user_id = payload.get("user_id")
    if (not all(isinstance(payload.get(name), str) and payload[name]
                for name in ("session_id", "user_id", "device_id"))
            or len(user_id.encode("utf-8")) > 256):
        raise ValueError("invalid tutorial home request")
    return save_storage.tutorial_character(db, user_id)


def test_supported_character(db, payload):
    return save_storage.supported_character(db, test_user_id(payload))


def bootstrap_test_inventory(db, user_id, character_id, catalog, allow_defaults):
    if character_inventory.test_bootstrapped(db, user_id):
        return True
    if not 0 <= character_id <= character_inventory.MAX_INT:
        raise character_inventory.InventoryConflict("unsupported test character")
    characters = character_list({"chara_id_list": json.dumps([character_id])},
                                catalog, allow_defaults)
    if characters is None:
        return False
    starter = tutorial_fixture.build_tutorial_battle(character_id)["friendChara"]
    starter.update({"serial_no": 0, "exp": 0})
    starter["param"]["model_id"] = characters["modelIdList"][0]
    starter["param"]["em_name"] = characters["nameList"][0]
    return character_inventory.bootstrap_test_character(db, user_id, starter)


def test_user_id(payload):
    user_id = payload.get("user_id")
    if (not all(isinstance(payload.get(name), str) and payload[name]
                for name in ("session_id", "user_id", "device_id"))
            or len(user_id.encode("utf-8")) > 256):
        raise ValueError("invalid test request")
    return user_id


def test_saved_items(db, payload):
    user_id = test_user_id(payload)
    rows = save_storage.items(db, user_id)
    if rows is None:
        return None
    return {"user_items": [
        {"item_id": item_id, "num": num, "param": {
            "use_item_id": use_item_id, "name": name, "txt": txt,
            "ctgry_id": ctgry_id, "icon_id": icon_id,
        }}
        for item_id, num, use_item_id, name, txt, ctgry_id, icon_id in rows
    ]}


def test_item_parameters(db, payload):
    user_id = test_user_id(payload)
    item_id = payload.get("itm_id")
    if type(item_id) is not int or not -(2 ** 31) <= item_id < 2 ** 31:
        raise ValueError("invalid item identifier")
    row = save_storage.item_parameters(db, user_id, item_id)
    if row is None:
        return None
    if row[0] is None:
        if item_id != tutorial_fixture.TUTORIAL_ITEM_ID:
            raise LookupError("item data unavailable")
        logging.warning("Tutorial item parameters use synthetic local test data")
        return {"item_param": tutorial_fixture.TUTORIAL_ITEM_PARAMETERS}
    use_item_id, name, txt, ctgry_id, icon_id = row
    return {"item_param": {
        "use_item_id": use_item_id, "name": name, "txt": txt,
        "ctgry_id": ctgry_id, "icon_id": icon_id,
    }}


def test_login_bonus(db, payload):
    user_id = test_user_id(payload)
    mode = payload.get("rmode")
    if type(mode) is not int or mode not in (0, 1):
        raise ValueError("invalid test request")
    if save_storage.supported_character(db, user_id) is None:
        return None
    # 本地暂不发放奖励；模式 0 不触发奖励动画，模式 1 返回空白查看页。
    return {
        "usedSheetNo": -1 if mode == 0 else 0,
        "iconList": [], "iconNum": [],
        "countLogin": 0, "countLoginTotal": 0,
        "getItemLogin": None, "getItemTotalLogin": None,
        "nextDaySec": 86400,
    }


def test_mail_count(db, payload):
    count = save_storage.unopened_mail_count(db, test_user_id(payload))
    return {"notOpenNum": count} if count is not None else None


def record_tutorial_mission_battle(db, payload):
    user_id = test_user_id(payload)
    counters = (
        "max_chain_num", "sp_attack_num", "enemy_dead_num",
        "delete_block_fire_num", "delete_block_ice_num", "delete_block_storm_num",
        "delete_block_holy_num", "delete_block_magic_num", "delete_block_life_num",
    )
    if any(type(payload.get(key)) is not int or not 0 <= payload[key] < 2 ** 31
           for key in counters):
        raise ValueError("invalid mission battle counters")
    enemies = payload.get("defeat_enemy_array")
    if (not isinstance(enemies, list)
            or any(type(value) is not int or not -(2 ** 31) <= value < 2 ** 31
                   for value in enemies)):
        raise ValueError("invalid mission battle enemies")
    data = {key: payload[key] for key in counters}
    data["defeat_enemy_array"] = enemies
    return save_storage.record_tutorial_mission_battle(
        db, user_id, json.dumps(data, sort_keys=True, separators=(",", ":")))


def test_boss_result(db, payload):
    character_id = test_tutorial_character(db, payload)
    if character_id is None:
        return None
    damage = payload.get("damage")
    rate = payload.get("medal_boost_rate")
    if (type(damage) is not int or not 0 <= damage < 2 ** 63
            or type(rate) not in (int, float) or not 0 <= rate <= 3.4028235e38
            or not math.isfinite(rate)):
        raise ValueError("invalid tutorial result")
    bp = save_storage.record_tutorial_boss_result(db, payload["user_id"], damage, rate)
    if bp is None:
        return None
    return tutorial_fixture.build_tutorial_boss_result(damage, bp, character_id)


def record_tutorial_story_played(db, payload):
    user_id = payload.get("user_id")
    if (not all(isinstance(payload.get(name), str) and payload[name]
                for name in ("session_id", "user_id", "device_id"))
            or len(user_id.encode("utf-8")) > 256):
        raise ValueError("invalid tutorial request")
    return save_storage.record_story_played(db, user_id, payload["adv_part_id"],
                                            payload["event_type"])


def test_save_request(db, path, payload):
    user_id = payload.get("user_id")
    if not isinstance(user_id, str) or not user_id or len(user_id.encode("utf-8")) > 256:
        raise ValueError("invalid user identifier")
    if path == SAVE_CREATE_PATH:
        character_id = payload.get("character_id")
        invite_code = payload.get("inviteCode")
        if (type(character_id) is not int or not -(2 ** 31) <= character_id < 2 ** 31
                or not isinstance(invite_code, str)):
            raise ValueError("invalid save request")
        save_storage.create_save(db, user_id, character_id)
        return {}
    return {"result": 1 if save_storage.save_exists(db, user_id) else 0}
