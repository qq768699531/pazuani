import base64
import hashlib
import hmac
import http.client
import json
import os
import socket
import tempfile
import threading
import unittest
from urllib.parse import urlencode
from unittest import mock

import app
import original_service
import wire_protocol


class WireProtocolTest(unittest.TestCase):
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
        self.assertIsNone(original_service.load_config({}))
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
            self.assertEqual(original_service.load_config(settings), (b"cipher", b"signature", 63000))
            for name in settings:
                with self.assertRaises(ValueError):
                    original_service.load_config({**settings, name: ""})
            for value in ("0", "-1", "2147483648", "invalid"):
                with self.assertRaises(ValueError):
                    original_service.load_config({**settings, "PAZUANI_ORIGINAL_APP_VERSION": value})
            with open(cipher, "wb"):
                pass
            with self.assertRaises(ValueError):
                original_service.load_config(settings)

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
                connection = http.client.HTTPConnection(*server.server_address, timeout=5)
                connection.request("GET", original_service.VERSION_PATH)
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
                connection.request("POST", original_service.VERSION_PATH)
                self.assertEqual(connection.getresponse().status, 404)
                connection.close()

                server.original_config = None
                connection = http.client.HTTPConnection(*server.server_address, timeout=5)
                connection.request("GET", original_service.VERSION_PATH)
                self.assertEqual(connection.getresponse().status, 503)
                connection.close()
            finally:
                server.shutdown()
                server.server_close()
                thread.join()

    def test_request_log_omits_query_and_unknown_path(self):
        with tempfile.TemporaryDirectory() as directory:
            server = app.AccountServer(("127.0.0.1", 0), os.path.join(directory, "db.sqlite"))
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                with self.assertLogs(level="INFO") as logs:
                    for path in (original_service.VERSION_PATH + "?secret-query",
                                 "/secret-path"):
                        connection = http.client.HTTPConnection(*server.server_address, timeout=5)
                        connection.request("GET", path)
                        response = connection.getresponse()
                        response.read()
                        connection.close()
                self.assertIn("HTTP GET " + original_service.VERSION_PATH + " 404", logs.output[0])
                self.assertIn("HTTP GET <other> 404", logs.output[1])
                self.assertNotIn("secret", "".join(logs.output))
                with self.assertLogs(level="INFO") as logs:
                    with socket.create_connection(server.server_address, timeout=5) as connection:
                        connection.sendall(b"GET / HTTP/9.9\r\n\r\n")
                        self.assertTrue(connection.recv(4096))
                self.assertIn("HTTP <other> <other> 505", logs.output[0])
            finally:
                server.shutdown()
                server.server_close()
                thread.join()

    def test_original_test_saves_require_explicit_loopback_mode(self):
        config = (b"test-cipher", b"test-signature", 63000)
        with tempfile.TemporaryDirectory() as directory:
            db = os.path.join(directory, "db.sqlite")
            for address in (("0.0.0.0", 53164), ("127.0.0.1", 0), ("127.0.0.1", 53165)):
                with self.assertRaises(ValueError):
                    app.AccountServer(address, db, original_config=config, original_test_enabled=True)
            self.assertTrue(app.original_test_address(("127.0.0.1", 53164)))
            with mock.patch.object(app, "original_test_address", return_value=True):
                server = app.AccountServer(("127.0.0.1", 0), db, original_config=config,
                                           original_test_enabled=True)
            thread = threading.Thread(target=server.serve_forever)
            thread.start()

            def request(path, data, headers=None, signed=True):
                payload = json.dumps(data, separators=(",", ":"))
                encrypted = base64.b64encode(
                    wire_protocol.transform(payload.encode(), config[0])
                ).decode("ascii")
                signature = wire_protocol.sign(payload, config[1]) if signed else "invalid"
                body = urlencode({"data": encrypted, "signature": signature})
                request_headers = {"Content-Type": "application/x-www-form-urlencoded"}
                request_headers.update(headers or {})
                connection = http.client.HTTPConnection(*server.server_address, timeout=5)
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
                return status, json.loads(result)

            try:
                connection = http.client.HTTPConnection(*server.server_address, timeout=5)
                connection.request("GET", original_service.TEMPORARY_CREDENTIAL_PATH)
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
                self.assertEqual(request(original_service.TOKEN_CREDENTIAL_PATH, token_request),
                                 (200, {"session_id": "pazuani-local-session-1"}))
                self.assertEqual(request(original_service.TOKEN_CREDENTIAL_PATH,
                                         {**claim, "verifier": None})[0], 400)
                self.assertEqual(request(original_service.TOKEN_CREDENTIAL_PATH,
                                         token_request, signed=False)[0], 400)
                self.assertEqual(request(original_service.ROOT_FLAG_UPDATE_PATH, claim), (200, {}))
                self.assertEqual(request(original_service.ROOT_FLAG_UPDATE_PATH,
                                         claim, signed=False)[0], 400)
                self.assertEqual(request(original_service.TOKEN_CREDENTIAL_PATH, token_request,
                                         {"Origin": "https://example.test"})[0], 403)
                self.assertEqual(request(original_service.SAVE_CHECK_PATH, claim),
                                 (200, {"result": 0}))
                create = {**claim, "character_id": 123, "inviteCode": ""}
                self.assertEqual(request(original_service.SAVE_CREATE_PATH, create), (200, {}))
                self.assertEqual(request(original_service.SAVE_CHECK_PATH, claim),
                                 (200, {"result": 1}))
                self.assertEqual(request(original_service.SAVE_CHECK_PATH,
                                         {**claim, "user_id": "2"}), (200, {"result": 0}))
                self.assertEqual(request(original_service.SAVE_CREATE_PATH,
                                         {**create, "character_id": True})[0], 400)
                self.assertEqual(request(original_service.SAVE_CREATE_PATH, create, signed=False)[0],
                                 400)
                self.assertEqual(request(original_service.SAVE_CHECK_PATH, claim,
                                         {"Origin": "https://example.test"})[0], 403)
                connection = http.client.HTTPConnection(*server.server_address, timeout=5)
                connection.request("GET", "/local/test-session",
                                   headers={"Origin": "https://example.test"})
                response = connection.getresponse()
                self.assertEqual(response.status, 403)
                response.read()
                connection.close()
                server.original_test_enabled = False
                self.assertEqual(request(original_service.SAVE_CHECK_PATH, claim)[0], 404)
                self.assertEqual(request(original_service.TOKEN_CREDENTIAL_PATH, token_request)[0],
                                 404)
                self.assertEqual(request(original_service.ROOT_FLAG_UPDATE_PATH, claim)[0], 404)
                connection = http.client.HTTPConnection(*server.server_address, timeout=5)
                connection.request("GET", original_service.TEMPORARY_CREDENTIAL_PATH)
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
            self.assertEqual(original_service.test_save_request(
                db, original_service.SAVE_CHECK_PATH, {"user_id": "1"}), {"result": 1})


if __name__ == "__main__":
    unittest.main()
