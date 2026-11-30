import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from app import create_app
from app.extensions import db
from app.models import ExternalItem, Source, SourceFetchLog, TakedownRequest
from app.services.aggregator.ingest import (
    cleanup_old_items,
    fetch_due_sources,
    fetch_source,
)
from app.services.aggregator.parser import FeedParseError, normalize_article_url, parse_feed
from app.services.aggregator.robots import RobotsPolicy, check_robots
from app.services.http import HTTPResponse

FEED_URL = "https://news.example.test/rss"
ARTICLE_URL = "https://news.example.test/story"
RSS_XML = b"""<rss version="2.0">
<channel><item>
<title>Judul uji</title><link>https://news.example.test/story?utm_source=x#atas</link>
<description><![CDATA[<p>Ringkasan <strong>singkat</strong>.</p><script>buang()</script>]]></description>
<author>Reporter</author><category>technology</category>
<pubDate>Sun, 29 Nov 2026 08:30:00 +0700</pubDate>
<content:encoded xmlns:content="http://purl.org/rss/1.0/modules/content/">
ISI PENUH TIDAK BOLEH DISIMPAN
</content:encoded>
</item></channel></rss>"""


def make_source(**values):
    settings = {
        "name": "Sumber uji",
        "homepage_url": "https://news.example.test/",
        "feed_url": FEED_URL,
        "enabled": True,
        "permission_verified": True,
        "robots_checked_at": datetime.now(timezone.utc),
        "robots_allowed": True,
    }
    settings.update(values)
    source = Source(**settings)
    db.session.add(source)
    db.session.commit()
    return source


def make_response(status=200, *, content=RSS_XML, headers=None):
    return HTTPResponse(
        status_code=status,
        url=FEED_URL,
        headers=headers or {},
        content=content,
    )


class AggregatorTest(unittest.TestCase):
    def setUp(self):
        self.app = create_app(
            {
                "TESTING": True,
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
        db.create_all()
        self.addCleanup(db.drop_all)
        self.addCleanup(db.session.remove)

    def test_parser_strips_html_caps_summary_and_ignores_full_content(self):
        entries = parse_feed(RSS_XML)

        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].title, "Judul uji")
        self.assertEqual(entries[0].url, ARTICLE_URL)
        self.assertEqual(entries[0].summary, "Ringkasan singkat.")
        self.assertEqual(entries[0].category, "technology")
        self.assertNotIn("ISI PENUH", entries[0].summary)
        self.assertNotIn("buang", entries[0].summary)
        self.assertEqual(
            normalize_article_url(
                "https://news.example.test/story/?utm_campaign=x&keep=yes#top"
            ),
            "https://news.example.test/story?keep=yes",
        )

    def test_parser_supports_atom_and_rejects_malformed_xml(self):
        atom = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry>
        <title>Atom uji</title><link href="https://news.example.test/atom" />
        <summary>Ringkasan atom</summary><updated>2026-11-29T08:30:00Z</updated>
        </entry></feed>"""

        self.assertEqual(parse_feed(atom)[0].title, "Atom uji")
        with self.assertRaises(FeedParseError):
            parse_feed(b"<rss>")

    @patch("app.services.aggregator.robots.safe_get")
    def test_robots_policy_blocks_disallowed_feed_and_is_cached(self, safe_get_mock):
        safe_get_mock.return_value = HTTPResponse(
            status_code=200,
            url="https://news.example.test/robots.txt",
            headers={},
            content=b"User-agent: NewsHubBot\nDisallow: /rss\nCrawl-delay: 20\n",
        )

        first_policy = check_robots(FEED_URL)
        second_policy = check_robots(FEED_URL)

        self.assertFalse(first_policy.allowed)
        self.assertEqual(first_policy.crawl_delay, 20)
        self.assertEqual(second_policy.status, "checked")
        safe_get_mock.assert_called_once()
        self.assertEqual(safe_get_mock.call_args.kwargs["timeout"], (1, 3))
        self.assertEqual(safe_get_mock.call_args.kwargs["max_retries"], 1)
        self.assertEqual(
            safe_get_mock.call_args.kwargs["max_retry_after_seconds"], 2
        )

    @patch("app.services.aggregator.ingest.safe_get")
    def test_fetch_persists_only_metadata_and_updates_validators(self, safe_get_mock):
        source = make_source()
        safe_get_mock.return_value = make_response(
            headers={"ETag": '"v1"', "Last-Modified": "Sun, 29 Nov 2026 08:30:00 GMT"}
        )

        result = fetch_source(source.id)

        item = db.session.execute(db.select(ExternalItem)).scalar_one()
        self.assertEqual(result.status, "success")
        self.assertEqual(result.item_count, 1)
        self.assertEqual(item.summary, "Ringkasan singkat.")
        self.assertNotIn("ISI PENUH", item.summary)
        self.assertEqual(source.etag, '"v1"')
        self.assertEqual(source.last_modified, "Sun, 29 Nov 2026 08:30:00 GMT")
        self.assertTrue(safe_get_mock.call_args.kwargs["aggregator"])
        self.assertEqual(safe_get_mock.call_args.kwargs["timeout"], (1, 3))
        self.assertEqual(safe_get_mock.call_args.kwargs["max_retries"], 1)
        self.assertEqual(
            safe_get_mock.call_args.kwargs["max_retry_after_seconds"], 2
        )

    @patch("app.services.aggregator.ingest.safe_get")
    def test_fetch_deduplicates_and_uses_conditional_get_for_304(self, safe_get_mock):
        source = make_source(etag='"old"', last_modified="yesterday")
        safe_get_mock.side_effect = [
            make_response(),
            make_response(304, content=b""),
        ]

        first = fetch_source(source.id)
        source.last_fetched_at -= timedelta(minutes=31)
        db.session.commit()
        second = fetch_source(source.id)

        self.assertEqual(first.item_count, 1)
        self.assertEqual(second.status, "not_modified")
        self.assertEqual(db.session.execute(db.select(ExternalItem)).scalars().all().__len__(), 1)
        self.assertEqual(
            safe_get_mock.call_args_list[1].kwargs["headers"]["If-None-Match"],
            '"old"',
        )
        self.assertEqual(
            safe_get_mock.call_args_list[1].kwargs["headers"]["If-Modified-Since"],
            "yesterday",
        )

    @patch("app.services.aggregator.ingest.safe_get")
    def test_non_due_and_unverified_sources_never_fetch(self, safe_get_mock):
        source = make_source(last_fetched_at=datetime.now(timezone.utc))
        result = fetch_source(source.id)
        self.assertEqual(result.status, "not_due")

        source.permission_verified = False
        source.enabled = True
        db.session.commit()
        result = fetch_source(source.id, force=True)

        self.assertEqual(result.status, "skipped")
        self.assertFalse(source.enabled)
        safe_get_mock.assert_not_called()

    @patch("app.services.aggregator.ingest.safe_get")
    @patch("app.services.aggregator.ingest.check_robots")
    def test_robots_disallow_disables_source_before_feed_fetch(
        self, robots_mock, safe_get_mock
    ):
        source = make_source(robots_checked_at=None)
        robots_mock.return_value = RobotsPolicy(
            allowed=False,
            crawl_delay=None,
            checked_at=datetime.now(timezone.utc),
            status="checked",
        )

        result = fetch_source(source.id)

        self.assertEqual(result.status, "robots_blocked")
        self.assertFalse(source.enabled)
        safe_get_mock.assert_not_called()

    def test_cron_selects_only_due_enabled_verified_sources(self):
        make_source(name="Disabled", enabled=False)
        make_source(
            name="Unverified",
            feed_url="https://unverified.example.test/rss",
            permission_verified=False,
        )
        due_source = make_source(
            name="Due",
            feed_url="https://due.example.test/rss",
            robots_checked_at=datetime.now(timezone.utc),
        )

        with patch(
            "app.services.aggregator.ingest.fetch_source",
            return_value=None,
        ) as fetch_mock:
            results = fetch_due_sources()

        self.assertEqual(results, [None])
        fetch_mock.assert_called_once_with(due_source.id)

    def test_cleanup_removes_expired_items_and_takedown_requests(self):
        source = make_source()
        old_date = datetime.now(timezone.utc) - timedelta(days=100)
        db.session.add(
            ExternalItem(
                source_id=source.id,
                title="Lama",
                summary="",
                url=ARTICLE_URL,
                url_hash="a" * 64,
                fetched_at=old_date,
            )
        )
        db.session.add(
            TakedownRequest(
                contact_email="reader@example.test",
                item_url=ARTICLE_URL,
                reason="Permintaan penghapusan.",
                created_at=old_date,
            )
        )
        db.session.commit()

        deleted = cleanup_old_items(90)

        self.assertEqual(deleted, {"items": 1, "takedown_requests": 1})
        self.assertEqual(db.session.execute(db.select(ExternalItem)).all(), [])
        self.assertEqual(db.session.execute(db.select(TakedownRequest)).all(), [])
        self.assertEqual(db.session.execute(db.select(SourceFetchLog)).all(), [])


if __name__ == "__main__":
    unittest.main()
