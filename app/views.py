from flask import Blueprint, abort, current_app, render_template, request, url_for

from .detik_scraper import get_detik_articles
from .extensions import db, limiter
from .forms import TakedownRequestForm
from .models import TakedownRequest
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
from .services.aggregator.catalog import list_public_items, list_public_sources
from .services.aggregator.parser import normalize_article_url

news = Blueprint("news", __name__)


@news.get("/detik")
def detik_news():
    return render_template(
        "headlines.html",
        page_title="Headline Detik.com",
        page_intro="Judul dan ringkasan dari RSS Detik.com. Buka tautan untuk membaca di situs sumber.",
        meta_description="Ringkasan dari RSS Detik.com dengan tautan ke sumber asli.",
        page_robots="noindex,follow",
        articles=get_detik_articles(),
    )


@news.get("/")
def home():
    page_number = _page_number()
    articles, page_count = list_public_items(page=page_number)
    if page_number > max(page_count, 1):
        abort(404)
    if not articles and current_app.config["APP_ENV"] != "production":
        articles = publishedArticles()
        page_count = 1
    return render_template(
        "home.html",
        page_title="Berita terkini",
        page_intro="Ringkasan terbaru dari berbagai ruang redaksi.",
        meta_description="Ringkasan berita terbaru dari sumber yang telah diverifikasi.",
        articles=articles,
        pagination=_pagination(page_number, page_count, "news.home"),
    )


@news.get("/headlines")
def headlines():
    page_number = _page_number()
    articles, page_count = list_public_items(page=page_number)
    if page_number > max(page_count, 1):
        abort(404)
    if not articles and current_app.config["APP_ENV"] != "production":
        articles = topHeadlines()
        page_count = 1
    return render_template(
        "headlines.html",
        page_title="Headline utama",
        page_intro="Berita yang sedang menjadi perhatian hari ini.",
        meta_description="Headline terbaru dari sumber berita yang disetujui.",
        articles=articles,
        pagination=_pagination(page_number, page_count, "news.headlines"),
    )


@news.get("/articles")
def articles():
    page_number = _page_number()
    items, page_count = list_public_items(page=page_number)
    if page_number > max(page_count, 1):
        abort(404)
    if not items and current_app.config["APP_ENV"] != "production":
        items = randomArticles()
        page_count = 1
    return render_template(
        "articles.html",
        page_title="Jelajahi berita",
        page_intro="Temukan laporan dan sudut pandang dari berbagai sumber.",
        meta_description="Jelajahi ringkasan berita dari berbagai sumber terverifikasi.",
        articles=items,
        pagination=_pagination(page_number, page_count, "news.articles"),
    )


@news.get("/sources")
def sources():
    source_error = ""
    registered_sources = list_public_sources()
    available_sources = [
        {
            "name": source.name,
            "description": "RSS aktif; izin dan robots.txt telah diperiksa.",
            "url": source.homepage_url,
        }
        for source in registered_sources
    ]
    if not available_sources and current_app.config["APP_ENV"] != "production":
        try:
            available_sources = get_news_source()
        except NewsAPIError as error:
            current_app.logger.warning("NewsAPI request failed: %s", error)
            source_error = "Daftar sumber sementara tidak tersedia."

    return render_template(
        "sources.html",
        page_title="Sumber berita",
        page_intro="Jelajahi penerbit berita yang tersedia.",
        meta_description="Daftar penerbit dan sumber berita yang tersedia.",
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
    category = {
        "Bisnis": "business",
        "Teknologi": "technology",
        "Hiburan": "entertainment",
        "Sains": "science",
        "Olahraga": "sports",
        "Kesehatan": "health",
    }[title]
    page_number = _page_number()
    articles, page_count = list_public_items(
        page=page_number,
        category=category,
    )
    if page_number > max(page_count, 1):
        abort(404)
    if not articles and current_app.config["APP_ENV"] != "production":
        articles = fetch()
        page_count = 1
    return render_template(
        template,
        page_title=title,
        page_intro=intro,
        meta_description=intro,
        articles=articles,
        pagination=_pagination(
            page_number,
            page_count,
            request.endpoint,
        ),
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


AGGREGATE_CATEGORIES = (
    ("business", "Bisnis"),
    ("technology", "Teknologi"),
    ("entertainment", "Hiburan"),
    ("science", "Sains"),
    ("sports", "Olahraga"),
    ("health", "Kesehatan"),
)


def _page_number() -> int:
    value = request.args.get("page", "1")
    try:
        page_number = int(value)
    except ValueError:
        abort(400)
    if page_number < 1:
        abort(400)
    return page_number


def _pagination(page: int, total_pages: int, endpoint: str, **values):
    if total_pages <= 1:
        return None
    return {
        "page": page,
        "total_pages": total_pages,
        "previous_url": (
            url_for(endpoint, page=page - 1, **values) if page > 1 else None
        ),
        "next_url": (
            url_for(endpoint, page=page + 1, **values) if page < total_pages else None
        ),
    }


@news.get("/agregat")
def aggregate():
    page_number = _page_number()
    category = request.args.get("category", "").strip()
    allowed_categories = {value for value, _ in AGGREGATE_CATEGORIES}
    if category and category not in allowed_categories:
        abort(400)
    items, total_pages = list_public_items(page=page_number, category=category or None)
    if page_number > max(total_pages, 1):
        abort(404)
    return render_template(
        "aggregate.html",
        items=items,
        categories=AGGREGATE_CATEGORIES,
        selected_category=category,
        search_query="",
        page_title="Berita agregat",
        page_intro="Judul, ringkasan singkat, dan tautan ke penerbit asli.",
        meta_description="Ringkasan berita dengan atribusi dan tautan ke sumber asli.",
        page_robots="noindex,follow",
        canonical_url=_canonical_url(),
        pagination=_pagination(
            page_number,
            total_pages,
            "news.aggregate",
            category=category,
        ),
    )


@news.get("/search")
def search():
    query = request.args.get("q", "").strip()
    if len(query) > 100:
        abort(400)
    page_number = _page_number()
    items, total_pages = list_public_items(page=page_number, query=query or None)
    if page_number > max(total_pages, 1):
        abort(404)
    return render_template(
        "aggregate.html",
        items=items,
        categories=AGGREGATE_CATEGORIES,
        selected_category="",
        search_query=query,
        page_title="Hasil pencarian",
        page_intro=f"Hasil pencarian untuk “{query}”."
        if query
        else "Masukkan kata kunci untuk mencari ringkasan berita.",
        meta_description="Cari ringkasan berita dari sumber yang diverifikasi.",
        page_robots="noindex,follow",
        canonical_url=_canonical_url(),
        pagination=_pagination(
            page_number,
            total_pages,
            "news.search",
            q=query,
        ),
    )


@news.get("/kontak")
def contact():
    return render_template(
        "contact.html",
        page_title="Kontak",
        page_intro="Hubungi pengelola untuk pertanyaan atau masukan.",
        meta_description="Kontak dan informasi pengelola NewsHub.",
        contact_email=current_app.config.get("CONTACT_EMAIL", ""),
        canonical_url=_canonical_url(),
    )


@news.route("/permintaan-penghapusan", methods=["GET", "POST"])
@limiter.limit("5 per hour", methods=["POST"])
def takedown():
    form = TakedownRequestForm()
    submitted = False
    if form.validate_on_submit():
        try:
            item_url = normalize_article_url(form.item_url.data)
        except ValueError:
            form.item_url.errors.append("URL berita harus merupakan tautan publik.")
        else:
            db.session.add(
                TakedownRequest(
                    contact_email=form.contact_email.data.strip(),
                    item_url=item_url,
                    reason=form.reason.data.strip(),
                )
            )
            db.session.commit()
            submitted = True
            form = TakedownRequestForm()
    return render_template(
        "takedown.html",
        form=form,
        submitted=submitted,
        page_title="Permintaan penghapusan",
        page_intro="Ajukan peninjauan atas ringkasan atau tautan yang ditampilkan NewsHub.",
        meta_description="Ajukan takedown atau koreksi konten agregat.",
        canonical_url=_canonical_url(),
    )


def _canonical_url() -> str:
    site_url = current_app.config.get("SITE_URL", "").rstrip("/")
    if not site_url:
        site_url = request.url_root.rstrip("/")
    return f"{site_url}{request.path}"
