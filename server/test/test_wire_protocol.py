import base64
import hashlib
import hmac
import http.client
import io
import json
import os
import socket
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from email.message import Message
from types import SimpleNamespace
from urllib.parse import urlencode
from unittest import mock

import app
import character_inventory
import mail
import recovery
import restaurant
import service
import save_storage
import wire_protocol


class WireProtocolTest(unittest.TestCase):
    def test_rejected_request_consumes_bounded_body(self):
        with tempfile.TemporaryDirectory() as directory:
            with mock.patch.object(app, "original_test_address", return_value=True):
                disabled = app.AccountServer(("127.0.0.1", 0), os.path.join(directory, "disabled.sqlite"))
                enabled = app.AccountServer(
                    ("127.0.0.1", 0), os.path.join(directory, "enabled.sqlite"),
                    original_config=(b"cipher", b"signature", 63000), original_test_enabled=True)
            servers = (disabled, enabled)
            threads = [threading.Thread(target=server.serve_forever) for server in servers]
            for thread in threads:
                thread.start()
            try:
                for server, method, path, extra, status in (
                        (disabled, "POST", service.HOME_PARAM_PATH, "", b"404"),
                        (enabled, "POST", service.HOME_PARAM_PATH, "Origin: https://example.test\r\n", b"403"),
                        (disabled, "POST", "/not-a-route", "", b"404"),
                        (disabled, "POST", "/api/v1/battles", "", b"401"),
                        (disabled, "PUT", "/api/v1/team", "", b"401"),
                        (disabled, "DELETE", "/not-a-route", "", b"404")):
                    with socket.create_connection(server.server_address, timeout=5) as connection:
                        headers = (f"{method} {path} HTTP/1.1\r\n"
                                   f"Host: 127.0.0.1:{server.server_address[1]}\r\n"
                                   f"{extra}Content-Length: 4\r\n\r\n").encode("ascii")
                        connection.sendall(headers)
                        connection.settimeout(0.2)
                        with self.assertRaises(TimeoutError):
                            connection.recv(1)
                        connection.settimeout(5)
                        connection.sendall(b"data")
                        self.assertIn(b"HTTP/1.0 " + status, connection.recv(1024))
                with socket.create_connection(disabled.server_address, timeout=5) as connection:
                    connection.sendall(
                        (f"POST {service.HOME_PARAM_PATH} HTTP/1.1\r\n"
                         f"Host: 127.0.0.1:{disabled.server_address[1]}\r\n"
                         f"Content-Length: {app.MAX_BODY + 1}\r\n\r\n").encode("ascii"))
                    self.assertIn(b"HTTP/1.0 404", connection.recv(1024))
            finally:
                for server in servers:
                    server.shutdown()
                    server.server_close()
                for thread in threads:
                    thread.join()

    def test_cipher_known_vector(self):
        encrypted = wire_protocol.transform(b"Plaintext", b"Key")
        self.assertEqual(encrypted.hex(), "bbf316e8d940af0ad3")
        self.assertEqual(wire_protocol.transform(encrypted, b"Key"), b"Plaintext")
        with self.assertRaises(ValueError):
            wire_protocol.transform(b"data", b"")

    def test_signature_known_vector(self):
        result = wire_protocol.sign("what do ya want for nothing?", b"Jefe")
        self.assertEqual(base64.b64decode(result).hex(), "effcdf6ae5eb2fa2d27416d5f184df9c259a7c79")

    def test_response_layout_and_request_signature(self):
        cipher_key, signature_key = b"example-cipher", b"example-signature"
        header = '{"id":0,"statusCode":200,"bCompress":false}'
        body = '{"app_version":63000}'
        encoded = wire_protocol.encode_response(header, body, cipher_key, signature_key)
        decoded = wire_protocol.transform(base64.b64decode(encoded), cipher_key).decode("utf-8")
        signature, actual_header, actual_body = decoded.split("\n", 2)
        self.assertEqual((actual_header, actual_body), (header, body))
        self.assertEqual(signature, wire_protocol.sign(header + "\n" + body, signature_key))

        payload = '{"value":"中文"}'
        encrypted = base64.b64encode(wire_protocol.transform(payload.encode(), cipher_key)).decode("ascii")
        signature = wire_protocol.sign(payload, signature_key)
        self.assertEqual(wire_protocol.decode_request(encrypted, signature, cipher_key, signature_key), payload)
        with self.assertRaises(ValueError):
            wire_protocol.decode_request(encrypted, "invalid", cipher_key, signature_key)
        with self.assertRaises(ValueError):
            wire_protocol.decode_request("!", signature, cipher_key, signature_key)
        with self.assertRaises(ValueError):
            wire_protocol.encode_response("bad\nheader", body, cipher_key, signature_key)

    def test_original_config_requires_all_values_and_nonempty_keys(self):
        self.assertIsNone(service.load_config({}))
        with tempfile.TemporaryDirectory() as directory:
            cipher = os.path.join(directory, "cipher")
            signature = os.path.join(directory, "signature")
            with open(cipher, "wb") as file:
                file.write(b"cipher")
            with open(signature, "wb") as file:
                file.write(b"signature")
            settings = {
                "PAZUANI_ORIGINAL_CIPHER_KEY_FILE": cipher,
                "PAZUANI_ORIGINAL_SIGNATURE_KEY_FILE": signature,
                "PAZUANI_ORIGINAL_APP_VERSION": "63000",
            }
            self.assertEqual(service.load_config(settings), (b"cipher", b"signature", 63000))
            for name in settings:
                with self.assertRaises(ValueError):
                    service.load_config({**settings, name: ""})
            for value in ("0", "-1", "2147483648", "invalid"):
                with self.assertRaises(ValueError):
                    service.load_config({**settings, "PAZUANI_ORIGINAL_APP_VERSION": value})
            with open(cipher, "wb"):
                pass
            with self.assertRaises(ValueError):
                service.load_config(settings)

    def test_signed_form_requires_valid_data_and_signature(self):
        cipher_key, signature_key = b"example-cipher", b"example-signature"
        payload = '{"user_id":"1","device_id":"test","session_id":"session"}'
        encrypted = base64.b64encode(
            wire_protocol.transform(payload.encode("utf-8"), cipher_key)
        ).decode("ascii")
        signature = wire_protocol.sign(payload, signature_key)
        form = urlencode({"data": encrypted, "signature": signature}).encode("ascii")
        self.assertEqual(wire_protocol.decode_signed_form(form, cipher_key, signature_key),
                         json.loads(payload))
        for invalid in (
            urlencode({"data": encrypted, "signature": "bad"}).encode("ascii"),
            urlencode({"data": encrypted}).encode("ascii"),
            urlencode([("data", encrypted), ("data", encrypted)]).encode("ascii"),
            form + b"&extra=1",
            b"data=%ff&signature=value",
        ):
            with self.assertRaises(ValueError):
                wire_protocol.decode_signed_form(invalid, cipher_key, signature_key)

    def test_original_version_http_envelope(self):
        with tempfile.TemporaryDirectory() as directory:
            config = (b"test-cipher", b"test-signature", 63000)
            server = app.AccountServer(("127.0.0.1", 0), os.path.join(directory, "db.sqlite"),
                                       original_config=config)
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                listen_address = server.server_address
                server.original_test_enabled = True
                connection = http.client.HTTPConnection(*listen_address, timeout=5)
                connection.request("GET", "/news?id=17&device_os=android&ver_code=v63000")
                response = connection.getresponse()
                self.assertEqual(response.status, 200)
                self.assertIn("ローカル実装".encode(), response.read())
                self.assertEqual(response.getheader("Content-Type"), "text/html; charset=utf-8")
                connection.close()
                for headers, expected in (({"Origin": "https://example.test"}, 403),
                                          ({"Host": "example.test"}, 400)):
                    connection = http.client.HTTPConnection(*listen_address, timeout=5)
                    connection.request("GET", "/news", headers=headers)
                    response = connection.getresponse()
                    self.assertEqual(response.status, expected)
                    response.read()
                    connection.close()
                server.original_test_enabled = False
                connection = http.client.HTTPConnection(*listen_address, timeout=5)
                connection.request("GET", "/news")
                response = connection.getresponse()
                self.assertEqual(response.status, 404)
                response.read()
                connection.close()
                connection = http.client.HTTPConnection(*server.server_address, timeout=5)
                connection.request("GET", service.VERSION_PATH)
                response = connection.getresponse()
                self.assertEqual(response.status, 200)
                encrypted = base64.b64decode(response.read(), validate=True)
                connection.close()

                plaintext = wire_protocol.transform(encrypted, config[0]).decode("utf-8")
                signature, header, body = plaintext.split("\n", 2)
                digest = hmac.new(config[1], (header + "\n" + body).encode(), hashlib.sha1).digest()
                self.assertEqual(signature, base64.b64encode(digest).decode())
                self.assertEqual(json.loads(header),
                                 {"id": 0, "statusCode": 200, "description": "", "bCompress": False})
                self.assertEqual(json.loads(body), {"app_version": 63000})

                connection = http.client.HTTPConnection(*server.server_address, timeout=5)
                connection.request("POST", service.VERSION_PATH)
                self.assertEqual(connection.getresponse().status, 404)
                connection.close()

                server.original_config = None
                connection = http.client.HTTPConnection(*server.server_address, timeout=5)
                connection.request("GET", service.VERSION_PATH)
                self.assertEqual(connection.getresponse().status, 503)
                connection.close()
            finally:
                server.shutdown()
                server.server_close()
                thread.join()

    def test_request_log_hides_queries_and_identifies_unmatched_requests(self):
        with tempfile.TemporaryDirectory() as directory:
            server = app.AccountServer(("127.0.0.1", 0), os.path.join(directory, "db.sqlite"))
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                with self.assertLogs(level="INFO") as logs:
                    for path in (service.VERSION_PATH + "?secret-query",
                                 "/unknown-path?private-query"):
                        connection = http.client.HTTPConnection(*server.server_address, timeout=5)
                        connection.request("GET", path)
                        response = connection.getresponse()
                        response.read()
                        connection.close()
                self.assertIn('method=GET path="' + service.VERSION_PATH
                              + '" status=404 handler=unmatched', logs.output[0])
                self.assertIn('method=GET path="<redacted>" status=404 handler=unmatched',
                              logs.output[1])
                self.assertNotIn("secret-query", logs.output[0])
                self.assertNotIn("private-query", logs.output[1])
                with self.assertLogs(level="INFO") as logs:
                    connection = http.client.HTTPConnection(*server.server_address, timeout=5)
                    target = "/" + "a" * 2100 + "?value=complete"
                    connection.request("CUSTOM", target)
                    response = connection.getresponse()
                    self.assertEqual(response.status, 501)
                    response.read()
                    connection.close()
                self.assertIn('method=CUSTOM path="<redacted>" status=501 handler=unmatched',
                              logs.output[0])
                with self.assertLogs(level="INFO") as logs:
                    with socket.create_connection(server.server_address, timeout=5) as connection:
                        connection.sendall(b"GET / HTTP/9.9\r\n\r\n")
                        self.assertTrue(connection.recv(4096))
                self.assertIn('status=505 handler=unmatched', logs.output[0])
            finally:
                server.shutdown()
                server.server_close()
                thread.join()

    def test_request_log_redacts_sensitive_targets_and_preserves_client_api_paths(self):
        handler = object.__new__(app.AccountHandler)
        handler.command = "GET"
        handler.path = "/line\nbreak?value=secret"
        with self.assertLogs(level="INFO") as logs:
            handler.log_request(404)
        self.assertIn('path="<redacted>" status=404 handler=unmatched', logs.output[0])
        self.assertNotIn("secret", logs.output[0])
        handler.command = "POST"
        handler.path = "/~app03/v63000/request_mypage_stage.php?token=secret"
        with self.assertLogs(level="INFO") as logs:
            handler.log_request(404)
        self.assertRegex(logs.output[0], r"time=\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00")
        self.assertIn('method=POST path="/~app03/v63000/request_mypage_stage.php" '
                      'status=404 handler=unmatched', logs.output[0])
        self.assertNotIn("secret", logs.output[0])
        handler.request_handler = "original_test"
        with self.assertLogs(level="INFO") as logs:
            handler.log_request(404)
        self.assertIn("status=404 handler=original_test", logs.output[0])
        handler.path = "/api/v1/battles/" + "a" * 32 + "/result"
        with self.assertLogs(level="INFO") as logs:
            handler.log_request(200)
        self.assertIn('path="/api/v1/battles/<id>/result"', logs.output[0])
        self.assertNotIn("a" * 32, logs.output[0])

    def test_handler_log_distinguishes_unmatched_from_business_404(self):
        handler = object.__new__(app.AccountHandler)
        handler.command = "POST"
        handler.receive_body = mock.Mock()
        handler.original_test_post = mock.Mock()
        handler.respond = mock.Mock()
        handler.request_handler = "unmatched"
        handler.path = "/~app03/v63000/request_mypage_stage.php"
        app.AccountHandler.do_POST(handler)
        handler.respond.assert_called_once_with(404, {"error": "not found"})
        with self.assertLogs(level="INFO") as logs:
            handler.log_request(404)
        self.assertIn("status=404 handler=unmatched", logs.output[0])
        handler.path = service.GACHA_PARAM_PATH
        app.AccountHandler.do_POST(handler)
        handler.original_test_post.assert_called_once_with()
        with self.assertLogs(level="INFO") as logs:
            handler.log_request(404)
        self.assertIn("status=404 handler=original_test", logs.output[0])

    def test_local_character_collection_signed_request(self):
        config = (b"example-cipher", b"example-signature", 63000)
        with tempfile.TemporaryDirectory() as directory:
            db = os.path.join(directory, "collection.sqlite")
            save_storage.initialize(db)
            character_inventory.initialize(db)
            service.test_save_request(db, service.SAVE_CREATE_PATH,
                                      {"user_id": "1", "character_id": 7, "inviteCode": ""})
            character = {"char_id": 7, "serial_no": 0, "lv": 1, "exp": 0,
                         "param": {"em_id": 7, "model_id": 7, "em_name": "Local test"}}
            character_inventory.bootstrap_test_character(db, "1", character)

            def request(payload, signature_override=None, inventory_enabled=True, full_test_user=None,
                        path=service.CHARACTER_COLLECTION_PATH):
                plaintext = json.dumps(payload, separators=(",", ":"))
                encoded = base64.b64encode(
                    wire_protocol.transform(plaintext.encode(), config[0])).decode()
                signature = wire_protocol.sign(plaintext, config[1])
                body = urlencode({"data": encoded, "signature": signature_override or signature}).encode()
                handler = object.__new__(app.AccountHandler)
                handler.path = path
                handler.headers = Message()
                handler.headers["Content-Length"] = str(len(body))
                handler.headers["Content-Type"] = "application/x-www-form-urlencoded"
                handler.rfile = io.BytesIO(body)
                handler.wfile = io.BytesIO()
                handler.server = SimpleNamespace(
                    db=db, original_config=config, character_inventory_test=inventory_enabled,
                    character_catalog={
                        9: {"id": 9, "name": "Local", "model_id": 9, "rarity": 0}
                    }, character_test_defaults=True, collection_full_test_user=full_test_user)
                handler.original_test_available = mock.Mock(return_value=True)
                handler.send_response = mock.Mock()
                handler.send_header = mock.Mock()
                handler.end_headers = mock.Mock()
                handler.respond = mock.Mock()
                app.AccountHandler.do_POST(handler)
                return handler

            claim = {"user_id": "1", "session_id": "session", "device_id": "device"}
            handler = request(claim)
            self.assertEqual(handler.request_handler, "original_test")
            handler.send_response.assert_called_once_with(200)
            plaintext = wire_protocol.transform(base64.b64decode(handler.wfile.getvalue()), config[0]).decode()
            signature, header, body = plaintext.split("\n", 2)
            self.assertEqual(signature, wire_protocol.sign(header + "\n" + body, config[1]))
            entries = json.loads(body)["chara_array"]
            self.assertEqual(entries[0], {
                "param": character["param"], "collection_no": 7,
                "got_flag": True, "find_flag": True,
            })
            self.assertFalse(entries[1]["got_flag"])
            full = request(claim, full_test_user="1")
            full_text = wire_protocol.transform(base64.b64decode(full.wfile.getvalue()), config[0]).decode()
            full_entries = json.loads(full_text.split("\n", 2)[2])["chara_array"]
            self.assertTrue(all(entry["got_flag"] and entry["find_flag"] for entry in full_entries))
            other = request(claim, full_test_user="other")
            other_text = wire_protocol.transform(base64.b64decode(other.wfile.getvalue()), config[0]).decode()
            self.assertFalse(json.loads(other_text.split("\n", 2)[2])["chara_array"][1]["got_flag"])
            full_detail = request({**claim, "em_id": 9}, full_test_user="1",
                                  path=service.CHARACTER_STATUS_PATH)
            full_detail.send_response.assert_called_once_with(200)
            other_detail = request({**claim, "em_id": 9}, full_test_user="other",
                                   path=service.CHARACTER_STATUS_PATH)
            other_detail.respond.assert_called_once_with(404, {"error": "character detail unavailable"})
            self.assertEqual(len(character_inventory.stock(db, "1")["stock_array"]), 1)
            request(claim, signature_override="bad").respond.assert_called_once_with(
                400, {"error": "invalid request"})
            request({**claim, "user_id": "missing"}).respond.assert_called_once_with(
                409, {"error": "save unavailable"})
            request(claim, inventory_enabled=False).respond.assert_called_once_with(
                503, {"error": "character inventory test not enabled"})

    def test_request_log_identifies_resource_handler(self):
        handler = object.__new__(app.AccountHandler)
        handler.command = "GET"
        handler.path = "/~app03/AssetBundles/v63000/Android/UI/a.assetbundle?token=secret"
        handler.server = mock.Mock()
        handler.server.resource_catalog.files = {handler.path.partition("?")[0]: "local"}
        handler.server.resource_catalog.manifests = {}
        handler.server.diagnostic_stream = None
        with self.assertLogs(level="INFO") as logs:
            handler.log_request(200)
        self.assertIn('path="/~app03/AssetBundles/<resource>" status=200 handler=resource',
                      logs.output[0])
        self.assertNotIn("secret", logs.output[0])

    def test_complete_diagnostics_are_separate_from_safe_access_log(self):
        handler = object.__new__(app.AccountHandler)
        handler.command = "POST"
        handler.path = service.GACHA_PARAM_PATH + "?example=value"
        handler.request_handler = "original_test"
        handler.headers = mock.Mock()
        handler.headers.raw_items.return_value = [("Authorization", "example-credential")]
        handler.request_body = b'{"example":"body"}'
        handler.diagnostic_payload = {"example": "decoded"}
        handler.server = mock.Mock()
        handler.server.diagnostic_stream = io.StringIO()
        handler.server.diagnostic_lock = threading.Lock()
        with self.assertLogs(level="INFO") as logs:
            handler.log_request(200)
        self.assertNotIn("example", logs.output[0])
        record = json.loads(handler.server.diagnostic_stream.getvalue())
        self.assertEqual(record["target"], handler.path)
        self.assertEqual(record["headers"], [["Authorization", "example-credential"]])
        self.assertEqual(record["body"], '{"example":"body"}')
        self.assertEqual(record["decoded_payload"], {"example": "decoded"})

    def test_complete_diagnostics_require_local_mode_and_external_file(self):
        with mock.patch.dict(os.environ, {"PAZUANI_LOCAL_DIAGNOSTIC_LOG": "relative.log"}):
            with self.assertRaises(ValueError):
                app.AccountServer(("127.0.0.1", 0), "unused.sqlite")
        with mock.patch.dict(os.environ, {"PAZUANI_LOCAL_DIAGNOSTIC_LOG": app.__file__}):
            with mock.patch.object(app, "original_test_address", return_value=True):
                with self.assertRaises(ValueError):
                    app.AccountServer(("127.0.0.1", 0), "unused.sqlite",
                                      original_test_enabled=True)

    def test_diagnostics_are_opt_in_and_isolated_from_access_log(self):
        with tempfile.TemporaryDirectory() as directory:
            diagnostic = os.path.join(directory, "requests.jsonl")
            with open(diagnostic, "w", encoding="utf-8"):
                pass
            db = os.path.join(directory, "db.sqlite")
            with mock.patch.dict(os.environ, {}, clear=True):
                server = app.AccountServer(("127.0.0.1", 0), db)
                self.assertIsNone(server.diagnostic_stream)
                server.server_close()
            with mock.patch.dict(os.environ, {"PAZUANI_LOCAL_DIAGNOSTIC_LOG": diagnostic}, clear=True):
                with mock.patch.object(app, "original_test_address", return_value=True):
                    server = app.AccountServer(("127.0.0.1", 0), db, original_test_enabled=True)
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                with self.assertLogs(level="INFO") as logs:
                    connection = http.client.HTTPConnection(*server.server_address, timeout=5)
                    connection.request("POST", "/unknown?secret=query", body=b"secret-body",
                                       headers={"Authorization": "example-credential"})
                    response = connection.getresponse()
                    self.assertEqual(response.status, 404)
                    response.read()
                    connection.close()
                self.assertNotIn("secret", logs.output[0])
                self.assertNotIn("credential", logs.output[0])
                with open(diagnostic, encoding="utf-8") as file:
                    record = json.loads(file.readline())
                self.assertEqual(record["target"], "/unknown?secret=query")
                self.assertIn(["Authorization", "example-credential"], record["headers"])
                self.assertEqual(base64.b64decode(record["body_base64"]), b"secret-body")
            finally:
                server.shutdown()
                server.server_close()
                thread.join()
            self.assertTrue(server.diagnostic_stream.closed)

    def test_diagnostics_reject_nonlocal_or_repository_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            diagnostic = os.path.join(directory, "requests.jsonl")
            with open(diagnostic, "w", encoding="utf-8"):
                pass
            for value, local in ((diagnostic, False), ("relative.log", True), (app.__file__, True)):
                with self.subTest(value=value, local=local):
                    with mock.patch.dict(os.environ, {"PAZUANI_LOCAL_DIAGNOSTIC_LOG": value}, clear=True):
                        with mock.patch.object(app, "original_test_address", return_value=True):
                            with self.assertRaises(ValueError):
                                app.AccountServer(("127.0.0.1", 0), os.path.join(directory, "db.sqlite"),
                                                  original_test_enabled=local)

    def test_diagnostics_allow_runtime_beside_deployed_server(self):
        with tempfile.TemporaryDirectory() as directory:
            source = os.path.join(directory, "server", "account_service", "app.py")
            diagnostic = os.path.join(directory, "requests.jsonl")
            with open(diagnostic, "w", encoding="utf-8"):
                pass
            with (mock.patch.object(app, "__file__", source),
                  mock.patch.object(app, "original_test_address", return_value=True),
                  mock.patch.dict(os.environ, {"PAZUANI_LOCAL_DIAGNOSTIC_LOG": diagnostic}, clear=True)):
                server = app.AccountServer(("127.0.0.1", 0), os.path.join(directory, "db.sqlite"),
                                           original_test_enabled=True)
                server.server_close()
            self.assertTrue(server.diagnostic_stream.closed)

    def test_unknown_routes_are_not_found(self):
        config = (b"test-cipher", b"test-signature", 63000)
        path = "/~app03/v63000/request_CharaParameter.php"
        with tempfile.TemporaryDirectory() as directory:
            db = os.path.join(directory, "db.sqlite")
            with mock.patch.object(app, "original_test_address", return_value=True):
                server = app.AccountServer(("127.0.0.1", 0), db, original_config=config,
                                           original_test_enabled=True)
            thread = threading.Thread(target=server.serve_forever)
            thread.start()

            def request(method, route, headers=None):
                connection = http.client.HTTPConnection(*server.server_address, timeout=5)
                connection.request(method, route, headers=headers or {})
                response = connection.getresponse()
                result = response.status, json.loads(response.read())
                connection.close()
                return result

            try:
                for method in ("GET", "POST"):
                    self.assertEqual(request(method, path),
                                     (404, {"error": "not found"}))
                self.assertEqual(request("POST", "/~app03/v63000/not_declared.php")[0], 404)
                server.original_test_enabled = False
                self.assertEqual(request("POST", path)[0], 404)
            finally:
                server.shutdown()
                server.server_close()
                thread.join()

    def test_character_catalog_rejects_invalid_entries(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "characters.json")
            valid = {"id": 32000, "name": "Synthetic", "model_id": 42, "rarity": 1}
            for data in ([valid, valid], [{**valid, "model_id": True}],
                         [{**valid, "name": None}], [{"id": 32000}], {}):
                with open(path, "w", encoding="utf-8") as file:
                    json.dump(data, file)
                with self.assertRaises(ValueError):
                    service.load_character_catalog(path)

    def test_original_test_saves_require_explicit_loopback_mode(self):
        config = (b"test-cipher", b"test-signature", 63000)
        with tempfile.TemporaryDirectory() as directory:
            db = os.path.join(directory, "db.sqlite")
            for address in (("0.0.0.0", 53164), ("127.0.0.1", 0), ("127.0.0.1", 53166)):
                with self.assertRaises(ValueError):
                    app.AccountServer(address, db, original_config=config, original_test_enabled=True)
            with self.assertRaises(ValueError):
                app.AccountServer(("127.0.0.1", 0), db, character_test_defaults=True)
            with self.assertRaises(ValueError):
                app.AccountServer(("127.0.0.1", 0), db, restaurant_test_defaults=True)
            with self.assertRaises(ValueError):
                app.AccountServer(("127.0.0.1", 0), db, character_inventory_test=True)
            with self.assertRaises(ValueError):
                app.AccountServer(("127.0.0.1", 0), db, recovery_rules=recovery.Rules(3, 10, 2, 20))
            self.assertTrue(app.original_test_address(("127.0.0.1", 53164)))
            self.assertTrue(app.original_test_address(("127.0.0.1", 53165)))
            with mock.patch.object(app, "original_test_address", return_value=True):
                server = app.AccountServer(("127.0.0.1", 0), db, original_config=config,
                                           original_test_enabled=True)
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            listen_address = server.server_address

            def request(path, data, headers=None, signed=True):
                payload = json.dumps(data, separators=(",", ":"))
                encrypted = base64.b64encode(
                    wire_protocol.transform(payload.encode(), config[0])
                ).decode("ascii")
                signature = wire_protocol.sign(payload, config[1]) if signed else "invalid"
                body = urlencode({"data": encrypted, "signature": signature})
                request_headers = {"Content-Type": "application/x-www-form-urlencoded"}
                request_headers.update(headers or {})
                connection = http.client.HTTPConnection(*listen_address, timeout=5)
                connection.request("POST", path, body, request_headers)
                response = connection.getresponse()
                status, content = response.status, response.read()
                connection.close()
                if status != 200:
                    return status, json.loads(content)
                plaintext = wire_protocol.transform(base64.b64decode(content), config[0]).decode()
                actual_signature, header, result = plaintext.split("\n", 2)
                self.assertEqual(actual_signature, wire_protocol.sign(header + "\n" + result, config[1]))
                self.assertEqual(json.loads(header)["id"], 0)
                return status, json.loads(result) if result else ""

            try:
                connection = http.client.HTTPConnection(*server.server_address, timeout=5)
                connection.request("GET", service.TEMPORARY_CREDENTIAL_PATH)
                response = connection.getresponse()
                self.assertEqual(response.status, 200)
                plaintext = wire_protocol.transform(
                    base64.b64decode(response.read(), validate=True), config[0]
                ).decode()
                signature, header, body = plaintext.split("\n", 2)
                self.assertEqual(signature, wire_protocol.sign(header + "\n" + body, config[1]))
                self.assertEqual(json.loads(body), {
                    "session_id": "pazuani-local-session-1", "oauth_token": ""
                })
                connection.close()
                connection = http.client.HTTPConnection(*server.server_address, timeout=5)
                connection.request("GET", "/local/test-session")
                response = connection.getresponse()
                self.assertEqual(response.status, 200)
                session = json.loads(response.read())
                connection.close()
                self.assertEqual(session, {"user_id": "1", "session_id": "pazuani-local-session-1"})
                claim = {**session, "device_id": "test"}
                token_request = {**claim, "verifier": ""}
                self.assertEqual(request(service.TOKEN_CREDENTIAL_PATH, token_request),
                                 (200, {"session_id": "pazuani-local-session-1"}))
                self.assertEqual(request(service.TOKEN_CREDENTIAL_PATH,
                                         {**claim, "verifier": None})[0], 400)
                self.assertEqual(request(service.TOKEN_CREDENTIAL_PATH,
                                         token_request, signed=False)[0], 400)
                self.assertEqual(request(service.ROOT_FLAG_UPDATE_PATH, claim), (200, {}))
                self.assertEqual(request(service.ROOT_FLAG_UPDATE_PATH,
                                         claim, signed=False)[0], 400)
                self.assertEqual(request(service.ASSET_UPDATE_PATH, claim),
                                 (200, {"val01": 0, "val02": 0}))
                self.assertEqual(request(service.ASSET_UPDATE_PATH,
                                         claim, signed=False)[0], 400)
                self.assertEqual(request(service.ASSET_UPDATE_PATH, claim,
                                         {"Origin": "https://example.test"})[0], 403)
                finish_update = {**claim, "ver_code": "63000",
                                 "val00": 0, "val01": 1, "val02": 0, "val03": 2}
                self.assertEqual(request(service.FINISH_ASSET_UPDATE_PATH, finish_update),
                                 (200, ""))
                self.assertEqual(request(service.FINISH_ASSET_UPDATE_PATH, finish_update),
                                 (200, ""))
                for field in ("session_id", "user_id", "device_id", "ver_code",
                              "val00", "val01", "val02", "val03"):
                    self.assertEqual(request(service.FINISH_ASSET_UPDATE_PATH,
                                             {**finish_update, field: None})[0], 400)
                for value in (True, 2 ** 31, -(2 ** 31) - 1):
                    self.assertEqual(request(service.FINISH_ASSET_UPDATE_PATH,
                                             {**finish_update, "val00": value})[0], 400)
                self.assertEqual(request(service.FINISH_ASSET_UPDATE_PATH,
                                         finish_update, signed=False)[0], 400)
                self.assertEqual(request(service.FINISH_ASSET_UPDATE_PATH, finish_update,
                                         {"Origin": "https://example.test"})[0], 403)
                self.assertEqual(request(service.TUTORIAL_PROGRESS_PATH, claim),
                                 (200, {"progress": 0, "new_tutorial": False}))
                self.assertEqual(request(service.TUTORIAL_PROGRESS_PATH,
                                         {**claim, "user_id": None})[0], 400)
                self.assertEqual(request(service.TUTORIAL_PROGRESS_PATH,
                                         claim, signed=False)[0], 400)
                self.assertEqual(request(service.TUTORIAL_PROGRESS_PATH, claim,
                                         {"Origin": "https://example.test"})[0], 403)
                self.assertEqual(request(service.UPDATE_DISPLAY_NAME_PATH, claim),
                                 (200, ""))
                self.assertEqual(request(service.UPDATE_DISPLAY_NAME_PATH,
                                         {**claim, "device_id": None})[0], 400)
                self.assertEqual(request(service.UPDATE_DISPLAY_NAME_PATH,
                                         claim, signed=False)[0], 400)
                self.assertEqual(request(service.UPDATE_DISPLAY_NAME_PATH, claim,
                                         {"Origin": "https://example.test"})[0], 403)
                self.assertEqual(request(service.ACCOUNT_DELETE_CHECK_PATH, claim),
                                 (200, {"isAccountDelete": False}))
                self.assertEqual(request(service.ACCOUNT_DELETE_CHECK_PATH,
                                         {**claim, "session_id": None})[0], 400)
                self.assertEqual(request(service.ACCOUNT_DELETE_CHECK_PATH,
                                         claim, signed=False)[0], 400)
                self.assertEqual(request(service.ACCOUNT_DELETE_CHECK_PATH, claim,
                                         {"Origin": "https://example.test"})[0], 403)
                title = {**claim, "vc": "63000"}
                self.assertEqual(request(service.TITLE_PARAM_PATH, title),
                                 (200, {"br": 0, "title_bg_name": ""}))
                self.assertEqual(request(service.TITLE_PARAM_PATH, claim)[0], 400)
                self.assertEqual(request(service.TITLE_PARAM_PATH, title,
                                         signed=False)[0], 400)
                self.assertEqual(request(service.TITLE_PARAM_PATH, title,
                                         {"Origin": "https://example.test"})[0], 403)
                server.server_address = ("127.0.0.1", 53165)
                try:
                    self.assertEqual(request(service.ASSET_UPDATE_PATH, claim,
                                             {"Host": "127.0.0.1:53164"}),
                                     (200, {"val01": 0, "val02": 0}))
                    self.assertEqual(request(service.ASSET_UPDATE_PATH, claim,
                                             {"Host": "example.test:53164"})[0], 400)
                    self.assertEqual(request(service.ASSET_UPDATE_PATH, claim,
                                             {"Host": "127.0.0.1:53164",
                                              "Origin": "https://example.test"})[0], 403)
                finally:
                    server.server_address = listen_address
                self.assertEqual(request(service.TOKEN_CREDENTIAL_PATH, token_request,
                                         {"Origin": "https://example.test"})[0], 403)
                self.assertEqual(request(service.SAVE_CHECK_PATH, claim),
                                 (200, {"result": 0}))
                battle = {**claim, "cam_mode": False}
                composition = {**claim, "help": 0, "discovery": 0, "big_boss": False}
                battle_path = "/~app03/v63000/request_new_tutorial.php"
                init_path = "/~app03/v63000/request_init_savedata.php"
                init = {"user_id": "1", "device_id": "test"}
                self.assertEqual(request(init_path, init)[0], 409)
                self.assertEqual(request(init_path, init, signed=False)[0], 400)
                self.assertEqual(request(init_path, init,
                                         {"Origin": "https://example.test"})[0], 403)
                self.assertEqual(request(battle_path, battle)[0], 409)
                self.assertEqual(request(service.BATTLE_COMPO_PATH, composition)[0], 409)
                self.assertEqual(request(service.USER_ITEM_PATH, claim)[0], 409)
                self.assertEqual(request(service.CHARACTER_COUNT_PATH, claim)[0], 409)
                self.assertEqual(request(service.HOME_PARAM_PATH, {**claim, "vc": "63000"})[0],
                                 409)
                item_param = {**claim, "itm_id": 22}
                self.assertEqual(request(service.ITEM_PARAM_PATH, item_param)[0], 409)
                self.assertEqual(request(service.MAIL_NUM_PATH, claim)[0], 409)
                self.assertEqual(request(service.MAIL_LIST_PATH, {**claim, "page": 1})[0], 409)
                self.assertEqual(request(service.MAIL_OPEN_PATH, {**claim, "uid": "a"})[0], 409)
                self.assertEqual(request(service.MAIL_ALL_OPEN_PATH, claim)[0], 409)
                self.assertEqual(request(service.OPTION_GET_PATH,
                                         {**claim, "get_user_id": -1})[0], 409)
                self.assertEqual(request(service.REMOTE_SET_PATH, claim)[0], 409)
                self.assertEqual(request(service.USE_BP_PATH, claim)[0], 409)
                boss_result = {**claim, "damage": 100, "medal_boost_rate": 1.0}
                self.assertEqual(request(service.BIG_BOSS_RESULT_PATH, boss_result)[0], 409)
                mission = {**claim, "max_chain_num": 3, "sp_attack_num": 1,
                           "enemy_dead_num": 1, "delete_block_fire_num": 2,
                           "delete_block_ice_num": 0, "delete_block_storm_num": 0,
                           "delete_block_holy_num": 0, "delete_block_magic_num": 1,
                           "delete_block_life_num": 0, "defeat_enemy_array": [123, 1]}
                self.assertEqual(request(service.MISSION_BATTLE_PATH, mission)[0], 409)
                self.assertEqual(request(service.TUTORIAL_CLEAR_PATH, claim)[0], 409)
                self.assertEqual(request(service.TUTORIAL_PROGRESS_UPDATE_PATH,
                                         {**claim, "progress": 1})[0], 409)
                self.assertEqual(request(service.TUTORIAL_TOPICS_UPDATE_PATH,
                                         {**claim, "saw_tutorial_topics": 1})[0], 409)
                self.assertEqual(request(service.TUTORIAL_CLEAR_PATH,
                                         {**claim, "session_id": None})[0], 400)
                self.assertEqual(request(service.TUTORIAL_CLEAR_PATH, claim,
                                         signed=False)[0], 400)
                self.assertEqual(request(service.TUTORIAL_CLEAR_PATH, claim,
                                         {"Origin": "https://example.test"})[0], 403)
                home_path = "/~app03/v63000/request_mypage.php"
                friends_path = "/~app03/v63000/request_my_friend_data.php"
                equip_path = "/~app03/v63000/request_equip_data.php"
                boost_path = "/~app03/v63000/request_chara_boost_data.php"
                level_path = "/~app03/v63000/request_lvup_param.php"
                story_path = "/~app03/v63000/request_adv_part_data.php"
                story = {**claim, "adv_part_id": 1, "area_id": -1}
                present = {**claim, "adv_part_id": 1, "event_type": 1}
                play_flag = {**claim, "adv_part_id": 1, "event_type": 1}
                character_list = {**claim, "chara_id_list": "[32000]"}
                self.assertEqual(request(service.CHARACTER_LIST_PATH, character_list)[0], 409)
                self.assertEqual(request(service.ADV_PRESENT_LIST_PATH, present)[0], 409)
                self.assertEqual(request(service.ADV_PLAY_FLAG_PATH, play_flag)[0], 409)
                self.assertEqual(request(home_path, claim)[0], 409)
                self.assertEqual(request(friends_path, claim)[0], 409)
                self.assertEqual(request(equip_path, claim)[0], 409)
                self.assertEqual(request(boost_path, claim)[0], 409)
                self.assertEqual(request(level_path, claim)[0], 409)
                self.assertEqual(request(story_path, story)[0], 409)
                self.assertEqual(request(home_path, claim, signed=False)[0], 400)
                self.assertEqual(request(home_path, claim,
                                         {"Origin": "https://example.test"})[0], 403)
                self.assertEqual(request(battle_path, battle, signed=False)[0], 400)
                self.assertEqual(request(battle_path, battle,
                                         {"Origin": "https://example.test"})[0], 403)
                create = {**claim, "character_id": 123, "inviteCode": ""}
                self.assertEqual(request(service.SAVE_CREATE_PATH, create), (200, {}))
                self.assertEqual(request(service.CHARACTER_COUNT_PATH, claim), (200, {"num": 1}))
                self.assertEqual(request(service.CHARACTER_COUNT_PATH,
                                         {**claim, "user_id": "2"})[0], 409)
                self.assertEqual(request(service.CHARACTER_COUNT_PATH,
                                         {**claim, "device_id": None})[0], 400)
                self.assertEqual(request(service.CHARACTER_COUNT_PATH, claim, signed=False)[0], 400)
                self.assertEqual(request(service.CHARACTER_COUNT_PATH, claim,
                                         {"Origin": "https://example.test"})[0], 403)
                home_menu = {**claim, "vc": "63000"}
                self.assertEqual(request(service.HOME_PARAM_PATH, home_menu)[0], 503)
                self.assertEqual(request(service.HOME_PARAM_PATH, claim)[0], 400)
                self.assertEqual(request(service.HOME_PARAM_PATH,
                                         {**home_menu, "user_id": "2"})[0], 409)
                self.assertEqual(request(service.HOME_PARAM_PATH, home_menu, signed=False)[0], 400)
                self.assertEqual(request(service.HOME_PARAM_PATH, home_menu,
                                         {"Origin": "https://example.test"})[0], 403)
                server.character_catalog = {
                    123: {"id": 123, "name": "Synthetic", "model_id": 42, "rarity": 1}}
                with self.assertLogs(level="WARNING"):
                    status, menu = request(service.HOME_PARAM_PATH, home_menu)
                self.assertEqual(status, 200)
                self.assertEqual(menu["pp"], [{"iImageNo": 42, "iAttribute": 0}])
                self.assertEqual((menu["name"], menu["bgno"], menu["btn"], menu["dscr"]),
                                 ("Local test", 0, [], []))
                server.character_catalog = {}
                self.assertEqual(request(service.HOME_PARAM_PATH, home_menu)[0], 404)
                server.character_test_defaults = True
                with self.assertLogs(level="WARNING"):
                    self.assertEqual(request(service.HOME_PARAM_PATH, home_menu)[1]["pp"],
                                     [{"iImageNo": 1, "iAttribute": 0}])
                server.character_test_defaults = False
                server.character_catalog = None
                inventory_user = {**claim, "user_id": "inventory-test"}
                self.assertEqual(request(service.SAVE_CREATE_PATH,
                                         {**create, "user_id": "inventory-test"}), (200, {}))
                self.assertEqual(request(service.CHARACTER_STOCK_PATH, inventory_user)[0], 503)
                server.character_inventory_test = True
                self.assertEqual(request(service.CHARACTER_STOCK_PATH, inventory_user)[0], 503)
                server.character_catalog = {
                    123: {"id": 123, "name": "Synthetic", "model_id": 42, "rarity": 1}}
                with self.assertLogs(level="WARNING"):
                    stock = request(service.CHARACTER_STOCK_PATH, inventory_user)
                self.assertEqual(stock[0], 200)
                self.assertEqual((stock[1]["stock_array"][0]["char_id"],
                                  stock[1]["stock_array"][0]["param"]["model_id"]), (123, 42))
                first = stock[1]["stock_array"][0]
                second = {**first, "char_id": 124, "serial_no": 1,
                          "param": {**first["param"], "em_id": 124, "model_id": 77,
                                    "em_attribute": 2}}
                self.assertTrue(character_inventory.grant(db, "inventory-test", second))
                detail = {**inventory_user, "em_id": 123}
                status_path = "/~app03/v63000/request_chara_status.php"
                description_path = "/~app03/v63000/request_chara_description.php"
                self.assertEqual(request(status_path, detail)[0], 503)
                server.character_test_defaults = True
                code, status_data = request(status_path, detail)
                self.assertEqual(code, 200)
                self.assertEqual(set(status_data), {
                    "em_spat", "em_cnat", "em_cnat2", "em_cnat3", "em_cnat4",
                    "has_description",
                })
                self.assertIsInstance(status_data["em_spat"]["em_spatname"], str)
                code, description = request(description_path, detail)
                self.assertEqual(code, 200)
                self.assertEqual(description["name"], first["param"]["em_name"])
                self.assertTrue(description["description"])
                for path in (status_path, description_path):
                    self.assertEqual(request(path, {**detail, "em_id": True})[0], 400)
                    self.assertEqual(request(path, {**detail, "em_id": 42})[0], 404)
                    self.assertEqual(request(path, {**detail, "em_id": 999999})[0], 404)
                    self.assertEqual(request(path, detail, signed=False)[0], 400)
                    self.assertEqual(request(path, {**detail, "user_id": "missing"})[0], 409)
                server.character_test_defaults = False
                self.assertTrue(character_inventory.save_formation(
                    db, "inventory-test", 0, [{"tblId": 0, "slotList": [{"id": 124, "sn": 1}]}]))
                server.character_catalog = None
                with self.assertLogs(level="WARNING"):
                    self.assertEqual(request(service.CHARACTER_COUNT_PATH, inventory_user),
                                     (200, {"num": 2}))
                    my_stock = request(service.CHARACTER_MYPAGE_STOCK_PATH, inventory_user)
                    character_page = request(service.CHARACTER_PAGE_PATH, inventory_user)
                    equipment = request(service.EQUIP_DATA_PATH, inventory_user)
                    home_party = request(service.HOME_PARAM_PATH, {**inventory_user, "vc": "63000"})
                self.assertEqual(len(my_stock[1]["stockCharaList"]), 2)
                self.assertEqual(character_page, (200, {
                    "stockCharaList": my_stock[1]["stockCharaList"],
                    "synCamData": {"enableFlag": False, "rate": 1.0, "last_second": 0},
                    "awakeRaccoonDog": [], "ryo_cost_rate": 1.0, "ryo_lv_rate": 1.0,
                }))
                self.assertEqual(equipment[1]["equipData"]["tbl_list"][0]["charaList"], [second])
                self.assertEqual(home_party[1]["pp"], [{"iImageNo": 77, "iAttribute": 2}])
                self.assertEqual(request(service.CHARACTER_STOCK_PATH,
                                         {**inventory_user, "user_id": "missing"})[0], 409)
                formation = {**inventory_user, "equip_tbl_id": 1,
                             "tbl_id1_id0": 123, "tbl_id1_sn0": 0}
                with self.assertLogs(level="WARNING"):
                    self.assertEqual(request(service.EQUIP_SAVE_PATH, formation, signed=False)[0], 400)
                    self.assertEqual(request(service.EQUIP_SAVE_PATH,
                                             {**formation, "tbl_id1_sn0": 2})[0], 409)
                    self.assertEqual(request(service.EQUIP_SAVE_PATH,
                                             {**formation, "tbl_id1_sn0": True})[0], 400)
                    self.assertEqual(request(service.EQUIP_SAVE_PATH, formation), (200, ""))
                    self.assertEqual(request(service.HOME_PARAM_PATH,
                                             {**inventory_user, "vc": "63000"})[1]["pp"],
                                     [{"iImageNo": 42, "iAttribute": 0}])
                    self.assertEqual(request(service.BATTLE_COMPO_PATH,
                                             {**inventory_user, "help": 0,
                                              "discovery": 0, "big_boss": False})[1]
                                     ["equip_array"], [first] + [{"char_id": -1}] * 4)
                    self.assertEqual(request(service.EQUIP_SAVE_PATH,
                                             {**inventory_user, "tbl_id1_id0": -1,
                                              "tbl_id1_sn0": 0}), (200, ""))
                    self.assertEqual(request(service.BATTLE_COMPO_PATH,
                                             {**inventory_user, "help": 0,
                                              "discovery": 0, "big_boss": False})[0], 409)
                    self.assertEqual(request(service.EQUIP_SAVE_PATH,
                                             {**inventory_user, "tbl_id0_id0": 124,
                                              "tbl_id0_sn0": 1}), (200, ""))
                    self.assertEqual(request(service.EQUIP_DATA_PATH, inventory_user)[1]
                                     ["equipData"]["equip_tbl_id"], 1)
                self.assertEqual(request(service.GACHA_PARAM_PATH, inventory_user)[0], 503)
                server.character_test_defaults = True
                with self.assertLogs(level="WARNING"):
                    code, params = request(service.GACHA_PARAM_PATH, inventory_user)
                self.assertEqual(code, 200)
                self.assertEqual((params["friend"]["nowCost"], params["friend"]["numExec"]), (0, 1))
                self.assertEqual((params["gold"]["num"], params["gold"]["nowCost"]), (0, 1))
                self.assertIsNone(params["stepup"])
                self.assertIsNone(params["rare"])
                self.assertEqual(request(service.GACHA_PARAM_PATH, inventory_user, signed=False)[0], 400)
                draw = {**inventory_user, "gacha_id": 1, "use_item": 0, "num": 1, "app_time": -1}
                before = character_inventory.count(db, "inventory-test")
                for key, value in (("gacha_id", 2), ("use_item", 1), ("num", 2),
                                   ("num", True), ("app_time", 0), ("device_id", "")):
                    self.assertEqual(request(service.FRIEND_GACHA_PATH, {**draw, key: value})[0], 400)
                self.assertEqual(request(service.FRIEND_GACHA_PATH, draw, signed=False)[0], 400)
                self.assertEqual(character_inventory.count(db, "inventory-test"), before)
                self.assertEqual(request(service.FRIEND_GACHA_PATH,
                                         {**draw, "user_id": "missing"})[0], 409)
                with self.assertLogs(level="WARNING"):
                    code, result = request(service.FRIEND_GACHA_PATH, draw)
                self.assertEqual(code, 200)
                self.assertEqual(result["first_flag"], [0])
                self.assertEqual(result["chara_array"][0]["char_id"], 123)
                self.assertEqual(result["chara_array"][0]["param"]["model_id"], 42)
                self.assertEqual(character_inventory.count(db, "inventory-test"), {"num": 3})
                self.assertEqual(character_inventory.stock(db, "inventory-test")["stock_array"][1],
                                 result["chara_array"][0])
                server.character_test_defaults = False
                server.character_inventory_test = False
                recovery.initialize(db)
                server.recovery_rules = recovery.Rules(3, 10, 2, 20)
                self.assertTrue(save_storage.mark_tutorial_complete(db, "inventory-test"))
                save_storage.create_save(db, "other-recovery", 123)
                self.assertTrue(save_storage.mark_tutorial_complete(db, "other-recovery"))
                other_user = {**inventory_user, "user_id": "other-recovery"}
                with mock.patch.object(recovery.time, "time", return_value=100):
                    home = request(service.MY_PAGE_PATH, inventory_user)[1]
                    self.assertEqual((home["user_status"]["stamina"], home["user_status"]["bp"],
                                      home["user_status"]["bp_max"]), (3, 1, 2))
                    self.assertEqual((home["lv_status"]["pl_maxconsumption"],
                                      home["rec_stm_h"], home["rec_bp_h"]), (3, 360, 180))
                    self.assertEqual((home["user_status"]["stm_need_sec"],
                                      home["user_status"]["bp_need_sec"]), (10, 20))
                    recovery.update(db, "inventory-test", server.recovery_rules,
                                    resource="stamina", amount=2)
                    recovery.update(db, "inventory-test", server.recovery_rules,
                                    resource="bp", amount=1)
                with mock.patch.object(recovery.time, "time", return_value=115):
                    home = request(service.MY_PAGE_PATH, inventory_user)[1]
                    self.assertEqual((home["user_status"]["stamina"], home["user_status"]["bp"]),
                                     (2, 0))
                    self.assertEqual((home["user_status"]["stm_need_sec"],
                                      home["user_status"]["bp_need_sec"]), (5, 5))
                    other = request(service.MY_PAGE_PATH, other_user)[1]
                    self.assertEqual((other["user_status"]["stamina"], other["user_status"]["bp"]),
                                     (3, 1))
                    server.recovery_rules = recovery.Rules(4, 10, 2, 20)
                    self.assertEqual(request(service.MY_PAGE_PATH, inventory_user)[0], 409)
                server.recovery_rules = None
                legacy_home = request(service.MY_PAGE_PATH, inventory_user)[1]
                self.assertEqual(legacy_home["user_status"]["bp"], 1)
                option_get = {**claim, "get_user_id": -1}
                remote = {**claim, "rem_gacha": 1, "rem_gacha_10": 0, "rem_gacha_boss": 1,
                          "rem_battle": 0, "rem_friend": 1, "rem_help": 0, "rem_evo": 1}
                self.assertEqual(request(service.OPTION_GET_PATH, option_get),
                                 (200, {"awake_picture": 0}))
                self.assertEqual(request(service.REMOTE_SET_PATH, remote), (200, ""))
                self.assertEqual(request(service.OPTION_SET_PATH,
                                         {**claim, "awake_picture": 1}), (200, ""))
                self.assertEqual(request(service.OPTION_GET_PATH, option_get),
                                 (200, {"awake_picture": 1}))
                self.assertEqual(request(service.REMOTE_GET_PATH, option_get),
                                 (200, {**{k: remote[k] for k in (
                                     "rem_gacha", "rem_gacha_10", "rem_gacha_boss", "rem_battle",
                                     "rem_friend", "rem_help", "rem_evo")}, "rem_revo": 0}))
                self.assertEqual(request(service.OPTION_GET_PATH,
                                         {**option_get, "get_user_id": 2})[0], 404)
                self.assertEqual(request(service.REMOTE_GET_PATH,
                                         {**option_get, "get_user_id": True})[0], 400)
                self.assertEqual(request(service.REMOTE_SET_PATH,
                                         {**remote, "rem_help": True})[0], 400)
                self.assertEqual(request(service.OPTION_SET_PATH,
                                         {**claim, "awake_picture": 2 ** 31})[0], 400)
                self.assertEqual(request(service.OPTION_SET_PATH,
                                         {**claim, "awake_picture": 0}, signed=False)[0], 400)
                self.assertEqual(request(service.BIG_BOSS_RESULT_PATH, boss_result)[0], 409)
                self.assertEqual(request(service.CHARACTER_LIST_PATH, character_list)[0], 503)
                catalog_path = os.path.join(directory, "test-characters.json")
                with open(catalog_path, "w", encoding="utf-8") as file:
                    json.dump([
                        {"id": 32000, "name": "Synthetic test A", "model_id": 42, "rarity": 1},
                        {"id": 7, "name": "Synthetic test B", "model_id": 13, "rarity": 2},
                    ], file)
                server.character_catalog = service.load_character_catalog(catalog_path)
                self.assertEqual(request(service.CHARACTER_LIST_PATH, {
                    **claim, "chara_id_list": "[7,32000,7]",
                }), (200, {
                    "nameList": ["Synthetic test B", "Synthetic test A", "Synthetic test B"],
                    "modelIdList": [13, 42, 13],
                    "rarityList": [2, 1, 2],
                }))
                self.assertEqual(request(service.CHARACTER_LIST_PATH, {
                    **claim, "chara_id_list": "[32000,8]",
                })[0], 404)
                server.character_test_defaults = True
                with self.assertLogs(level="WARNING"):
                    self.assertEqual(request(service.CHARACTER_LIST_PATH, {
                        **claim, "chara_id_list": "[32000,8,7]",
                    }), (200, {
                        "nameList": ["Synthetic test A", "1", "Synthetic test B"],
                        "modelIdList": [42, 1, 13],
                        "rarityList": [1, 1, 2],
                    }))
                server.character_catalog = None
                with self.assertLogs(level="WARNING"):
                    self.assertEqual(request(service.CHARACTER_LIST_PATH, character_list),
                                     (200, {"nameList": ["1"], "modelIdList": [1],
                                            "rarityList": [1]}))
                for invalid in ("not json", "[true]", "[2147483648]", "{}", "[1.5]", None):
                    self.assertEqual(request(service.CHARACTER_LIST_PATH, {
                        **claim, "chara_id_list": invalid,
                    })[0], 400)
                server.character_test_defaults = False
                self.assertEqual(request(service.CHARACTER_LIST_PATH,
                                         character_list, signed=False)[0], 400)
                self.assertEqual(request(service.CHARACTER_LIST_PATH, {
                    **character_list, "user_id": "2",
                })[0], 409)
                self.assertEqual(request(service.CHARACTER_LIST_PATH, character_list,
                                         {"Origin": "https://example.test"})[0], 403)
                status, home = request(home_path, claim)
                self.assertEqual(status, 200)
                self.assertEqual(home["user_status"]["chara_id"], 123)
                self.assertEqual(home["user_status"]["bp"], 1)
                self.assertEqual(home["user_status"]["bp_max"], 1)
                self.assertEqual(home["new_mail_num"], 0)
                self.assertEqual(home["user_status"]["tutorial_step"], 0)
                self.assertTrue(home["user_status"]["new_tutorial"])
                self.assertEqual(request(friends_path, claim),
                                 (200, {"userName": "Local test", "friendList": []}))
                self.assertEqual(request(friends_path, claim, signed=False)[0], 400)
                self.assertEqual(request(friends_path, {**claim, "user_id": "2"})[0], 409)
                status, equipment = request(equip_path, claim)
                self.assertEqual(status, 200)
                self.assertEqual(equipment["equipData"]["tbl_list"][0]["charaList"][0]["char_id"],
                                 123)
                self.assertEqual(request(equip_path, claim, signed=False)[0], 400)
                self.assertEqual(request(equip_path, {**claim, "user_id": "2"})[0], 409)
                self.assertEqual(request(boost_path, claim), (200, {"boost_list": []}))
                self.assertEqual(request(boost_path, claim, signed=False)[0], 400)
                self.assertEqual(request(boost_path, {**claim, "user_id": "2"})[0], 409)
                status, levels = request(level_path, claim)
                self.assertEqual(status, 200)
                self.assertEqual(levels["rarity"][0]["em_uptableid"],
                                 levels["lvupNew"][0]["em_uptableid"])
                self.assertEqual(levels["lvupNew"][0]["exp_array"], [0, 100])
                self.assertEqual(request(level_path, claim, signed=False)[0], 400)
                self.assertEqual(request(level_path, {**claim, "user_id": "2"})[0], 409)
                self.assertEqual(request(story_path, story), (200, {
                    "top_event_id": 1, "start_event_id": 1, "end_event_id": 2,
                    "home_event_id": 1, "area_id": -1, "advPartId": 1,
                }))
                self.assertEqual(request(story_path, story, signed=False)[0], 400)
                self.assertEqual(request(story_path, {**story, "adv_part_id": 2})[0], 404)
                self.assertEqual(request(story_path, {**story, "area_id": True})[0], 400)
                self.assertEqual(request(story_path, {**story, "user_id": "2"})[0], 409)
                for event in (1, 2):
                    self.assertEqual(request(service.ADV_PRESENT_LIST_PATH,
                                             {**present, "event_type": event}),
                                     (200, {"advPartPresentList": []}))
                self.assertEqual(request(service.ADV_PRESENT_LIST_PATH,
                                         {**present, "event_type": 3})[0], 404)
                self.assertEqual(request(service.ADV_PRESENT_LIST_PATH,
                                         {**present, "adv_part_id": 2})[0], 404)
                for invalid in (None, True, "1", 2 ** 31):
                    self.assertEqual(request(service.ADV_PRESENT_LIST_PATH,
                                             {**present, "event_type": invalid})[0], 400)
                self.assertEqual(request(service.ADV_PRESENT_LIST_PATH,
                                         {**present, "user_id": "2"})[0], 409)
                self.assertEqual(request(service.ADV_PRESENT_LIST_PATH,
                                         present, signed=False)[0], 400)
                self.assertEqual(request(service.ADV_PRESENT_LIST_PATH, present,
                                         {"Origin": "https://example.test"})[0], 403)
                gift = {
                    "adv_part_id": 1, "event_type": 1, "id": 42, "evolveitem_id": 77,
                    "evolveitem_num": 2, "evolveitem_icon": 8, "ctgry_id": 4,
                    "price": 5, "anitama": 2, "title": "Local", "msg": "Local gift",
                    "evolveitem_name": "Local item", "evolveitem_message": "",
                }
                server.story_gift_catalog = {(1, 1, 42): gift}
                listing = request(service.ADV_PRESENT_LIST_PATH, present)[1]
                self.assertFalse(listing["advPartPresentList"][0]["isReceived"])
                gift_request = {**present, "presentParam": json.dumps({"id": 42, "evolveitem_num": 999})}
                received = request(service.ADV_PRESENT_CLAIM_PATH, gift_request)
                self.assertEqual(received[0], 200)
                self.assertEqual(received[1]["advPartPresent"]["evolveitem_numNow"], 2)
                self.assertEqual(request(service.ADV_PRESENT_CLAIM_PATH, gift_request), received)
                self.assertEqual(request(service.ADV_PRESENT_CLAIM_PATH,
                                         {**gift_request, "presentParam": "{}"})[0], 400)
                self.assertEqual(request(service.ADV_PRESENT_CLAIM_PATH,
                                         {**gift_request, "presentParam": '{"id":99}'})[0], 404)
                self.assertEqual(request(service.ADV_PRESENT_CLAIM_PATH, gift_request,
                                         signed=False)[0], 400)
                self.assertEqual(request(service.EVO_STOCK_PATH, claim)[1]["item_array"][0]["evo_item_num"], 2)
                for event in (0, 1, 2, 3):
                    self.assertEqual(request(service.ADV_PLAY_FLAG_PATH,
                                             {**play_flag, "event_type": event}), (200, ""))
                self.assertEqual(request(service.ADV_PLAY_FLAG_PATH, play_flag), (200, ""))
                self.assertEqual(request(service.ADV_PLAY_FLAG_PATH,
                                         {**play_flag, "event_type": 4})[0], 404)
                self.assertEqual(request(service.ADV_PLAY_FLAG_PATH,
                                         {**play_flag, "adv_part_id": 2})[0], 404)
                for invalid in (None, True, "1", 2 ** 31):
                    self.assertEqual(request(service.ADV_PLAY_FLAG_PATH,
                                             {**play_flag, "event_type": invalid})[0], 400)
                self.assertEqual(request(service.ADV_PLAY_FLAG_PATH,
                                         {**play_flag, "user_id": "2"})[0], 409)
                self.assertEqual(request(service.ADV_PLAY_FLAG_PATH,
                                         play_flag, signed=False)[0], 400)
                self.assertEqual(request(service.ADV_PLAY_FLAG_PATH, play_flag,
                                         {"Origin": "https://example.test"})[0], 403)
                with self.assertLogs(level="WARNING"):
                    status, composition_data = request(service.BATTLE_COMPO_PATH, composition)
                self.assertEqual(status, 200)
                self.assertEqual(composition_data["user_level"], 1)
                self.assertEqual(composition_data["help_user_level"], 1)
                self.assertEqual(len(composition_data["equip_array"]), 5)
                self.assertEqual(composition_data["equip_array"][0]["char_id"], 123)
                self.assertEqual(composition_data["equip_array"][1:], [{"char_id": -1}] * 4)
                for key, invalid in (("help", True), ("discovery", "0"),
                                     ("help", 2 ** 31), ("big_boss", 0)):
                    self.assertEqual(request(service.BATTLE_COMPO_PATH,
                                             {**composition, key: invalid})[0], 400)
                with self.assertLogs(level="WARNING"):
                    self.assertEqual(request(service.BATTLE_COMPO_PATH,
                                             {**composition, "big_boss": True}),
                                     (200, composition_data))
                self.assertEqual(request(service.BATTLE_COMPO_PATH,
                                         {**composition, "user_id": "2"})[0], 409)
                self.assertEqual(request(service.BATTLE_COMPO_PATH,
                                         composition, signed=False)[0], 400)
                self.assertEqual(request(service.BATTLE_COMPO_PATH, composition,
                                         {"Origin": "https://example.test"})[0], 403)
                self.assertEqual(request(service.USER_ITEM_PATH, claim),
                                 (200, {"user_items": []}))
                with self.assertLogs(level="WARNING"):
                    self.assertEqual(request(service.ITEM_PARAM_PATH, item_param), (200, {
                        "item_param": {"use_item_id": 22, "name": "Local test",
                                       "txt": "", "ctgry_id": 0, "icon_id": 22}
                    }))
                self.assertEqual(request(service.USER_ITEM_PATH, claim),
                                 (200, {"user_items": []}))
                for invalid in (None, True, 1.5, 2 ** 31):
                    self.assertEqual(request(service.ITEM_PARAM_PATH,
                                             {**item_param, "itm_id": invalid})[0], 400)
                self.assertEqual(request(service.ITEM_PARAM_PATH,
                                         {**item_param, "itm_id": 999})[0], 404)
                self.assertEqual(request(service.ITEM_PARAM_PATH, item_param,
                                         signed=False)[0], 400)
                self.assertEqual(request(service.ITEM_PARAM_PATH, item_param,
                                         {"Origin": "https://example.test"})[0], 403)
                bonus = {**claim, "rmode": 0}
                no_bonus = {
                    "usedSheetNo": -1, "iconList": [], "iconNum": [],
                    "countLogin": 0, "countLoginTotal": 0,
                    "getItemLogin": None, "getItemTotalLogin": None, "nextDaySec": 86400,
                }
                self.assertEqual(request(service.LOGIN_BONUS_PATH, bonus), (200, no_bonus))
                self.assertEqual(request(service.LOGIN_BONUS_PATH, bonus), (200, no_bonus))
                self.assertEqual(request(service.LOGIN_BONUS_PATH, {**bonus, "rmode": 1}),
                                 (200, {**no_bonus, "usedSheetNo": 0}))
                self.assertEqual(request(service.LOGIN_BONUS_PATH,
                                         {**bonus, "user_id": "2"})[0], 409)
                for invalid in (None, True, 2, -1):
                    self.assertEqual(request(service.LOGIN_BONUS_PATH,
                                             {**bonus, "rmode": invalid})[0], 400)
                self.assertEqual(request(service.LOGIN_BONUS_PATH, bonus, signed=False)[0], 400)
                self.assertEqual(request(service.LOGIN_BONUS_PATH, bonus,
                                         {"Origin": "https://example.test"})[0], 403)
                self.assertEqual(request(service.USER_ITEM_PATH, claim),
                                 (200, {"user_items": []}))
                gifts = {
                    "allGiftList": [], "inviteGiftList": [], "mobaFriendGiftList": [],
                    "startPlayGiftList": [], "comebackGiftList": [], "preEntry": False,
                }
                self.assertEqual(request(service.GIFT_PARAM_LIST_PATH, claim), (200, gifts))
                self.assertEqual(request(service.GIFT_PARAM_LIST_PATH, claim), (200, gifts))
                self.assertEqual(request(service.GIFT_PARAM_LIST_PATH,
                                         {**claim, "user_id": "2"})[0], 409)
                self.assertEqual(request(service.GIFT_PARAM_LIST_PATH,
                                         {**claim, "user_id": None})[0], 400)
                self.assertEqual(request(service.GIFT_PARAM_LIST_PATH, claim,
                                         signed=False)[0], 400)
                self.assertEqual(request(service.GIFT_PARAM_LIST_PATH, claim,
                                         {"Origin": "https://example.test"})[0], 403)
                notice = {"friendNum": 0, "wandererNum": 0, "getPoint": 0,
                          "nowPoint": 0, "gachaPoint": 0}
                self.assertEqual(request(service.SUPPORT_NOTICE_PATH, claim), (200, notice))
                self.assertEqual(request(service.SUPPORT_NOTICE_PATH, claim), (200, notice))
                self.assertEqual(request(service.SUPPORT_NOTICE_PATH,
                                         {**claim, "user_id": "2"})[0], 409)
                self.assertEqual(request(service.SUPPORT_NOTICE_PATH,
                                         {**claim, "session_id": None})[0], 400)
                self.assertEqual(request(service.SUPPORT_NOTICE_PATH, claim,
                                         signed=False)[0], 400)
                self.assertEqual(request(service.SUPPORT_NOTICE_PATH, claim,
                                         {"Origin": "https://example.test"})[0], 403)
                self.assertEqual(request(service.ADV_STOCK_HOME_PATH, claim),
                                 (200, {"advPartIdList": []}))
                self.assertEqual(request(service.ADV_STOCK_HOME_PATH, claim),
                                 (200, {"advPartIdList": []}))
                self.assertEqual(request(service.ADV_STOCK_HOME_PATH,
                                         {**claim, "user_id": "2"})[0], 409)
                self.assertEqual(request(service.ADV_STOCK_HOME_PATH,
                                         {**claim, "device_id": None})[0], 400)
                self.assertEqual(request(service.ADV_STOCK_HOME_PATH, claim,
                                         signed=False)[0], 400)
                self.assertEqual(request(service.ADV_STOCK_HOME_PATH, claim,
                                         {"Origin": "https://example.test"})[0], 403)
                restaurant_request = {**claim, "is_realtime_countdown_end": False}
                status, restaurant_home = request(service.RESTAURANT_HOME_PATH, restaurant_request)
                self.assertEqual(status, 200)
                self.assertEqual(set(restaurant_home), {
                    "is_reduce_gauge", "is_count_down", "is_event", "reduce_gauge_rate",
                    "manpuku_rate", "server_date",
                })
                self.assertEqual(restaurant_home["manpuku_rate"], 0.0)
                self.assertEqual(request(service.RESTAURANT_HOME_PATH,
                                         {**restaurant_request, "is_realtime_countdown_end": 1})[0], 400)
                self.assertEqual(request(service.RESTAURANT_HOME_PATH,
                                         {**restaurant_request, "user_id": "missing"})[0], 409)
                self.assertEqual(request(service.RESTAURANT_HOME_PATH,
                                         restaurant_request, signed=False)[0], 400)
                self.assertEqual(request(service.RESTAURANT_EXIT_PATH, claim), (200, {}))
                self.assertEqual(request(service.RESTAURANT_EXIT_PATH,
                                         {**claim, "user_id": "missing"})[0], 409)
                self.assertEqual(request(service.RESTAURANT_DETAIL_PATH, claim)[0], 503)
                self.assertEqual(request(service.RESTAURANT_GIVE_PATH,
                                         {**claim, "osyokuji_type": 0})[0], 503)
                restaurant_user = {**claim, "user_id": "restaurant-test"}
                self.assertEqual(request(service.SAVE_CREATE_PATH,
                                         {**create, "user_id": "restaurant-test"}), (200, {}))
                server.restaurant_test_defaults = True
                self.assertEqual(request(service.RESTAURANT_DETAIL_PATH, restaurant_user)[0], 503)
                server.character_test_defaults = True
                with self.assertLogs(level="WARNING"):
                    detail = request(service.RESTAURANT_DETAIL_PATH, restaurant_user)
                self.assertEqual(detail[0], 200)
                self.assertEqual((detail[1]["model_id"], detail[1]["chara_name"],
                                  detail[1]["manpuku_rate"], detail[1]["odango_price"]),
                                 (1, "1", 0.0, 100))
                self.assertEqual({key: detail[1][key] for key in restaurant.LOCAL_TEST_GAUGE_LIMITS},
                                 restaurant.LOCAL_TEST_GAUGE_LIMITS)
                self.assertEqual(request(service.RESTAURANT_GIVE_PATH,
                                         {**restaurant_user, "osyokuji_type": True})[0], 400)
                self.assertEqual(request(service.RESTAURANT_GIVE_PATH,
                                         {**restaurant_user, "osyokuji_type": 0})[0], 409)
                self.assertEqual(request(service.RESTAURANT_GIVE_PATH,
                                         {**restaurant_user, "osyokuji_type": 1})[0], 409)
                self.assertTrue(mail.deliver(db, "restaurant-test", "meal", "", "", "", False,
                                             money=110))
                self.assertEqual(request(service.MAIL_OPEN_PATH,
                                         {**restaurant_user, "uid": "meal"})[1]["money"], 110)
                with self.assertLogs(level="WARNING"):
                    self.assertEqual(request(service.RESTAURANT_GIVE_PATH,
                                             {**restaurant_user, "osyokuji_type": 0}),
                                     (200, {"manpuku_rate": 0.1, "osyokujiType": 0, "reward": None}))
                self.assertEqual(request(service.MONEY_PATH, restaurant_user)[1]["money"], 10)
                self.assertEqual(request(service.RESTAURANT_HOME_PATH,
                                         {**restaurant_user, "is_realtime_countdown_end": False})[1]
                                 ["manpuku_rate"], 0.1)
                server.restaurant_test_defaults = False
                server.character_test_defaults = False
                self.assertEqual(request(service.MAIL_NUM_PATH, claim),
                                 (200, {"notOpenNum": 0}))
                self.assertEqual(request(service.MAIL_NUM_PATH,
                                         {**claim, "device_id": None})[0], 400)
                self.assertEqual(request(service.MAIL_NUM_PATH, claim, signed=False)[0], 400)
                self.assertEqual(request(service.MAIL_NUM_PATH, claim,
                                         {"Origin": "https://example.test"})[0], 403)
                mail_user = {**claim, "user_id": "mail-test"}
                self.assertEqual(request(service.SAVE_CREATE_PATH,
                                         {**create, "user_id": "mail-test"}), (200, {}))
                self.assertTrue(mail.deliver(db, "mail-test", "reward", "subject", "body",
                                             "2026-01-01", False, money=5, anitama=2))
                reward = request(service.MAIL_OPEN_PATH, {**mail_user, "uid": "reward"})
                self.assertEqual((reward[0], reward[1]["money"], reward[1]["anitama"]), (200, 5, 2))
                self.assertEqual(request(service.MAIL_OPEN_PATH,
                                         {**mail_user, "uid": "reward"})[1]["money"], 0)
                self.assertEqual(request(service.MONEY_PATH, mail_user),
                                 (200, {"money": 5, "anitama": 2}))
                self.assertTrue(mail.deliver(db, "mail-test", "overflow", "", "", "", False,
                                             money=2 ** 31 - 1))
                self.assertEqual(request(service.MAIL_ALL_OPEN_PATH, mail_user)[0], 409)
                self.assertEqual(request(service.MAIL_NUM_PATH, mail_user),
                                 (200, {"notOpenNum": 1}))
                self.assertEqual(request(service.MONEY_PATH, mail_user),
                                 (200, {"money": 5, "anitama": 2}))
                with closing(sqlite3.connect(db)) as connection, connection:
                    connection.execute("PRAGMA foreign_keys = ON")
                    connection.executemany(
                        "INSERT INTO original_test_mail VALUES (?, ?, ?, ?, ?, ?, ?)",
                        [("1", "a", "One", "", "", 0, 0),
                         ("1", "b", "Two", "", "", 0, 0),
                         ("1", "c", "Three", "", "", 0, 1)]
                    )
                    with self.assertRaises(sqlite3.IntegrityError):
                        connection.execute(
                            "INSERT INTO original_test_mail VALUES (?, ?, ?, ?, ?, ?, ?)",
                            ("missing", "a", "", "", "", 0, 0))
                self.assertEqual(request(service.MAIL_NUM_PATH, claim),
                                 (200, {"notOpenNum": 2}))
                self.assertEqual(request(home_path, claim)[1]["new_mail_num"], 2)
                status, listing = request(service.MAIL_LIST_PATH, {**claim, "page": 1})
                self.assertEqual(status, 200)
                self.assertEqual([entry["uid"] for entry in listing["mailList"]], ["c", "b", "a"])
                self.assertEqual(listing["newMailNum"], 2)
                self.assertEqual(request(service.MAIL_LIST_PATH, {**claim, "page": True})[0], 400)
                self.assertEqual(request(service.MAIL_LIST_PATH, {**claim, "page": 1},
                                         signed=False)[0], 400)
                self.assertEqual(request(service.MAIL_OPEN_PATH, {**claim, "uid": "missing"})[0],
                                 404)
                self.assertEqual(request(service.MAIL_OPEN_PATH, {**claim, "uid": "a"})[1]["mail"],
                                 {"subject": "One", "body": "", "isHTML": False})
                self.assertEqual(request(service.MAIL_NUM_PATH, claim),
                                 (200, {"notOpenNum": 1}))
                self.assertEqual(request(home_path, claim)[1]["new_mail_num"], 1)
                self.assertEqual(request(service.MONEY_PATH, claim),
                                 (200, {"money": 0, "anitama": 0}))
                self.assertEqual(request(service.EVO_STOCK_PATH, claim)[1]["item_array"][0]["evo_item_id"],
                                 77)
                self.assertEqual(request(service.MONEY_PATH, claim, signed=False)[0], 400)
                self.assertEqual(request(service.EVO_STOCK_PATH,
                                         {**claim, "user_id": "missing"})[0], 409)
                with closing(sqlite3.connect(db)) as connection, connection:
                    connection.execute("INSERT INTO local_wallets VALUES ('1', 17, 4)")
                    connection.execute(
                        "INSERT INTO local_evolution_items VALUES "
                        "('1', 7, 2, 123, 4, 8, 5, 2, 'Local', '', 1)"
                    )
                self.assertEqual(request(service.MONEY_PATH, claim),
                                 (200, {"money": 17, "anitama": 4}))
                home = request(home_path, claim)[1]["user_status"]
                self.assertEqual((home["ryo"], home["anitama"]), (17, 4))
                self.assertEqual(request(service.EVO_STOCK_PATH, claim)[1]["item_array"][0],
                                 {"evo_item_id": 7, "evo_item_num": 2, "entry_date": 123,
                                  "ctgry_id": 4, "icon_id": 8, "price": 5, "anitama": 2,
                                  "evolveitem_name": "Local", "evolveitem_message": "",
                                  "got_flag": True})
                sale = {**claim, "evo_item_id": 77, "evo_item_num": 1}
                self.assertEqual(request(service.EVO_SELL_PATH, {**sale, "evo_item_num": True})[0], 400)
                self.assertEqual(request(service.EVO_SELL_PATH, sale, signed=False)[0], 400)
                self.assertEqual(request(service.EVO_SELL_PATH, sale), (200, {
                    "sell_money": 5, "new_money": 22, "sell_anitama": 2, "new_anitama": 6,
                }))
                self.assertEqual(request(service.MONEY_PATH, claim),
                                 (200, {"money": 22, "anitama": 6}))
                home = request(home_path, claim)[1]["user_status"]
                self.assertEqual((home["ryo"], home["anitama"]), (22, 6))
                self.assertEqual(request(service.EVO_SELL_PATH, {**sale, "evo_item_num": 2})[0], 409)
                item = {"item_id": 42, "num": 3, "param": {
                    "use_item_id": 7, "name": "Test item", "txt": "Local test",
                    "ctgry_id": 4, "icon_id": 9,
                }}
                with closing(sqlite3.connect(db)) as connection, connection:
                    connection.execute("PRAGMA foreign_keys = ON")
                    connection.execute(
                        "INSERT INTO original_test_user_items "
                        "(user_id, item_id, num, use_item_id, name, txt, ctgry_id, icon_id) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        ("1", 42, 3, 7, "Test item", "Local test", 4, 9)
                    )
                    with self.assertRaises(sqlite3.IntegrityError):
                        connection.execute(
                            "INSERT INTO original_test_user_items VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                            ("missing", 42, 3, 7, "Test item", "Local test", 4, 9)
                        )
                    with self.assertRaises(sqlite3.IntegrityError):
                        connection.execute(
                            "UPDATE original_test_user_items SET num = -1 WHERE user_id = '1'"
                        )
                self.assertEqual(request(service.USER_ITEM_PATH, claim),
                                 (200, {"user_items": [item]}))
                self.assertEqual(request(service.ITEM_PARAM_PATH,
                                         {**item_param, "itm_id": 42}),
                                 (200, {"item_param": item["param"]}))
                self.assertEqual(request(service.USER_ITEM_PATH,
                                         {**claim, "user_id": "2"})[0], 409)
                self.assertEqual(request(service.USER_ITEM_PATH,
                                         {**claim, "device_id": None})[0], 400)
                self.assertEqual(request(service.USER_ITEM_PATH, claim, signed=False)[0], 400)
                self.assertEqual(request(service.USER_ITEM_PATH, claim,
                                         {"Origin": "https://example.test"})[0], 403)
                self.assertEqual(request(service.USE_BP_PATH,
                                         {**claim, "device_id": None})[0], 400)
                self.assertEqual(request(service.USE_BP_PATH, claim, signed=False)[0], 400)
                self.assertEqual(request(service.USE_BP_PATH, claim,
                                         {"Origin": "https://example.test"})[0], 403)
                self.assertEqual(request(service.USE_BP_PATH, claim),
                                 (200, {"m_bp_rec_all": 0}))
                self.assertEqual(request(service.USE_BP_PATH, claim),
                                 (200, {"m_bp_rec_all": 0}))
                self.assertEqual(request(home_path, claim)[1]["user_status"]["bp"], 0)
                for invalid in (None, True, -1, 1.5, 2 ** 63):
                    self.assertEqual(request(service.BIG_BOSS_RESULT_PATH,
                                             {**boss_result, "damage": invalid})[0], 400)
                for invalid in (None, True, -1, "1", float("inf")):
                    self.assertEqual(request(service.BIG_BOSS_RESULT_PATH,
                                             {**boss_result, "medal_boost_rate": invalid})[0],
                                     400)
                self.assertEqual(request(service.BIG_BOSS_RESULT_PATH, boss_result,
                                         signed=False)[0], 400)
                self.assertEqual(request(service.BIG_BOSS_RESULT_PATH, boss_result,
                                         {"Origin": "https://example.test"})[0], 403)
                status, result = request(service.BIG_BOSS_RESULT_PATH, boss_result)
                self.assertEqual(status, 200)
                self.assertEqual(result["resultType"], 1)
                self.assertEqual(result["bossParam"]["hp"], 0)
                self.assertEqual(result["bossParam"]["modelID"], 123)
                self.assertEqual(result["now_bp"], 0)
                self.assertEqual((result["ryo"], result["exp"], result["damagePoint"]),
                                 (0, 0, 0))
                self.assertEqual(request(service.BIG_BOSS_RESULT_PATH, boss_result),
                                 (200, result))
                self.assertEqual(request(service.BIG_BOSS_RESULT_PATH,
                                         {**boss_result, "damage": 99})[0], 409)
                for invalid in (None, True, -1, 1.5, 2 ** 31):
                    self.assertEqual(request(service.MISSION_BATTLE_PATH,
                                             {**mission, "max_chain_num": invalid})[0], 400)
                for invalid in (None, [True], [[1]], [2 ** 31], "[]"):
                    self.assertEqual(request(service.MISSION_BATTLE_PATH,
                                             {**mission, "defeat_enemy_array": invalid})[0], 400)
                self.assertEqual(request(service.MISSION_BATTLE_PATH,
                                         {**mission, "device_id": None})[0], 400)
                self.assertEqual(request(service.MISSION_BATTLE_PATH, mission,
                                         signed=False)[0], 400)
                self.assertEqual(request(service.MISSION_BATTLE_PATH, mission,
                                         {"Origin": "https://example.test"})[0], 403)
                self.assertEqual(request(service.MISSION_BATTLE_PATH, mission), (200, ""))
                self.assertEqual(request(service.MISSION_BATTLE_PATH, mission), (200, ""))
                self.assertEqual(request(service.MISSION_BATTLE_PATH,
                                         {**mission, "max_chain_num": 4})[0], 409)
                with closing(sqlite3.connect(db)) as connection:
                    stored = connection.execute(
                        "SELECT parameters FROM original_test_mission_battles WHERE user_id = ?",
                        ("1",)
                    ).fetchone()
                self.assertEqual(json.loads(stored[0]), {
                    key: value for key, value in mission.items()
                    if key not in ("session_id", "user_id", "device_id")
                })
                with closing(sqlite3.connect(db)) as connection:
                    self.assertEqual(connection.execute(
                        "SELECT adv_part_id, event_type FROM original_test_story_played "
                        "WHERE user_id = ? ORDER BY event_type", ("1",)
                    ).fetchall(), [(1, 0), (1, 1), (1, 2), (1, 3)])
                self.assertEqual(request(home_path, {**claim, "user_id": "2"})[0], 409)
                self.assertEqual(request(home_path, {**claim, "device_id": None})[0], 400)
                self.assertEqual(request(init_path, init), (200, ""))
                self.assertEqual(request(init_path, {**init, "device_id": None})[0], 400)
                status, fixture = request(battle_path, battle)
                self.assertEqual(status, 200)
                self.assertEqual(set(fixture), {"battleSeq", "areaParam", "chara_id", "friendChara"})
                self.assertEqual(fixture["chara_id"], 123)
                self.assertEqual(fixture["friendChara"]["char_id"], 123)
                sequence = fixture["battleSeq"]
                self.assertEqual(len(sequence["block_y"]), 5)
                for row in sequence["block_y"]:
                    self.assertEqual(len(row["block_x"]), 6)
                    self.assertTrue(all(type(value) is int and 0 <= value < 6
                                        for value in row["block_x"]))
                self.assertTrue(sequence["battle_sequence"])
                self.assertTrue(sequence["battle_sequence"][0]["slot_array"])
                self.assertTrue(fixture["areaParam"]["area_name"])
                battles = fixture["areaParam"]["battle_array"]
                self.assertEqual(len(battles), len(sequence["battle_sequence"]))
                self.assertEqual(battles[0]["area_id"], fixture["areaParam"]["area_id"])
                self.assertEqual(battles[0]["bg_id"], 1)
                self.assertEqual(request(battle_path, battle), (200, fixture))
                self.assertEqual(request(battle_path, {**battle, "cam_mode": 0})[0], 400)
                self.assertEqual(request(battle_path, {**battle, "device_id": None})[0], 400)
                self.assertEqual(request(battle_path, {**battle, "user_id": "2"})[0], 409)
                self.assertEqual(request(service.SAVE_CREATE_PATH,
                                         {**create, "user_id": "2", "character_id": 456}),
                                 (200, {}))
                second = {**claim, "user_id": "2"}
                self.assertEqual(request(service.TUTORIAL_PROGRESS_UPDATE_PATH,
                                         {**second, "progress": 2}), (200, ""))
                self.assertEqual(request(service.TUTORIAL_PROGRESS_PATH, second),
                                 (200, {"progress": 2, "new_tutorial": False}))
                self.assertEqual(request(home_path, second)[1]["user_status"]["tutorial_step"], 2)
                self.assertEqual(request(service.TUTORIAL_PROGRESS_UPDATE_PATH,
                                         {**second, "progress": 1})[0], 409)
                for value in (True, -1, 10):
                    self.assertEqual(request(service.TUTORIAL_PROGRESS_UPDATE_PATH,
                                             {**second, "progress": value})[0], 400)
                self.assertEqual(request(service.TUTORIAL_PROGRESS_UPDATE_PATH,
                                         {**second, "progress": 3}, signed=False)[0], 400)
                for topics in (1, 4):
                    self.assertEqual(request(service.TUTORIAL_TOPICS_UPDATE_PATH,
                                             {**second, "saw_tutorial_topics": topics}), (200, ""))
                self.assertEqual(request(home_path, second)[1]["saw_tutorial_topics"], 5)
                self.assertEqual(request(home_path, claim)[1]["saw_tutorial_topics"], 0)
                for value in (True, -1, 2 ** 32):
                    self.assertEqual(request(service.TUTORIAL_TOPICS_UPDATE_PATH,
                                             {**second, "saw_tutorial_topics": value})[0], 400)
                self.assertEqual(request(service.TUTORIAL_TOPICS_UPDATE_PATH,
                                         {**second, "saw_tutorial_topics": 0},
                                         signed=False)[0], 400)
                self.assertEqual(request(service.OPTION_GET_PATH,
                                         {**claim, "get_user_id": 2}),
                                 (200, {"awake_picture": 0}))
                self.assertEqual(request(service.OPTION_GET_PATH, option_get),
                                 (200, {"awake_picture": 1}))
                self.assertEqual(request(service.USER_ITEM_PATH, {**claim, "user_id": "2"}),
                                 (200, {"user_items": []}))
                self.assertEqual(request(service.ITEM_PARAM_PATH,
                                         {**item_param, "user_id": "2", "itm_id": 42})[0], 404)
                self.assertEqual(request(service.MAIL_NUM_PATH, {**claim, "user_id": "2"}),
                                 (200, {"notOpenNum": 0}))
                with closing(sqlite3.connect(db)) as connection, connection:
                    connection.execute(
                        "INSERT INTO original_test_mail VALUES (?, ?, ?, ?, ?, ?, ?)",
                        ("2", "b", "Other user", "", "", 0, 0))
                self.assertEqual(request(service.MAIL_NUM_PATH, {**claim, "user_id": "2"}),
                                 (200, {"notOpenNum": 1}))
                self.assertEqual(request(service.MAIL_NUM_PATH, claim),
                                 (200, {"notOpenNum": 1}))
                self.assertEqual(request(service.MAIL_ALL_OPEN_PATH,
                                         {**claim, "user_id": "2"})[0], 200)
                self.assertEqual(request(service.MAIL_NUM_PATH, {**claim, "user_id": "2"}),
                                 (200, {"notOpenNum": 0}))
                self.assertEqual(request(service.MAIL_NUM_PATH, claim),
                                 (200, {"notOpenNum": 1}))
                self.assertEqual(request(home_path, {**claim, "user_id": "2"})[1]
                                 ["user_status"]["bp"], 1)
                with closing(sqlite3.connect(db)) as connection, connection:
                    connection.execute(
                        "INSERT INTO original_test_tutorial_bp VALUES (?, 0, 0)", ("2",))
                self.assertEqual(request(service.USE_BP_PATH, {**claim, "user_id": "2"})[0],
                                 409)
                self.assertEqual(request(service.BIG_BOSS_RESULT_PATH,
                                         {**boss_result, "user_id": "2"})[0], 409)
                self.assertEqual(request(service.MISSION_BATTLE_PATH,
                                         {**mission, "user_id": "2"})[0], 409)
                self.assertEqual(request(service.SAVE_CREATE_PATH,
                                         {**create, "user_id": "boss-failure"}), (200, {}))
                self.assertEqual(request(service.USE_BP_PATH,
                                         {**claim, "user_id": "boss-failure"})[0],
                                 200)
                failed = request(service.BIG_BOSS_RESULT_PATH,
                                 {**boss_result, "user_id": "boss-failure", "damage": 25})
                self.assertEqual(failed[0], 200)
                self.assertEqual(failed[1]["resultType"], 2)
                self.assertEqual(failed[1]["bossParam"]["hp"], 75)
                self.assertEqual(request(service.MISSION_BATTLE_PATH,
                                         {**mission, "user_id": "boss-failure",
                                          "defeat_enemy_array": []}), (200, ""))
                completed = {**claim, "user_id": "boss-failure"}
                self.assertEqual(request(service.TUTORIAL_CLEAR_PATH, completed), (200, ""))
                self.assertEqual(request(service.CHARACTER_COUNT_PATH, completed),
                                 (200, {"num": 1}))
                self.assertEqual(request(service.TUTORIAL_CLEAR_PATH, completed), (200, ""))
                self.assertEqual(request(service.TUTORIAL_PROGRESS_PATH, completed),
                                 (200, {"progress": 9, "new_tutorial": False}))
                self.assertEqual(request(service.TUTORIAL_PROGRESS_UPDATE_PATH,
                                         {**completed, "progress": 9}), (200, ""))
                self.assertEqual(request(service.TUTORIAL_PROGRESS_UPDATE_PATH,
                                         {**completed, "progress": 8})[0], 409)
                self.assertEqual(request(service.TITLE_PARAM_PATH,
                                         {**completed, "vc": "63000"}),
                                 (200, {"br": 1, "title_bg_name": ""}))
                completed_home = request(home_path, completed)
                self.assertEqual(completed_home[0], 200)
                self.assertEqual(completed_home[1]["user_status"]["tutorial_step"], 9)
                self.assertFalse(completed_home[1]["user_status"]["new_tutorial"])
                self.assertEqual(completed_home[1]["user_status"]["bp"], 0)
                self.assertEqual(request(battle_path, {**battle, **completed})[0], 409)
                self.assertEqual(request(init_path, completed)[0], 409)
                self.assertEqual(request(service.TUTORIAL_PROGRESS_PATH, claim),
                                 (200, {"progress": 0, "new_tutorial": False}))
                with closing(sqlite3.connect(db)) as connection, connection:
                    connection.execute("UPDATE original_test_user_items SET num = ? "
                                       "WHERE user_id = ? AND item_id = ?", (5, "1", 42))
                item["num"] = 5
                self.assertEqual(request(service.USER_ITEM_PATH, claim),
                                 (200, {"user_items": [item]}))
                with self.assertLogs(level="WARNING"):
                    self.assertEqual(request(service.BATTLE_COMPO_PATH,
                                             {**composition, "user_id": "2"})[1]
                                     ["equip_array"][0]["char_id"], 456)
                self.assertEqual(request(service.ADV_PLAY_FLAG_PATH,
                                         {**play_flag, "user_id": "2"}), (200, ""))
                with closing(sqlite3.connect(db)) as connection:
                    self.assertEqual(connection.execute(
                        "SELECT count(*) FROM original_test_story_played WHERE user_id = ?",
                        ("2",)
                    ).fetchone()[0], 1)
                self.assertEqual(request(battle_path, {**battle, "user_id": "2"})[1]["chara_id"],
                                 456)
                self.assertEqual(request(service.TITLE_PARAM_PATH, title),
                                 (200, {"br": 2, "title_bg_name": ""}))
                self.assertEqual(request(service.SAVE_CREATE_PATH,
                                         {**create, "character_id": 456}), (200, {}))
                self.assertEqual(request(service.TITLE_PARAM_PATH, title),
                                 (200, {"br": 2, "title_bg_name": ""}))
                with closing(sqlite3.connect(db)) as connection, connection:
                    self.assertEqual(connection.execute(
                        "SELECT character_id FROM original_test_saves WHERE user_id = '1'"
                    ).fetchone(), (123,))
                    connection.execute(
                        "INSERT INTO original_test_saves VALUES (?, ?)", ("legacy", 456))
                legacy = {**title, "user_id": "legacy"}
                self.assertEqual(request(service.TUTORIAL_CLEAR_PATH, legacy)[0], 409)
                self.assertEqual(request(service.USER_ITEM_PATH, legacy),
                                 (200, {"user_items": []}))
                self.assertEqual(request(service.MAIL_NUM_PATH, legacy),
                                 (200, {"notOpenNum": 0}))
                self.assertEqual(request(service.TITLE_PARAM_PATH, legacy)[0], 503)
                self.assertEqual(request(battle_path, {**battle, "user_id": "legacy"})[0], 409)
                self.assertEqual(request(init_path, {**init, "user_id": "legacy"})[0], 409)
                self.assertEqual(request(service.SAVE_CREATE_PATH,
                                         {**create, "user_id": "legacy"}), (200, {}))
                self.assertEqual(request(service.TITLE_PARAM_PATH, legacy)[0], 503)
                self.assertEqual(request(service.SAVE_CHECK_PATH, claim),
                                 (200, {"result": 1}))
                self.assertEqual(request(service.SAVE_CHECK_PATH,
                                         {**claim, "user_id": "3"}), (200, {"result": 0}))
                self.assertEqual(request(service.SAVE_CREATE_PATH,
                                         {**create, "character_id": True})[0], 400)
                self.assertEqual(request(service.SAVE_CREATE_PATH, create, signed=False)[0],
                                 400)
                self.assertEqual(request(service.SAVE_CHECK_PATH, claim,
                                         {"Origin": "https://example.test"})[0], 403)
                connection = http.client.HTTPConnection(*server.server_address, timeout=5)
                connection.request("GET", "/local/test-session",
                                   headers={"Origin": "https://example.test"})
                response = connection.getresponse()
                self.assertEqual(response.status, 403)
                response.read()
                connection.close()
                server.original_test_enabled = False
                self.assertEqual(request(service.SAVE_CHECK_PATH, claim)[0], 404)
                self.assertEqual(request(service.TOKEN_CREDENTIAL_PATH, token_request)[0],
                                 404)
                self.assertEqual(request(service.ROOT_FLAG_UPDATE_PATH, claim)[0], 404)
                self.assertEqual(request(service.ASSET_UPDATE_PATH, claim)[0], 404)
                self.assertEqual(request(service.TUTORIAL_PROGRESS_PATH, claim)[0], 404)
                self.assertEqual(request(service.UPDATE_DISPLAY_NAME_PATH, claim)[0], 404)
                self.assertEqual(request(service.ACCOUNT_DELETE_CHECK_PATH, claim)[0], 404)
                self.assertEqual(request(service.TITLE_PARAM_PATH, title)[0], 404)
                self.assertEqual(request(battle_path, battle)[0], 404)
                self.assertEqual(request(service.BATTLE_COMPO_PATH, composition)[0], 404)
                self.assertEqual(request(service.USER_ITEM_PATH, claim)[0], 404)
                self.assertEqual(request(service.CHARACTER_COUNT_PATH, claim)[0], 404)
                self.assertEqual(request(service.HOME_PARAM_PATH, home_menu)[0], 404)
                self.assertEqual(request(service.ITEM_PARAM_PATH, item_param)[0], 404)
                self.assertEqual(request(service.MAIL_NUM_PATH, claim)[0], 404)
                self.assertEqual(request(service.MISSION_BATTLE_PATH, mission)[0], 404)
                self.assertEqual(request(service.TUTORIAL_CLEAR_PATH, claim)[0], 404)
                self.assertEqual(request(service.USE_BP_PATH, claim)[0], 404)
                self.assertEqual(request(service.BIG_BOSS_RESULT_PATH, boss_result)[0], 404)
                self.assertEqual(request(home_path, claim)[0], 404)
                self.assertEqual(request(friends_path, claim)[0], 404)
                self.assertEqual(request(equip_path, claim)[0], 404)
                self.assertEqual(request(boost_path, claim)[0], 404)
                self.assertEqual(request(level_path, claim)[0], 404)
                self.assertEqual(request(story_path, story)[0], 404)
                self.assertEqual(request(service.ADV_PLAY_FLAG_PATH, play_flag)[0], 404)
                self.assertEqual(request(init_path, init)[0], 404)
                connection = http.client.HTTPConnection(*server.server_address, timeout=5)
                connection.request("GET", service.TEMPORARY_CREDENTIAL_PATH)
                response = connection.getresponse()
                self.assertEqual(response.status, 404)
                response.read()
                connection.close()
                connection = http.client.HTTPConnection(*server.server_address, timeout=5)
                connection.request("GET", "/local/test-session")
                response = connection.getresponse()
                self.assertEqual(response.status, 404)
                response.read()
                connection.close()
                server.original_test_enabled = True
            finally:
                server.shutdown()
                server.server_close()
                thread.join()
            self.assertEqual(service.test_save_request(
                db, service.SAVE_CHECK_PATH, {"user_id": "1"}), {"result": 1})
            save_storage.initialize(db)
            self.assertEqual(service.test_mail_count(db, claim), {"notOpenNum": 1})
            self.assertTrue(service.record_tutorial_mission_battle(db, mission))
            self.assertFalse(service.record_tutorial_mission_battle(
                db, {**mission, "max_chain_num": 4}))
            self.assertEqual(save_storage.tutorial_bp(db, "1"), 0)
            self.assertEqual(service.test_boss_result(db, boss_result), result)
            self.assertTrue(save_storage.consume_tutorial_bp(db, "1"))
            self.assertEqual(save_storage.tutorial_bp(db, "1"), 0)
            self.assertEqual(service.test_saved_items(db, claim), {"user_items": [item]})
            self.assertTrue(save_storage.tutorial_pending(db, "1"))
            self.assertFalse(save_storage.tutorial_pending(db, "boss-failure"))
            self.assertTrue(save_storage.is_tutorial_complete(db, "boss-failure"))
            self.assertTrue(save_storage.mark_tutorial_complete(db, "boss-failure"))
            self.assertFalse(save_storage.tutorial_pending(db, "legacy"))
            self.assertEqual(service.test_tutorial_battle(db, battle)["chara_id"], 123)
            with closing(sqlite3.connect(db)) as connection:
                self.assertEqual(connection.execute(
                    "SELECT count(*) FROM original_test_story_played WHERE user_id = ?",
                    ("1",)
                ).fetchone()[0], 4)


if __name__ == "__main__":
    unittest.main()
