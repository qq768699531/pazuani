import unittest

from news_service import NEWS_PATH, route


class NewsServiceTests(unittest.TestCase):
    def test_get_news_returns_local_page_and_security_headers(self):
        response = route("GET", NEWS_PATH)

        self.assertIsNotNone(response)
        assert response is not None
        headers = dict(response.headers)
        self.assertEqual(response.status, 200)
        self.assertEqual(headers["Content-Type"], "text/html; charset=utf-8")
        self.assertEqual(headers["Content-Length"], str(len(response.body)))
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertIn("default-src 'none'", headers["Content-Security-Policy"])
        self.assertIn("ローカル実装".encode(), response.body)
        self.assertNotIn(b"http://", response.body.lower())
        self.assertNotIn(b"https://", response.body.lower())

    def test_other_methods_and_paths_are_not_claimed(self):
        self.assertIsNone(route("POST", NEWS_PATH))
        self.assertIsNone(route("GET", "/news/"))
        self.assertIsNone(route("GET", "/accounts"))
        self.assertIsNone(route("GET", "https://example.test/news"))

    def test_news_route_accepts_existing_url_format_parameters(self):
        response = route(
            "GET",
            "/news?id=17&device_os=android&ver_code=v63000",
        )

        self.assertIsNotNone(response)
        assert response is not None
        self.assertEqual(response.status, 200)


if __name__ == "__main__":
    unittest.main()
