from flask import Blueprint, current_app, render_template

from .detik_scraper import DetikScraperError, get_detik_articles
from .request import (
    NewsAPIError,
    businessArticles,
    entArticles,
    get_news_source,
    healthArticles,
    publishedArticles,
    randomArticles,
    scienceArticles,
    sportArticles,
    techArticles,
    topHeadlines,
)

news = Blueprint("news", __name__)


@news.get("/detik")
def detik_news():
    return render_template(
        "headlines.html",
        page_title="Headline Detik.com",
        page_intro="Judul berita dari homepage publik Detik.com. Buka tautan untuk membaca di situs sumber.",
        articles=get_detik_articles(),
    )


@news.get("/")
def home():
    return render_template(
        "home.html",
        page_title="Berita terkini",
        page_intro="Ringkasan terbaru dari berbagai ruang redaksi.",
        articles=publishedArticles(),
    )


@news.get("/headlines")
def headlines():
    return render_template(
        "headlines.html",
        page_title="Headline utama",
        page_intro="Berita yang sedang menjadi perhatian hari ini.",
        articles=topHeadlines(),
    )


@news.get("/articles")
def articles():
    return render_template(
        "articles.html",
        page_title="Jelajahi berita",
        page_intro="Temukan laporan dan sudut pandang dari berbagai sumber.",
        articles=randomArticles(),
    )


@news.get("/sources")
def sources():
    source_error = ""
    try:
        available_sources = get_news_source()
    except NewsAPIError as error:
        current_app.logger.warning("NewsAPI request failed: %s", error)
        available_sources = []
        source_error = str(error)

    return render_template(
        "sources.html",
        page_title="Sumber berita",
        page_intro="Jelajahi penerbit berita yang tersedia.",
        sources=available_sources,
        source_error=source_error,
        publishers=[
            {
                "name": "Kompas.com",
                "description": "Kunjungi situs resmi Kompas.com.",
                "url": "https://www.kompas.com/",
            },
            {
                "name": "Tribun Jatim",
                "description": "Kunjungi situs resmi Tribun Jatim.",
                "url": "https://jatim.tribunnews.com/",
            },
        ],
    )


def _category_page(title, intro, fetch, template):
    return render_template(
        template,
        page_title=title,
        page_intro=intro,
        articles=fetch(),
    )


@news.get("/category/business")
def business():
    return _category_page(
        "Bisnis",
        "Pasar, perusahaan, dan perkembangan ekonomi.",
        businessArticles,
        "business.html",
    )


@news.get("/category/tech")
def tech():
    return _category_page(
        "Teknologi",
        "Inovasi, produk baru, dan perkembangan teknologi.",
        techArticles,
        "tech.html",
    )


@news.get("/category/entertainment")
def entertainment():
    return _category_page(
        "Hiburan",
        "Budaya, film, musik, dan cerita dari dunia hiburan.",
        entArticles,
        "entertainment.html",
    )


@news.get("/category/science")
def science():
    return _category_page(
        "Sains",
        "Riset dan penemuan yang mengubah cara kita memahami dunia.",
        scienceArticles,
        "science.html",
    )


@news.get("/category/sports")
def sports():
    return _category_page(
        "Olahraga",
        "Aksi terbaru, analisis, dan kabar dari dunia olahraga.",
        sportArticles,
        "sport.html",
    )


@news.get("/category/health")
def health():
    return _category_page(
        "Kesehatan",
        "Informasi seputar kesehatan, kedokteran, dan kebugaran.",
        healthArticles,
        "health.html",
    )
