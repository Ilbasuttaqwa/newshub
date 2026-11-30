import re
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from flask import abort
from sqlalchemy import select
from werkzeug.security import generate_password_hash

from app import create_app
from app.blueprints.admin import _safe_next_url
from app.extensions import db
from app.models import ExternalItem, Source, TakedownRequest
from app.services.aggregator.ingest import FetchResult


class PhaseFourRoutesTest(unittest.TestCase):
    def setUp(self):
        self.app = create_app(
            {
                "TESTING": True,
                "ADMIN_USERNAME": "test-admin",
                "ADMIN_PASSWORD_HASH": generate_password_hash("test-only-password"),
                "CRON_SECRET": "cron-test-secret",
                "SITE_URL": "https://newshub.example.test",
                "CONTACT_EMAIL": "contact@example.test",
            }
        )
        self.client = self.app.test_client()
        self.context = self.app.app_context()
        self.context.push()
        self.addCleanup(self.context.pop)
        db.session.remove()
        db.drop_all()
        db.create_all()
        self.addCleanup(db.drop_all)
        self.addCleanup(db.session.remove)

    def csrf_token(self, path: str) -> str:
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        match = re.search(
            rb'<input[^>]*name="csrf_token"[^>]*value="([^"]+)"',
            response.data,
        )
        self.assertIsNotNone(match)
        return match.group(1).decode()

    def login(self):
        token = self.csrf_token("/admin/login")
        return self.client.post(
            "/admin/login",
            data={
                "csrf_token": token,
                "username": "test-admin",
                "password": "test-only-password",
            },
            follow_redirects=True,
        )

    def add_public_item(self, index: int = 1, *, category="technology"):
        source = db.session.execute(
            select(Source).where(
                Source.feed_url == "https://publisher.example.test/rss"
            )
        ).scalar_one_or_none()
        if source is None:
            source = Source(
                name="Penerbit uji",
                homepage_url="https://publisher.example.test/",
                feed_url="https://publisher.example.test/rss",
                permission_verified=True,
                robots_allowed=True,
                enabled=True,
            )
            db.session.add(source)
            db.session.flush()
        item = ExternalItem(
            source_id=source.id,
            title=f"Berita teknologi {index}",
            summary="Ringkasan singkat.",
            url=f"https://publisher.example.test/story-{index}",
            url_hash=f"{index:064x}",
            author="Redaksi",
            category=category,
            published_at=datetime.now(timezone.utc),
        )
        db.session.add(item)
        db.session.commit()
        return source, item

    def test_public_aggregator_search_category_and_source_pages(self):
        self.add_public_item()

        aggregate = self.client.get("/agregat")
        search = self.client.get("/search?q=teknologi")
        category = self.client.get("/category/tech")
        sources = self.client.get("/sources")

        for response in (aggregate, search, category, sources):
            self.assertEqual(response.status_code, 200)
        self.assertIn(b"Berita teknologi 1", aggregate.data)
        self.assertIn(b"noindex,follow", aggregate.data)
        self.assertIn(b"Berita teknologi 1", search.data)
        self.assertIn(b"Berita teknologi 1", category.data)
        self.assertIn(b"Penerbit uji", sources.data)
        self.assertIn(b'rel="noopener noreferrer"', aggregate.data)

    def test_aggregator_paginates_and_validates_search_parameters(self):
        for index in range(1, 22):
            self.add_public_item(index)

        page = self.client.get("/agregat")
        invalid_page = self.client.get("/agregat?page=not-a-number")
        invalid_category = self.client.get("/agregat?category=untrusted")
        empty_page = self.client.get("/agregat?page=3")
        long_search = self.client.get(f"/search?q={'x' * 101}")

        self.assertEqual(page.status_code, 200)
        self.assertIn(b"Berikutnya", page.data)
        self.assertEqual(invalid_page.status_code, 400)
        self.assertEqual(invalid_category.status_code, 400)
        self.assertEqual(empty_page.status_code, 404)
        self.assertEqual(long_search.status_code, 400)

    def test_unverified_or_disabled_sources_are_not_public(self):
        source = Source(
            name="Belum disetujui",
            homepage_url="https://publisher.example.test/",
            feed_url="https://publisher.example.test/rss",
            permission_verified=False,
            enabled=True,
        )
        db.session.add(source)
        db.session.flush()
        db.session.add(
            ExternalItem(
                source_id=source.id,
                title="Tidak boleh tampil",
                summary="",
                url="https://publisher.example.test/private",
                url_hash="b" * 64,
            )
        )
        db.session.commit()

        response = self.client.get("/agregat")

        self.assertEqual(response.status_code, 200)
        self.assertNotIn(b"Tidak boleh tampil", response.data)

    def test_admin_requires_login_and_csrf(self):
        unauthorized = self.client.get("/admin/sources")
        missing_csrf = self.client.post(
            "/admin/login",
            data={"username": "test-admin", "password": "test-only-password"},
        )

        self.assertEqual(unauthorized.status_code, 302)
        self.assertIn("/admin/login", unauthorized.headers["Location"])
        self.assertEqual(missing_csrf.status_code, 400)
        self.assertEqual(self.login().status_code, 200)
        self.assertEqual(self.client.get("/admin/sources").status_code, 200)

    def test_admin_login_rejects_external_and_backslash_next_urls(self):
        self.assertIsNone(_safe_next_url("//evil.example.test"))
        self.assertIsNone(_safe_next_url("/\\evil.example.test"))
        client = self.app.test_client()
        response = client.get(
            "/admin/login", query_string={"next": "//evil.example.test"}
        )
        match = re.search(
            rb'<input[^>]*name="csrf_token"[^>]*value="([^"]+)"',
            response.data,
        )
        self.assertIsNotNone(match)
        login = client.post(
            "/admin/login",
            query_string={"next": "//evil.example.test"},
            data={
                "csrf_token": match.group(1).decode(),
                "username": "test-admin",
                "password": "test-only-password",
            },
        )
        self.assertEqual(login.status_code, 302)
        self.assertEqual(login.headers["Location"], "/admin/sources")

    def test_admin_creates_sources_disabled_by_default_and_can_takedown(self):
        self.login()
        token = self.csrf_token("/admin/sources/new")
        response = self.client.post(
            "/admin/sources/new",
            data={
                "csrf_token": token,
                "name": "Penerbit baru",
                "homepage_url": "https://newpublisher.example.test/",
                "feed_url": "https://newpublisher.example.test/rss",
                "tos_url": "",
                "license_notes": "",
                "fetch_interval_minutes": "30",
            },
            follow_redirects=True,
        )
        source = db.session.execute(
            select(Source).where(Source.name == "Penerbit baru")
        ).scalar_one()

        self.assertEqual(response.status_code, 200)
        self.assertFalse(source.enabled)
        self.assertFalse(source.permission_verified)

        self.add_public_item()
        source = db.session.execute(
            select(Source).where(Source.name == "Penerbit uji")
        ).scalar_one()
        token = self.csrf_token("/admin/sources")
        response = self.client.post(
            f"/admin/sources/{source.id}/takedown",
            data={"csrf_token": token},
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(source.enabled)
        self.assertEqual(source.items, [])
        self.assertIn(b"1 item dihapus", response.data)

    def test_public_takedown_form_validates_and_stores_request(self):
        token = self.csrf_token("/permintaan-penghapusan")
        invalid = self.client.post(
            "/permintaan-penghapusan",
            data={
                "csrf_token": token,
                "contact_email": "bukan-email",
                "item_url": "javascript:alert(1)",
                "reason": "Mohon tinjau konten ini.",
            },
        )
        self.assertEqual(invalid.status_code, 200)
        self.assertIn(b"Masukkan alamat email yang valid", invalid.data)

        token = self.csrf_token("/permintaan-penghapusan")
        accepted = self.client.post(
            "/permintaan-penghapusan",
            data={
                "csrf_token": token,
                "contact_email": "reader@example.test",
                "item_url": "https://publisher.example.test/story?utm_source=x#top",
                "reason": "Mohon tinjau ringkasan berita ini.",
            },
        )
        saved = db.session.execute(select(TakedownRequest)).scalar_one()

        self.assertEqual(accepted.status_code, 200)
        self.assertIn(b"Permintaan tercatat", accepted.data)
        self.assertEqual(saved.item_url, "https://publisher.example.test/story")

    def test_contact_page_shows_configured_contact(self):
        response = self.client.get("/kontak")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"contact@example.test", response.data)

    def test_admin_source_management_and_moderation_routes(self):
        self.login()
        source, item = self.add_public_item()
        edit_path = f"/admin/sources/{source.id}/edit"
        token = self.csrf_token(edit_path)
        edited = self.client.post(
            edit_path,
            data={
                "csrf_token": token,
                "name": "Penerbit diperbarui",
                "homepage_url": "https://publisher.example.test/",
                "feed_url": "https://publisher.example.test/new-rss",
                "tos_url": "",
                "license_notes": "",
                "fetch_interval_minutes": "30",
            },
            follow_redirects=True,
        )
        self.assertEqual(edited.status_code, 200)
        self.assertEqual(source.name, "Penerbit diperbarui")
        self.assertFalse(source.enabled)
        self.assertFalse(source.permission_verified)
        self.assertFalse(source.robots_allowed)
        self.assertIn(b"harus diverifikasi ulang", edited.data)

        with patch(
            "app.blueprints.admin.fetch_source",
            return_value=FetchResult(source.id, "tested", "Feed dapat dibaca.", 0),
        ):
            token = self.csrf_token("/admin/sources")
            tested = self.client.post(
                f"/admin/sources/{source.id}/test",
                data={"csrf_token": token},
                follow_redirects=True,
            )
        self.assertEqual(tested.status_code, 200)

        source.permission_verified = True
        db.session.commit()
        token = self.csrf_token("/admin/sources")
        toggled = self.client.post(
            f"/admin/sources/{source.id}/toggle",
            data={"csrf_token": token},
            follow_redirects=True,
        )
        self.assertEqual(toggled.status_code, 200)
        self.assertTrue(source.enabled)
        self.assertEqual(self.client.get("/admin/fetch-logs").status_code, 200)
        self.assertEqual(self.client.get("/admin/takedown-requests").status_code, 200)

        request = TakedownRequest(
            contact_email="reader@example.test",
            item_url=item.url,
            reason="Mohon tinjau berita ini.",
        )
        db.session.add(request)
        db.session.commit()
        token = self.csrf_token("/admin/takedown-requests")
        resolved = self.client.post(
            f"/admin/takedown-requests/{request.id}/resolve",
            data={"csrf_token": token},
            follow_redirects=True,
        )
        self.assertEqual(resolved.status_code, 200)
        self.assertEqual(request.status, "resolved")
        self.assertIsNone(db.session.get(ExternalItem, item.id))
        self.assertFalse(source.enabled)

        source, item = self.add_public_item(index=2)
        token = self.csrf_token("/admin/takedown-requests")
        removed = self.client.post(
            f"/admin/items/{item.id}/remove",
            data={"csrf_token": token},
            follow_redirects=True,
        )
        self.assertEqual(removed.status_code, 200)
        self.assertIsNone(db.session.get(ExternalItem, item.id))
        token = self.csrf_token("/admin/sources")
        logged_out = self.client.post(
            "/admin/logout",
            data={"csrf_token": token},
            follow_redirects=True,
        )
        self.assertEqual(logged_out.status_code, 200)
        self.assertIn(b"Masuk admin", logged_out.data)

    def test_cron_requires_bearer_secret_and_runs_without_csrf_token(self):
        unauthorized = self.client.post("/api/cron/fetch-feeds")
        unauthorized_get = self.client.get("/api/cron/fetch-feeds")
        incorrect = self.client.post(
            "/api/cron/fetch-feeds",
            headers={"Authorization": "Bearer incorrect-secret"},
        )
        unauthorized_cleanup = self.client.post("/api/cron/cleanup")
        incorrect_cleanup = self.client.get(
            "/api/cron/cleanup",
            headers={"Authorization": "Bearer incorrect-secret"},
        )
        authorized = self.client.post(
            "/api/cron/fetch-feeds",
            headers={"Authorization": "Bearer cron-test-secret"},
        )
        authorized_get = self.client.get(
            "/api/cron/fetch-feeds",
            headers={"Authorization": "Bearer cron-test-secret"},
        )
        cleanup = self.client.post(
            "/api/cron/cleanup",
            headers={"Authorization": "Bearer cron-test-secret"},
        )
        cleanup_get = self.client.get(
            "/api/cron/cleanup",
            headers={"Authorization": "Bearer cron-test-secret"},
        )

        self.assertEqual(unauthorized.status_code, 401)
        self.assertEqual(unauthorized_get.status_code, 401)
        self.assertEqual(incorrect.status_code, 401)
        self.assertEqual(unauthorized_cleanup.status_code, 401)
        self.assertEqual(incorrect_cleanup.status_code, 401)
        self.assertEqual(authorized.status_code, 200)
        self.assertEqual(authorized.json["processed"], 0)
        self.assertEqual(authorized_get.status_code, 200)
        self.assertEqual(cleanup.status_code, 200)
        self.assertEqual(cleanup_get.status_code, 200)

    def test_aggregator_cli_fetches_due_or_selected_source(self):
        runner = self.app.test_cli_runner()
        result = FetchResult(3, "success", "Feed berhasil diperbarui.", 2)

        with (
            patch(
                "app.services.aggregator.ingest.fetch_due_sources",
                return_value=[result],
            ) as fetch_due,
            patch(
                "app.services.aggregator.ingest.fetch_source",
                return_value=result,
            ) as fetch_source,
        ):
            due_result = runner.invoke(args=["aggregator", "fetch"])
            selected_result = runner.invoke(
                args=["aggregator", "fetch", "--source", "3"]
            )

        self.assertEqual(due_result.exit_code, 0)
        self.assertIn("Sumber 3: success", due_result.output)
        fetch_due.assert_called_once_with()
        self.assertEqual(selected_result.exit_code, 0)
        fetch_source.assert_called_once_with(3, force=True)

    def test_robots_sitemap_rss_and_custom_404(self):
        self.add_public_item()
        robots = self.client.get("/robots.txt")
        sitemap = self.client.get("/sitemap.xml")
        feed = self.client.get("/feed.xml")
        missing = self.client.get("/does-not-exist")

        self.assertEqual(robots.status_code, 200)
        self.assertIn(b"Disallow: /admin", robots.data)
        self.assertEqual(sitemap.status_code, 200)
        self.assertIn(b"https://newshub.example.test/", sitemap.data)
        self.assertIn(b"https://newshub.example.test/category/business", sitemap.data)
        self.assertEqual(feed.status_code, 200)
        self.assertIn(b"Ringkasan singkat.", feed.data)
        self.assertEqual(feed.mimetype, "application/rss+xml")
        self.assertEqual(missing.status_code, 404)
        self.assertIn(b"Halaman tidak ditemukan", missing.data)

    def test_custom_500_does_not_expose_exception_details(self):
        self.app.config["PROPAGATE_EXCEPTIONS"] = False

        @self.app.get("/test-internal-error")
        def fail_for_test():
            abort(500, description="sensitive internal details")

        response = self.client.get("/test-internal-error")

        self.assertEqual(response.status_code, 500)
        self.assertIn(b"Gangguan layanan", response.data)
        self.assertNotIn(b"sensitive internal details", response.data)


if __name__ == "__main__":
    unittest.main()
