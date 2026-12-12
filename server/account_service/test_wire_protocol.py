import base64
import unittest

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


if __name__ == "__main__":
    unittest.main()
