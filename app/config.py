import os


class Config:
    NEWS_API_KEY = os.getenv("NEWS_API_KEY", "")
    DEBUG = os.getenv("FLASK_DEBUG", "").lower() == "true"
