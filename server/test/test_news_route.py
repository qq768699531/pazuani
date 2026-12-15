import io
import unittest
from types import SimpleNamespace
from unittest import mock

import app


class NewsRouteTests(unittest.TestCase):
    def handler(self, path, enabled=True, access=None):
        return SimpleNamespace(
            path=path,
            server=SimpleNamespace(original_test_enabled=enabled),
            local_access=mock.Mock(return_value=access),
            send_response=mock.Mock(),
            send_header=mock.Mock(),
            end_headers=mock.Mock(),
            respond=mock.Mock(),
            session_request=mock.Mock(),
            wfile=io.BytesIO(),
        )

    def test_news_and_session_use_same_handler(self):
        handler = self.handler("/news?id=17")
        app.AccountHandler.do_GET(handler)
        handler.send_response.assert_called_once_with(200)
        self.assertIn("ローカル実装".encode(), handler.wfile.getvalue())
        handler.path = "/api/v1/session"
        app.AccountHandler.do_GET(handler)
        handler.session_request.assert_called_once_with(False)

    def test_news_retains_access_restrictions(self):
        for enabled, access, status in ((False, None, 404), (True, 403, 403)):
            handler = self.handler("/news", enabled, access)
            app.AccountHandler.do_GET(handler)
            self.assertEqual(handler.respond.call_args.args[0], status)
            handler.send_response.assert_not_called()


if __name__ == "__main__":
    unittest.main()
