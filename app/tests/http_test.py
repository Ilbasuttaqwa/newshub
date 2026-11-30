import unittest
import time
from unittest.mock import Mock, patch

from app import create_app
from app.services.http import SafeHTTPError, safe_get


def make_response(
    status=200, *, content=b"ok", headers=None, url="https://newsapi.org/v2/test"
):
    response = Mock()
    response.status_code = status
    response.content = content
    response.headers = headers or {}
    response.url = url
    response.iter_content.return_value = [content] if content else []
    return response


class SafeHTTPTest(unittest.TestCase):
    def setUp(self):
        self.app = create_app(
            {
                "TESTING": True,
                "HTTP_MAX_RESPONSE_BYTES": 4,
                "HTTP_MAX_RETRIES": 2,
                "HTTP_RETRY_BACKOFF": 0.1,
                "HTTP_MAX_RETRY_AFTER_SECONDS": 2,
                "AGGREGATOR_USER_AGENT": (
                    "NewsHubBot/1.0 (+https://example.test/bot; "
                    "ops@example.test)"
                ),
                "AGGREGATOR_CONTACT_EMAIL": "ops@example.test",
            }
        )
        self.context = self.app.app_context()
        self.context.push()
        self.addCleanup(self.context.pop)
        self.resolve_host = patch(
            "app.services.http._resolve_public_host"
        )
        self.resolve_host.start()
        self.addCleanup(self.resolve_host.stop)

    @patch("app.services.http.requests.get")
    def test_sends_bounded_request_with_allowlisted_host_and_user_agent(self, get):
        get.return_value = make_response()

        response = safe_get(
            "https://newsapi.org/v2/test",
            allowed_hosts={"newsapi.org"},
            params={"q": "news"},
        )

        self.assertEqual(response.content, b"ok")
        self.assertEqual(get.call_args.kwargs["timeout"], (3.05, 10))
        self.assertFalse(get.call_args.kwargs["allow_redirects"])
        self.assertTrue(get.call_args.kwargs["stream"])
        self.assertEqual(
            get.call_args.kwargs["headers"]["User-Agent"], "NewsHub/1.0"
        )

    @patch("app.services.http.requests.get")
    def test_rejects_private_ip_and_unlisted_host_before_request(self, get):
        self.resolve_host.stop()
        with self.assertRaisesRegex(SafeHTTPError, "IP yang tidak publik"):
            safe_get("http://127.0.0.1/", allowed_hosts={"127.0.0.1"})

        with self.assertRaisesRegex(SafeHTTPError, "Host URL upstream"):
            safe_get("https://example.org/", allowed_hosts={"newsapi.org"})

        get.assert_not_called()

    @patch("app.services.http.requests.get")
    def test_rejects_dns_resolution_to_private_address(self, get):
        self.resolve_host.stop()
        with patch(
            "app.services.http.socket.getaddrinfo",
            return_value=[
                (2, 1, 6, "", ("10.0.0.4", 443)),
            ],
        ):
            with self.assertRaisesRegex(SafeHTTPError, "IP yang tidak publik"):
                safe_get("https://newsapi.org/v2/test", allowed_hosts={"newsapi.org"})

        get.assert_not_called()

    @patch("app.services.http.requests.get")
    def test_validates_each_redirect_host(self, get):
        get.return_value = make_response(
            302, headers={"Location": "https://example.org/private"}
        )

        with self.assertRaisesRegex(SafeHTTPError, "Host URL upstream"):
            safe_get("https://newsapi.org/v2/test", allowed_hosts={"newsapi.org"})

        self.assertEqual(get.call_count, 1)

    @patch("app.services.http.requests.get")
    def test_follows_redirects_only_within_allowlist(self, get):
        get.side_effect = [
            make_response(302, headers={"Location": "/v2/next"}),
            make_response(url="https://newsapi.org/v2/next"),
        ]

        response = safe_get("https://newsapi.org/v2/test", allowed_hosts={"newsapi.org"})

        self.assertEqual(response.url, "https://newsapi.org/v2/next")
        self.assertEqual(get.call_count, 2)

    @patch("app.services.http.requests.get")
    def test_spaces_aggregator_redirects_by_at_least_one_second(self, get):
        request_starts = []

        def response_for_request(*args, **kwargs):
            request_starts.append(
                (args[0], time.monotonic(), kwargs["allow_redirects"])
            )
            if len(request_starts) == 1:
                return make_response(302, headers={"Location": "/v2/next"})
            return make_response(url="https://newsapi.org/v2/next")

        get.side_effect = response_for_request

        safe_get(
            "https://newsapi.org/v2/test",
            allowed_hosts={"newsapi.org"},
            aggregator=True,
        )

        self.assertEqual(request_starts[0][0], "https://newsapi.org/v2/test")
        self.assertFalse(request_starts[0][2])
        self.assertGreaterEqual(request_starts[1][1] - request_starts[0][1], 1)

    @patch("app.services.http.requests.get")
    def test_spaces_consecutive_aggregator_calls(self, get):
        request_starts = []

        def response_for_request(*args, **kwargs):
            request_starts.append((args[0], time.monotonic(), kwargs["stream"]))
            return make_response()

        get.side_effect = response_for_request

        for _ in range(2):
            safe_get(
                "https://newsapi.org/v2/test",
                allowed_hosts={"newsapi.org"},
                aggregator=True,
            )

        self.assertEqual(get.call_count, 2)
        self.assertEqual(request_starts[0][0], request_starts[1][0])
        self.assertTrue(request_starts[0][2])
        self.assertGreaterEqual(request_starts[1][1] - request_starts[0][1], 1)

    @patch("app.services.http.requests.get")
    def test_limits_response_size_before_and_during_streaming(self, get):
        get.return_value = make_response(
            headers={"Content-Length": "5"}, content=b"12345"
        )
        with self.assertRaisesRegex(SafeHTTPError, "melampaui batas"):
            safe_get("https://newsapi.org/v2/test", allowed_hosts={"newsapi.org"})

        oversized = make_response(content=b"12345")
        get.return_value = oversized
        with self.assertRaisesRegex(SafeHTTPError, "melampaui batas"):
            safe_get("https://newsapi.org/v2/test", allowed_hosts={"newsapi.org"})

    @patch("app.services.http.time.sleep")
    @patch("app.services.http.requests.get")
    def test_retries_503_and_caps_retry_after(self, get, sleep):
        get.side_effect = [
            make_response(503, headers={"Retry-After": "30"}),
            make_response(),
        ]

        response = safe_get("https://newsapi.org/v2/test", allowed_hosts={"newsapi.org"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(get.call_count, 2)
        sleep.assert_called_once_with(2)

    @patch("app.services.http.requests.get")
    def test_caps_configured_timeout_to_ten_seconds(self, get):
        self.app.config["HTTP_TIMEOUT"] = (20, 30)
        get.return_value = make_response()

        safe_get("https://newsapi.org/v2/test", allowed_hosts={"newsapi.org"})

        self.assertEqual(get.call_args.kwargs["timeout"], (10, 10))

    @patch("app.services.http.requests.get")
    def test_supports_short_per_request_timeout_and_retry_budget(self, get):
        get.return_value = make_response()

        safe_get(
            "https://newsapi.org/v2/test",
            allowed_hosts={"newsapi.org"},
            timeout=(2, 4),
            max_retries=0,
        )

        self.assertEqual(get.call_args.kwargs["timeout"], (2, 4))

    @patch("app.services.http.requests.get")
    def test_aggregator_requires_contact_in_user_agent(self, get):
        self.app.config["AGGREGATOR_USER_AGENT"] = "NewsHubBot/1.0"

        with self.assertRaisesRegex(SafeHTTPError, "mencantumkan kontak"):
            safe_get(
                "https://newsapi.org/v2/test",
                allowed_hosts={"newsapi.org"},
                aggregator=True,
            )

        get.assert_not_called()

    def test_decodes_response_text_and_json(self):
        from app.services.http import HTTPResponse

        response = HTTPResponse(
            status_code=200,
            url="https://newsapi.org/v2/test",
            headers={"Content-Type": "application/json; charset=utf-8"},
            content=b'{"ok": true}',
        )

        self.assertEqual(response.text, '{"ok": true}')
        self.assertEqual(response.json(), {"ok": True})


if __name__ == "__main__":
    unittest.main()
