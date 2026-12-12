import concurrent.futures
import hashlib
import http.client
import json
import os
import sqlite3
import tempfile
import threading
import time
import unittest
from contextlib import closing

from app import AccountServer
from config import parse_config


class AccountServerTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.directory.name, "accounts.sqlite3")
        self.start_server()

    def tearDown(self):
        self.stop_server()
        self.directory.cleanup()

    def start_server(self):
        self.server = AccountServer(("127.0.0.1", 0), self.db)
        self.thread = threading.Thread(target=self.server.serve_forever)
        self.thread.start()

    def stop_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def request(self, method, path, body=None, token=None, headers=None):
        headers = dict(headers or {})
        if isinstance(body, dict):
            body = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        if token is not None:
            headers["Authorization"] = "Bearer " + token
        conn = http.client.HTTPConnection(*self.server.server_address, timeout=5)
        try:
            conn.request(method, path, body, headers)
            response = conn.getresponse()
            raw = response.read()
            data = json.loads(raw) if raw else None
            return response.status, data
        finally:
            conn.close()

    def register_and_login(self):
        credentials = {"username": "Alice_1", "password": "密码password"}
        status, account = self.request("POST", "/api/accounts", credentials)
        self.assertEqual(status, 201)
        status, session = self.request("POST", "/api/sessions", credentials)
        self.assertEqual(status, 200)
        self.assertEqual(account, {"account_id": session["account_id"], "username": "Alice_1"})
        return credentials, account, session["token"]

    def test_registration_login_and_revocation(self):
        credentials, account, token = self.register_and_login()
        status, data = self.request("POST", "/api/accounts", credentials)
        self.assertEqual(status, 409)
        self.assertIsInstance(data["error"], str)
        for username, password in (("Alice_1", "wrongpass"), ("missing", "密码password")):
            status, data = self.request("POST", "/api/sessions", {"username": username, "password": password})
            self.assertEqual(status, 401)
            self.assertIn("error", data)
        self.assertEqual(self.request("GET", "/api/session", token=token), (200, account))
        self.assertEqual(self.request("DELETE", "/api/session", token=token), (204, None))
        self.assertEqual(self.request("GET", "/api/session", token=token)[0], 401)
        self.assertEqual(self.request("DELETE", "/api/session", token=token)[0], 401)

    def test_persistence_hashing_and_expiry(self):
        credentials, account, token = self.register_and_login()
        with closing(sqlite3.connect(self.db)) as db:
            salt, stored_password = db.execute("SELECT salt, password_hash FROM accounts").fetchone()
            stored_token = db.execute("SELECT token_hash FROM sessions").fetchone()[0]
            self.assertEqual(len(salt), 16)
            self.assertNotEqual(stored_password, credentials["password"].encode())
            self.assertEqual(stored_token, hashlib.sha256(token.encode()).digest())
        self.stop_server()
        self.start_server()
        self.assertEqual(self.request("GET", "/api/session", token=token), (200, account))
        status, second_session = self.request("POST", "/api/sessions", credentials)
        self.assertEqual(status, 200)
        self.assertEqual(self.request("DELETE", "/api/session", token=second_session["token"])[0], 204)
        self.stop_server()
        self.start_server()
        self.assertEqual(self.request("GET", "/api/session", token=second_session["token"])[0], 401)
        self.assertEqual(self.request("GET", "/api/session", token=token), (200, account))
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("UPDATE sessions SET expires_at = ? WHERE token_hash = ?", (int(time.time()) - 1, stored_token))
            db.commit()
        self.assertEqual(self.request("GET", "/api/session", token=token)[0], 401)
        self.assertEqual(self.request("DELETE", "/api/session", token=token)[0], 401)

    def test_invalid_requests(self):
        cases = [
            ("POST", "/api/accounts", b"{", {"Content-Type": "application/json"}),
            ("POST", "/api/accounts", b"x" * 4097, {"Content-Type": "application/json"}),
            ("POST", "/api/accounts", {"username": "ab", "password": "longpassword"}, {}),
            ("POST", "/api/accounts", {"username": "用户_1", "password": "longpassword"}, {}),
            ("POST", "/api/accounts", {"username": "valid", "password": "short"}, {}),
            ("POST", "/api/accounts", {"username": "valid", "password": "x" * 129}, {}),
            ("POST", "/api/accounts", {"username": "valid", "password": "password", "extra": 1}, {}),
            ("POST", "/api/accounts", b"{}", {"Content-Type": "text/plain"}),
            ("POST", "/unknown", {}, {}),
            ("GET", "/api/session", None, {}),
            ("GET", "/api/unknown", None, {}),
            ("PUT", "/api/session", None, {}),
        ]
        for method, path, body, headers in cases:
            with self.subTest(method=method, path=path, body=body):
                status, data = self.request(method, path, body, headers=headers)
                self.assertGreaterEqual(status, 400)
                self.assertIsInstance(data["error"], str)
        for token in ("bad", "A" * 42 + "é", "A" * 43):
            self.assertEqual(self.request("GET", "/api/session", token=token)[0], 401)

    def test_password_boundaries_and_unique_salts(self):
        for username, password in (("min", "p" * 8), ("max", "p" * 128), ("same", "p" * 8)):
            credentials = {"username": username, "password": password}
            self.assertEqual(self.request("POST", "/api/accounts", credentials)[0], 201)
            self.assertEqual(self.request("POST", "/api/sessions", credentials)[0], 200)
        with closing(sqlite3.connect(self.db)) as db:
            salts = [row[0] for row in db.execute("SELECT salt FROM accounts")]
        self.assertEqual(len(set(salts)), 3)

    def test_concurrent_duplicate_registration(self):
        credentials = {"username": "same_user", "password": "password"}
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(self.request, "POST", "/api/accounts", credentials) for _ in range(2)]
            self.assertEqual(sorted(f.result()[0] for f in futures), [201, 409])


class ConfigurationTests(unittest.TestCase):
    def test_required_explicit_configuration(self):
        self.assertEqual(
            parse_config({"PAZUANI_LISTEN_URL": "http://127.0.0.1:8000", "PAZUANI_ACCOUNT_DB": "db.sqlite"}),
            ("127.0.0.1", 8000, "db.sqlite"),
        )
        self.assertEqual(
            parse_config({"PAZUANI_LISTEN_URL": "http://[::1]:8000", "PAZUANI_ACCOUNT_DB": "db.sqlite"})[:2],
            ("::1", 8000),
        )
        self.assertEqual(
            parse_config({"PAZUANI_LISTEN_URL": "http://0.0.0.0:8000", "PAZUANI_ACCOUNT_DB": "db.sqlite"})[:2],
            ("0.0.0.0", 8000),
        )
        for url in ("", "https://127.0.0.1:8000", "http://localhost:8000", "http://127.0.0.1",
                    "http://127.0.0.1:0", "http://127.0.0.1:8000/", "http://127.0.0.1:8000?",
                    "http://u@127.0.0.1:8000", " http://127.0.0.1:8000"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                parse_config({"PAZUANI_LISTEN_URL": url, "PAZUANI_ACCOUNT_DB": "db.sqlite"})
        for db in ("", ":memory:"):
            with self.subTest(db=db), self.assertRaises(ValueError):
                parse_config({"PAZUANI_LISTEN_URL": "http://127.0.0.1:8000", "PAZUANI_ACCOUNT_DB": db})


if __name__ == "__main__":
    unittest.main()
