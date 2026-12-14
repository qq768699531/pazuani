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
    def test_configured_entry_point_serves_requests(self):
        with tempfile.TemporaryDirectory() as directory:
            seed_file = os.path.join(directory, "seed.json")
            with open(seed_file, "w", encoding="utf-8") as file:
                json.dump(SEED, file)
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            env = os.environ.copy()
            env.update(PAZUANI_LISTEN_URL=f"http://127.0.0.1:{port}",
                       PAZUANI_ACCOUNT_DB=os.path.join(directory, "state.sqlite"),
                       PAZUANI_GAME_SEED=seed_file)
            process = subprocess.Popen([sys.executable, "-c", "import app; app.run_configured()"],
                                       cwd=os.path.dirname(__file__), env=env,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            try:
                deadline = time.monotonic() + 10
                while True:
                    if process.poll() is not None:
                        self.fail("service exited before listening")
                    try:
                        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
                        connection.request("GET", "/api/v1/home")
                        response = connection.getresponse()
                        self.assertEqual(response.status, 401)
                        response.read()
                        connection.close()
                        break
                    except ConnectionRefusedError:
                        if time.monotonic() >= deadline:
                            self.fail("service did not start listening")
                        time.sleep(0.05)
            finally:
                process.terminate()
                process.wait(timeout=5)
                process.stderr.close()


if __name__ == "__main__":
    unittest.main()
