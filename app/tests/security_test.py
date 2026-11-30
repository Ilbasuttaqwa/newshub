import re
import unittest

from flask import jsonify, request
from werkzeug.security import generate_password_hash

from app import create_app
from app.tests.config_test import valid_production_config


class ProductionSecurityTest(unittest.TestCase):
    def test_security_headers_are_present(self):
        app = create_app({"TESTING": True})

        response = app.test_client().get("/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response.headers["X-Frame-Options"], "DENY")
        self.assertIn(
            "frame-ancestors 'none'; form-action 'self'; img-src 'self' https: data:",
            response.headers["Content-Security-Policy"],
        )
        self.assertNotIn("Strict-Transport-Security", response.headers)

    def test_production_uses_proxy_headers_and_hsts(self):
        app = create_app(
            config_name="production",
            test_config=valid_production_config(
                RATELIMIT_ENABLED=False,
            ),
        )

        @app.get("/test-proxy-context")
        def proxy_context():
            return jsonify(remote_addr=request.remote_addr, scheme=request.scheme)

        response = app.test_client().get(
            "/test-proxy-context",
            headers={
                "X-Forwarded-For": "203.0.113.8",
                "X-Forwarded-Proto": "https",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["remote_addr"], "203.0.113.8")
        self.assertEqual(response.json["scheme"], "https")
        self.assertEqual(
            response.headers["Strict-Transport-Security"],
            "max-age=31536000",
        )

    def test_admin_login_is_rate_limited(self):
        app = create_app(
            {
                "TESTING": True,
                "RATELIMIT_ENABLED": True,
                "RATELIMIT_STORAGE_URI": "memory://",
                "ADMIN_USERNAME": "test-admin",
                "ADMIN_PASSWORD_HASH": generate_password_hash("test-only-password"),
            }
        )
        client = app.test_client()
        login_page = client.get("/admin/login")
        token = (
            re.search(
                rb'<input[^>]*name="csrf_token"[^>]*value="([^"]+)"',
                login_page.data,
            )
            .group(1)
            .decode()
        )

        responses = [
            client.post(
                "/admin/login",
                data={
                    "csrf_token": token,
                    "username": "test-admin",
                    "password": "wrong-password",
                },
            )
            for _ in range(6)
        ]

        self.assertEqual(
            [response.status_code for response in responses[:5]], [200] * 5
        )
        self.assertEqual(responses[5].status_code, 429)
        self.assertIn(b"Tunggu sebentar", responses[5].data)


if __name__ == "__main__":
    unittest.main()
