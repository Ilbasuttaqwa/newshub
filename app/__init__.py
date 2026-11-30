from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, send_file

load_dotenv()

from .config import Config
from .detik_scraper import DetikScraperError
from .request import NewsAPIError


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)

    from .views import news

    app.register_blueprint(news)

    @app.context_processor
    def inject_current_year():
        return {"current_year": datetime.now().year}

    @app.errorhandler(NewsAPIError)
    def handle_news_api_error(error):
        app.logger.warning("NewsAPI request failed: %s", error)
        return render_template("error.html", message=str(error)), 503

    @app.errorhandler(DetikScraperError)
    def handle_detik_scraper_error(error):
        app.logger.warning("Detik headline request failed: %s", error)
        return render_template("error.html", message=str(error)), 503

    @app.get("/health")
    def health():
        return jsonify(status="ok")

    @app.get("/favicon.ico")
    def favicon():
        return send_file(
            Path(app.root_path).parent / "favicon.ico",
            mimetype="image/vnd.microsoft.icon",
        )

    return app


app = create_app()
