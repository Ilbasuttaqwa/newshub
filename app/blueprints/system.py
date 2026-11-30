from xml.etree import ElementTree
from pathlib import Path

from flask import Blueprint, Response, current_app, jsonify, request, send_file, url_for
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from ..services.aggregator.catalog import latest_public_items
from ..extensions import db

SITEMAP_NAMESPACE = "http://www.sitemaps.org/schemas/sitemap/0.9"
system = Blueprint("system", __name__)


@system.get("/health")
def health():
    try:
        db.session.execute(text("SELECT 1"))
    except SQLAlchemyError:
        current_app.logger.exception("Database health check failed.")
        return jsonify(status="unavailable", database="unavailable"), 503
    return jsonify(status="ok", database="ok")


@system.get("/robots.txt")
def robots_txt():
    return Response(
        "User-agent: *\nDisallow: /admin\nDisallow: /api/cron/\n"
        f"Sitemap: {_site_url()}/sitemap.xml\n",
        mimetype="text/plain",
    )


@system.get("/sitemap.xml")
def sitemap():
    root = ElementTree.Element(f"{{{SITEMAP_NAMESPACE}}}urlset")
    endpoints = (
        "news.home",
        "news.headlines",
        "news.articles",
        "news.sources",
        "news.business",
        "news.tech",
        "news.entertainment",
        "news.science",
        "news.sports",
        "news.health",
        "news.contact",
        "news.takedown",
    )
    for endpoint in endpoints:
        node = ElementTree.SubElement(
            root, f"{{{SITEMAP_NAMESPACE}}}url"
        )
        ElementTree.SubElement(
            node, f"{{{SITEMAP_NAMESPACE}}}loc"
        ).text = f"{_site_url()}{url_for(endpoint)}"
    return Response(
        ElementTree.tostring(root, encoding="utf-8", xml_declaration=True),
        mimetype="application/xml",
    )


@system.get("/feed.xml")
def rss_feed():
    root = ElementTree.Element("rss", version="2.0")
    channel = ElementTree.SubElement(root, "channel")
    ElementTree.SubElement(channel, "title").text = "NewsHub — Ringkasan berita"
    ElementTree.SubElement(channel, "link").text = _site_url()
    ElementTree.SubElement(channel, "description").text = (
        "Ringkasan singkat dengan tautan ke sumber berita asli."
    )
    for article in latest_public_items(limit=50):
        item = ElementTree.SubElement(channel, "item")
        ElementTree.SubElement(item, "title").text = article.title
        ElementTree.SubElement(item, "link").text = article.url
        ElementTree.SubElement(item, "guid", isPermaLink="true").text = article.url
        ElementTree.SubElement(item, "description").text = article.summary
        if article.published_at:
            ElementTree.SubElement(item, "pubDate").text = (
                article.published_at.strftime("%a, %d %b %Y %H:%M:%S %z")
            )
        ElementTree.SubElement(item, "source").text = article.source.name
    return Response(
        ElementTree.tostring(root, encoding="utf-8", xml_declaration=True),
        mimetype="application/rss+xml",
    )


@system.get("/favicon.ico")
def favicon():
    return send_file(
        Path(current_app.root_path).parent / "favicon.ico",
        mimetype="image/vnd.microsoft.icon",
    )


def _site_url() -> str:
    configured_url = current_app.config.get("SITE_URL", "").rstrip("/")
    return configured_url or request.url_root.rstrip("/")
