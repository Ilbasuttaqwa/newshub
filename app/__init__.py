import os
from datetime import datetime

from dotenv import load_dotenv
from flask import Flask, current_app, render_template

load_dotenv()

from .config import load_config, validate_config
from .admin_auth import AdminUser
from .detik_scraper import DetikScraperError
from .extensions import cache, csrf, db, login_manager, migrate
from .request import NewsAPIError


def create_app(test_config=None, *, config_name=None):
    environment = (config_name or os.getenv("APP_ENV", "development")).lower()
    if (
        config_name is None
        and not os.getenv("APP_ENV")
        and test_config
        and test_config.get("TESTING")
    ):
        environment = "testing"

    app = Flask(__name__)
    app.config.from_mapping(load_config(environment))
    if test_config is not None:
        app.config.update(test_config)
    app.config["APP_ENV"] = environment
    validate_config(app.config)
    cache.init_app(app)
    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)

    @login_manager.user_loader
    def load_admin_user(user_id):
        username = current_app.config.get("ADMIN_USERNAME", "")
        if username and user_id == username:
            return AdminUser(username)
        return None

    csrf.init_app(app)

    from .views import news
    from .blueprints.system import system

    app.register_blueprint(news)
    app.register_blueprint(system)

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

    return app


app = create_app()
