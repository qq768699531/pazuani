import http.client
import hashlib
import json
import os
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing

import app


class LocalIdentityTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.temp.name, "identity.sqlite")
        self.start_server()

    def start_server(self, enabled=True):
        self.server = app.AccountServer(
            ("127.0.0.1", 0), self.db, local_identity_enabled=enabled
        )
        self.thread = threading.Thread(target=self.server.serve_forever)
        self.thread.start()

    def stop_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def tearDown(self):
        self.stop_server()
        self.temp.cleanup()

    def request(self, path, body, headers=None):
        connection = http.client.HTTPConnection(*self.server.server_address, timeout=5)
        request_headers = {"Content-Type": "application/json"}
        request_headers.update(headers or {})
        connection.request("POST", path, json.dumps(body), request_headers)
        response = connection.getresponse()
        result = response.status, json.loads(response.read())
        connection.close()
        return result

    def test_identity_survives_restart_and_requires_matching_claims(self):
        with self.assertLogs(level="INFO") as logs:
            status, identity = self.request("/local/identities", {"device_id": "device-for-test"})
            body = {"user_id": identity["user_id"], "device_id": "device-for-test"}
            headers = {"X-Local-Session": identity["local_token"]}
            self.assertEqual(self.request("/local/identities/verify", body, headers),
                             (200, {"valid": True}))
        self.assertEqual(status, 201)
        self.assertTrue(1 <= int(identity["user_id"]) <= 2147483647)
        self.assertNotIn(identity["local_token"], "".join(logs.output))
        self.assertNotIn("device-for-test", "".join(logs.output))
        self.stop_server()
        self.start_server()
        self.assertEqual(self.request("/local/identities/verify", body, headers),
                         (200, {"valid": True}))
        for changed_body, changed_headers in (
            ({**body, "device_id": "different"}, headers),
            ({**body, "user_id": "12345"}, headers),
            (body, {"X-Local-Session": "A" * 43}),
            (body, {}),
        ):
            self.assertEqual(self.request("/local/identities/verify", changed_body, changed_headers)[0],
                             401)
        with closing(sqlite3.connect(self.db)) as connection:
            row = connection.execute(
                "SELECT token_hash, device_hash FROM local_identities WHERE user_id = ?",
                (identity["user_id"],),
            ).fetchone()
        self.assertEqual(row[0], hashlib.sha256(identity["local_token"].encode()).digest())
        self.assertEqual(row[1], hashlib.sha256(b"device-for-test").digest())

    def test_isolation_validation_and_opt_in(self):
        first = self.request("/local/identities", {"device_id": "same-device"})[1]
        second = self.request("/local/identities", {"device_id": "same-device"})[1]
        self.assertNotEqual(first["user_id"], second["user_id"])
        self.assertNotEqual(first["local_token"], second["local_token"])
        for device_id in ("", "x" * 257, None, "\n"):
            self.assertEqual(self.request("/local/identities", {"device_id": device_id})[0], 400)
        self.assertEqual(self.request("/local/identities",
                                      {"device_id": "device", "user_id": "12345"})[0], 400)
        self.assertEqual(self.request("/local/identities", {"device_id": "device"},
                                      {"Origin": "https://example.test"})[0], 403)
        self.assertEqual(self.request("/local/identities", {"device_id": "device"},
                                      {"Host": "example.test:1234"})[0], 400)
        with self.assertRaises(ValueError):
            app.AccountServer(("0.0.0.0", 0), self.db, local_identity_enabled=True)
        self.stop_server()
        self.start_server(enabled=False)
        self.assertEqual(self.request("/local/identities", {"device_id": "device"})[0], 404)


if __name__ == "__main__":
    unittest.main()
