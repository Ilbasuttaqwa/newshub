import os
from datetime import datetime

import click
from dotenv import load_dotenv
from flask import Flask, current_app, render_template
from werkzeug.middleware.proxy_fix import ProxyFix

from .admin_auth import AdminUser
from .config import load_config, validate_config
from .detik_scraper import DetikScraperError
from .extensions import cache, csrf, db, limiter, login_manager, migrate
from .request import NewsAPIError


def create_app(test_config=None, *, config_name=None):
    load_dotenv()
    environment = (config_name or os.getenv("APP_ENV", "development")).lower()
    if (
        config_name is None
        and not os.getenv("APP_ENV")
        and test_config
        and test_config.get("TESTING")
    ):
        environment = "testing"

    app = Flask(
        __name__,
        static_folder="../public/static",
        static_url_path="/static",
    )
    app.config.from_mapping(load_config(environment))
    if test_config is not None:
        app.config.update(test_config)
    app.config["APP_ENV"] = environment
    validate_config(app.config)
    if app.config.get("PROXY_FIX_ENABLED"):
        app.wsgi_app = ProxyFix(
            app.wsgi_app,
            x_for=1,
            x_proto=1,
            x_host=0,
            x_port=0,
            x_prefix=0,
        )
    cache.init_app(app)
    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    limiter.init_app(app)

    @login_manager.user_loader
    def load_admin_user(user_id):
        username = current_app.config.get("ADMIN_USERNAME", "")
        if username and user_id == username:
            return AdminUser(username)
        return None

    csrf.init_app(app)

    from .blueprints.admin import admin
    from .blueprints.cron import cron
    from .blueprints.system import system
    from .views import news

    app.register_blueprint(news)
    app.register_blueprint(system)
    app.register_blueprint(admin)
    app.register_blueprint(cron)

    @app.cli.group("aggregator")
    def aggregator_cli():
        """Manage RSS aggregation tasks."""

    @aggregator_cli.command("fetch")
    @click.option("--source", "source_id", type=click.IntRange(min=1))
    def fetch_aggregator_sources(source_id):
        from .services.aggregator.ingest import fetch_due_sources, fetch_source

        results = (
            [fetch_source(source_id, force=True)]
            if source_id is not None
            else fetch_due_sources()
        )
        if not results:
            click.echo("Tidak ada sumber yang perlu diambil.")
            return
        for result in results:
            click.echo(f"Sumber {result.source_id}: {result.status} - {result.message}")
        if any(
            result.status in {"error", "robots_blocked", "not_found"}
            for result in results
        ):
            raise click.ClickException("Pengambilan satu atau lebih sumber gagal.")

    if app.testing:
        with app.app_context():
            db.create_all()

    @app.context_processor
    def inject_current_year():
        return {"current_year": datetime.now().year}

    @app.after_request
    def add_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault(
            "Referrer-Policy", "strict-origin-when-cross-origin"
        )
        response.headers.setdefault(
            "Permissions-Policy",
            "camera=(), microphone=(), geolocation=()",
        )
        response.headers.setdefault("X-Permitted-Cross-Domain-Policies", "none")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; base-uri 'self'; object-src 'none'; "
            "frame-ancestors 'none'; form-action 'self'; "
            "img-src 'self' https: data:; "
            "style-src 'self'; script-src 'self'; connect-src 'self'",
        )
        if app.config.get("SESSION_COOKIE_SECURE"):
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        return response

    @app.errorhandler(NewsAPIError)
    def handle_news_api_error(error):
        app.logger.warning("NewsAPI request failed: %s", error)
        return (
            render_template(
                "error.html",
                message="Layanan berita sedang mengalami gangguan. Silakan coba lagi nanti.",
            ),
            503,
        )

    @app.errorhandler(DetikScraperError)
    def handle_detik_scraper_error(error):
        app.logger.warning("Detik headline request failed: %s", error)
        return (
            render_template(
                "error.html",
                message="Layanan berita sedang mengalami gangguan. Silakan coba lagi nanti.",
            ),
            503,
        )

    @app.errorhandler(404)
    def handle_not_found(error):
        app.logger.debug("Serving custom HTTP %s response.", error.code)
        return (
            render_template(
                "errors/404.html",
                page_title="Halaman tidak ditemukan",
                meta_description="Halaman yang diminta tidak tersedia.",
            ),
            404,
        )

    @app.errorhandler(500)
    def handle_internal_error(error):
        app.logger.error("Unhandled application error: %s", error.name)
        return (
            render_template(
                "errors/500.html",
                page_title="Gangguan layanan",
                meta_description="Layanan mengalami gangguan sementara.",
            ),
            500,
        )

    @app.errorhandler(429)
    def handle_rate_limit_exceeded(error):
        app.logger.info("Request rate limit exceeded: %s", error.description)
        return (
            render_template(
                "errors/429.html",
                page_title="Terlalu banyak permintaan",
                meta_description="Tunggu sebentar sebelum mencoba lagi.",
            ),
            429,
        )

    return app


app = create_app()
