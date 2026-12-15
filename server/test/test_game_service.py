import http.client
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import app
import game_state


SEED = {"characters": ["one", "two"], "initial_team": ["one"], "stages": ["first", "second"]}


class GameServiceTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.temp.name, "game.sqlite")
        self.start_server()
        self.assertEqual(self.request("POST", "/api/accounts",
                                      {"username": "player", "password": "password123"})[0], 201)
        status, login = self.request("POST", "/api/v1/sessions",
                                     {"username": "player", "password": "password123"})
        self.assertEqual(status, 200)
        self.token = login["token"]

    def start_server(self):
        self.server = app.AccountServer(("127.0.0.1", 0), self.db, seed=SEED)
        self.thread = threading.Thread(target=self.server.serve_forever)
        self.thread.start()

    def stop_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def tearDown(self):
        self.stop_server()
        self.temp.cleanup()

    def request(self, method, path, body=None, token=None):
        connection = http.client.HTTPConnection(*self.server.server_address, timeout=5)
        headers = {}
        if body is not None:
            body = json.dumps(body)
            headers["Content-Type"] = "application/json"
        if token is not None:
            headers["Authorization"] = "Bearer " + token
        connection.request(method, path, body, headers)
        response = connection.getresponse()
        data = response.read()
        result = (response.status, json.loads(data) if data else None)
        connection.close()
        return result

    def test_play_progress_restart_and_idempotent_result(self):
        self.assertEqual(self.request("GET", "/api/v1/home")[0], 401)
        status, home = self.request("GET", "/api/v1/home", token=self.token)
        self.assertEqual((status, home["unlocked_stages"], home["team"]),
                         (200, ["first"], ["one"]))
        self.assertEqual(self.request("PUT", "/api/v1/team", {"team": ["two", "one"]}, self.token),
                         (200, {"team": ["two", "one"]}))
        self.assertEqual(self.request("POST", "/api/v1/battles", {"stage_id": "second"}, self.token)[0], 400)
        status, battle = self.request("POST", "/api/v1/battles", {"stage_id": "first"}, self.token)
        self.assertEqual((status, battle["team"]), (201, ["two", "one"]))
        self.assertEqual(self.request("POST", "/api/v1/battles", {"stage_id": "first"}, self.token)[0], 409)
        self.stop_server()
        self.start_server()
        self.assertEqual(self.request("GET", "/api/v1/home", token=self.token)[1]["active_battle"]["id"],
                         battle["id"])
        path = "/api/v1/battles/" + battle["id"] + "/result"
        status, result = self.request("POST", path, {"outcome": "win"}, self.token)
        self.assertEqual((status, result["cleared_stages"], result["unlocked_stages"]),
                         (200, ["first"], ["first", "second"]))
        self.assertEqual(self.request("POST", path, {"outcome": "win"}, self.token), (200, result))
        self.assertEqual(self.request("POST", path, {"outcome": "loss"}, self.token)[0], 409)
        self.stop_server()
        self.start_server()
        home = self.request("GET", "/api/v1/home", token=self.token)[1]
        self.assertEqual((home["team"], home["cleared_stages"], home["active_battle"]),
                         (["two", "one"], ["first"], None))
        status, battle = self.request("POST", "/api/v1/battles", {"stage_id": "second"}, self.token)
        self.assertEqual(status, 201)
        path = "/api/v1/battles/" + battle["id"] + "/result"
        self.assertEqual(self.request("POST", path, {"outcome": "loss"}, self.token)[1]["cleared_stages"],
                         ["first"])

    def test_validation_and_account_isolation(self):
        for team in ([], ["one", "one"], ["unknown"], [None], "one"):
            self.assertEqual(self.request("PUT", "/api/v1/team", {"team": team}, self.token)[0], 400)
        self.assertEqual(self.request("POST", "/api/v1/accounts",
                                      {"username": "other", "password": "password123"})[0], 201)
        other = self.request("POST", "/api/sessions",
                             {"username": "other", "password": "password123"})[1]["token"]
        battle = self.request("POST", "/api/v1/battles", {"stage_id": "first"}, self.token)[1]
        path = "/api/v1/battles/" + battle["id"] + "/result"
        self.assertEqual(self.request("POST", path, {"outcome": "win"}, other)[0], 404)
        self.assertEqual(self.request("POST", path, {"outcome": []}, self.token)[0], 400)
        self.assertEqual(self.request("DELETE", "/api/v1/session", token=self.token)[0], 204)
        self.assertEqual(self.request("GET", "/api/v1/home", token=self.token)[0], 401)

    def test_concurrent_starts_allow_one_active_battle(self):
        def start(_):
            return self.request("POST", "/api/v1/battles", {"stage_id": "first"}, self.token)[0]
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(start, range(2))), [201, 409])

    def test_seed_validation_and_incompatible_save(self):
        filename = os.path.join(self.temp.name, "seed.json")
        with open(filename, "w", encoding="utf-8") as file:
            json.dump({"characters": ["one"], "initial_team": ["missing"], "stages": ["first"]}, file)
        with self.assertRaises(ValueError):
            game_state.load_seed(filename)
        with open(filename, "w", encoding="utf-8") as file:
            json.dump(SEED, file)
        self.assertEqual(game_state.load_seed(filename), SEED)
        self.server.seed = None
        self.assertEqual(self.request("GET", "/api/v1/home", token=self.token)[0], 503)
        self.server.seed = SEED
        self.request("GET", "/api/v1/home", token=self.token)
        self.server.seed = {"characters": ["one"], "initial_team": ["one"], "stages": ["other"]}
        self.assertEqual(self.request("GET", "/api/v1/home", token=self.token)[0], 409)

    def test_preflight_supports_result_and_rejects_other_origins(self):
        self.server.origins = ("http://localhost:3000",)
        connection = http.client.HTTPConnection(*self.server.server_address, timeout=5)
        path = "/api/v1/battles/" + "a" * 32 + "/result"
        connection.request("OPTIONS", path, headers={"Origin": "http://localhost:3000"})
        response = connection.getresponse()
        self.assertEqual(response.status, 204)
        self.assertEqual(response.getheader("Access-Control-Allow-Methods"), "POST")
        response.read()
        connection.close()
        connection = http.client.HTTPConnection(*self.server.server_address, timeout=5)
        connection.request("OPTIONS", path, headers={"Origin": "http://localhost:3001"})
        response = connection.getresponse()
        self.assertEqual(response.status, 403)
        response.read()
        connection.close()


class StartupTest(unittest.TestCase):
    def test_fresh_runtime_starts_without_database_keys_or_resource_files(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory) / "runtime"
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            env = {key: value for key, value in os.environ.items()
                   if not key.startswith("PAZUANI_")}
            env.update(PAZUANI_SERVER_RUNTIME=str(runtime), PAZUANI_SERVER_PORT=str(port),
                       PYTHONDONTWRITEBYTECODE="1")
            server_dir = Path(__file__).resolve().parents[1]
            process = subprocess.Popen(
                [sys.executable, "-B", str(server_dir / "main.py")],
                cwd=server_dir, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

            def response_status(path):
                connection = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
                try:
                    connection.request("GET", path)
                    response = connection.getresponse()
                    status = response.status
                    response.read()
                    return status
                finally:
                    connection.close()

            try:
                deadline = time.monotonic() + 10
                while True:
                    if process.poll() is not None:
                        self.fail(f"fresh service exited: {process.stderr.read()!r}")
                    try:
                        for path, expected in (
                                ("/news", 200),
                                ("/api/v1/session", 401),
                                ("/~app03/AssetBundles/v63000/AssetList_android.txt", 404),
                                ("/~app03/v63000/request_app_version.php", 503)):
                            self.assertEqual(response_status(path), expected)
                        break
                    except ConnectionRefusedError:
                        if time.monotonic() >= deadline:
                            self.fail("fresh service did not start listening")
                        time.sleep(0.05)
                self.assertTrue((runtime / f"resource-candidate-{port}.sqlite").is_file())
                self.assertFalse((runtime / "original-cipher.key").exists())
                self.assertFalse((runtime / "original-signature.key").exists())
            finally:
                if process.poll() is None:
                    process.terminate()
                    process.wait(timeout=5)
                process.stderr.close()

    def test_unified_entry_serves_news_accounts_and_resources_on_one_port(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory) / "runtime"
            runtime.mkdir()
            assets = Path(directory) / "assets"
            (assets / "UI").mkdir(parents=True)
            (assets / "UI" / "sample.assetbundle").write_bytes(b"isolated resource")
            (runtime / "resource-root.txt").write_text(str(assets), encoding="utf-8")
            for name in ("AssetList.txt", "AssetListTutorial.txt"):
                (runtime / name).write_text("0,UI/sample,1,\n", encoding="ascii")
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            env = {key: value for key, value in os.environ.items()
                   if not key.startswith("PAZUANI_")}
            env.update(PAZUANI_SERVER_RUNTIME=str(runtime), PAZUANI_SERVER_PORT=str(port),
                       PYTHONDONTWRITEBYTECODE="1")
            server_dir = Path(__file__).resolve().parents[1]
            def start_server():
                process = subprocess.Popen(
                    [sys.executable, "-B", str(server_dir / "main.py")],
                    cwd=server_dir, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
                deadline = time.monotonic() + 10
                while True:
                    if process.poll() is not None:
                        self.fail(f"server exited before listening: {process.stderr.read()!r}")
                    try:
                        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
                        connection.request("GET", "/api/v1/session")
                        response = connection.getresponse()
                        self.assertEqual(response.status, 401)
                        response.read()
                        connection.close()
                        return process
                    except ConnectionRefusedError:
                        if time.monotonic() >= deadline:
                            self.fail("service did not start listening")
                        time.sleep(0.05)

            def stop_server(process):
                process.terminate()
                process.wait(timeout=5)
                process.stderr.close()

            process = start_server()
            try:
                connection = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
                connection.request("GET", "/news")
                response = connection.getresponse()
                self.assertEqual(response.status, 200)
                self.assertIn("ローカル実装".encode(), response.read())
                connection.close()
                connection = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
                connection.request("GET", "/~app03/AssetBundles/v63000/AssetList_android.txt")
                response = connection.getresponse()
                self.assertEqual(response.status, 200)
                self.assertIn(b"UI/sample", response.read())
                connection.close()
                connection = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
                connection.request("GET", "/~app03/v63000/request_app_version.php")
                response = connection.getresponse()
                self.assertEqual(response.status, 503)
                response.read()
                connection.close()
                self.assertTrue((runtime / f"resource-candidate-{port}.sqlite").is_file())

                payload = json.dumps({"username": "isolated_user", "password": "password123"})
                connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                connection.request("POST", "/api/accounts", payload, {"Content-Type": "application/json"})
                response = connection.getresponse()
                self.assertEqual(response.status, 201)
                response.read()
                connection.close()
                stop_server(process)
                process = start_server()
                connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                connection.request("POST", "/api/accounts", payload, {"Content-Type": "application/json"})
                response = connection.getresponse()
                self.assertEqual(response.status, 409)
                response.read()
                connection.close()
            finally:
                if process.poll() is None:
                    stop_server(process)


if __name__ == "__main__":
    unittest.main()
