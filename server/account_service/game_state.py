"""自建游戏状态与持久化，不代表原版规则。"""

import json
import re
import secrets
import sqlite3
from contextlib import closing


IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{1,64}\Z", re.ASCII)


class GameError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def load_seed(path):
    with open(path, encoding="utf-8") as file:
        seed = json.load(file)
    if not isinstance(seed, dict) or set(seed) != {"characters", "initial_team", "stages"}:
        raise ValueError("invalid game seed")
    for key in ("characters", "initial_team", "stages"):
        values = seed[key]
        if (not isinstance(values, list) or not values
                or any(not isinstance(value, str) or not IDENTIFIER.fullmatch(value) for value in values)
                or len(values) != len(set(values))):
            raise ValueError("invalid game seed")
    if not set(seed["initial_team"]) <= set(seed["characters"]):
        raise ValueError("invalid initial team")
    return seed


def initialize_db(db):
    with closing(sqlite3.connect(db, timeout=10)) as connection:
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS game_profiles (
                account_id INTEGER PRIMARY KEY REFERENCES accounts(id),
                team TEXT NOT NULL,
                unlocked_stages TEXT NOT NULL,
                cleared_stages TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS game_battles (
                id TEXT PRIMARY KEY,
                account_id INTEGER NOT NULL REFERENCES accounts(id),
                stage_id TEXT NOT NULL,
                outcome TEXT,
                response TEXT
            );
            CREATE UNIQUE INDEX IF NOT EXISTS one_active_battle
                ON game_battles(account_id) WHERE outcome IS NULL;
        """)


def open_profile(connection, account_id, seed):
    connection.execute(
        "INSERT OR IGNORE INTO game_profiles VALUES (?, ?, ?, ?)",
        (account_id, json.dumps(seed["initial_team"]), json.dumps(seed["stages"][:1]), "[]"),
    )
    row = connection.execute(
        "SELECT team, unlocked_stages, cleared_stages FROM game_profiles WHERE account_id = ?",
        (account_id,),
    ).fetchone()
    team, unlocked, cleared = (json.loads(value) for value in row)
    if (not set(team) <= set(seed["characters"])
            or not set(unlocked + cleared) <= set(seed["stages"])):
        raise GameError(409, "game seed is incompatible with saved progress")
    return {"characters": seed["characters"], "team": team,
            "unlocked_stages": unlocked, "cleared_stages": cleared}


def execute(db, account_id, seed, action, data=None, battle_id=None):
    with closing(sqlite3.connect(db, timeout=10, isolation_level=None)) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("BEGIN IMMEDIATE")
        with connection:
            profile = open_profile(connection, account_id, seed)
            if action == "home":
                row = connection.execute(
                    "SELECT id, stage_id FROM game_battles WHERE account_id = ? AND outcome IS NULL",
                    (account_id,),
                ).fetchone()
                profile["active_battle"] = None if row is None else {"id": row[0], "stage_id": row[1]}
                result = profile
            elif action == "team":
                team = data.get("team") if isinstance(data, dict) and set(data) == {"team"} else None
                if (not isinstance(team, list) or not team
                        or any(not isinstance(item, str) for item in team)
                        or len(team) != len(set(team)) or not set(team) <= set(profile["characters"])):
                    raise GameError(400, "invalid team")
                connection.execute("UPDATE game_profiles SET team = ? WHERE account_id = ?",
                                   (json.dumps(team), account_id))
                result = {"team": team}
            elif action == "start":
                stage = data.get("stage_id") if isinstance(data, dict) and set(data) == {"stage_id"} else None
                if not isinstance(stage, str) or stage not in profile["unlocked_stages"]:
                    raise GameError(400, "stage is not unlocked")
                if connection.execute(
                        "SELECT 1 FROM game_battles WHERE account_id = ? AND outcome IS NULL",
                        (account_id,)).fetchone():
                    raise GameError(409, "active battle exists")
                battle_id = secrets.token_urlsafe(24)
                connection.execute("INSERT INTO game_battles (id, account_id, stage_id) VALUES (?, ?, ?)",
                                   (battle_id, account_id, stage))
                result = {"id": battle_id, "stage_id": stage, "team": profile["team"]}
            elif action == "result":
                outcome = data.get("outcome") if isinstance(data, dict) and set(data) == {"outcome"} else None
                if outcome not in ("win", "loss"):
                    raise GameError(400, "invalid outcome")
                row = connection.execute(
                    "SELECT stage_id, outcome, response FROM game_battles WHERE id = ? AND account_id = ?",
                    (battle_id, account_id),
                ).fetchone()
                if row is None:
                    raise GameError(404, "battle not found")
                if row[1] is not None:
                    if row[1] != outcome:
                        raise GameError(409, "battle already completed")
                    result = json.loads(row[2])
                else:
                    stage = row[0]
                    if stage not in seed["stages"]:
                        raise GameError(409, "game seed is incompatible with saved progress")
                    if outcome == "win":
                        if stage not in profile["cleared_stages"]:
                            profile["cleared_stages"].append(stage)
                        index = seed["stages"].index(stage) + 1
                        if index < len(seed["stages"]) and seed["stages"][index] not in profile["unlocked_stages"]:
                            profile["unlocked_stages"].append(seed["stages"][index])
                    result = {"id": battle_id, "stage_id": stage, "outcome": outcome,
                              "unlocked_stages": profile["unlocked_stages"],
                              "cleared_stages": profile["cleared_stages"]}
                    connection.execute(
                        "UPDATE game_profiles SET unlocked_stages = ?, cleared_stages = ? WHERE account_id = ?",
                        (json.dumps(profile["unlocked_stages"]), json.dumps(profile["cleared_stages"]), account_id),
                    )
                    connection.execute("UPDATE game_battles SET outcome = ?, response = ? WHERE id = ?",
                                       (outcome, json.dumps(result), battle_id))
            else:
                raise ValueError("invalid game action")
            return result
