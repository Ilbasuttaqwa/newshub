import hmac
from datetime import datetime, timezone
from urllib.parse import urlsplit

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash

from ..admin_auth import AdminUser
from ..extensions import db, limiter
from ..forms import AdminLoginForm, SourceForm
from ..models import ExternalItem, Source, SourceFetchLog, TakedownRequest
from ..services.aggregator.ingest import fetch_source
from ..services.aggregator.parser import normalize_article_url

admin = Blueprint("admin", __name__, url_prefix="/admin")


def _safe_next_url(value: str | None) -> str | None:
    if not value:
        return None
    parsed = urlsplit(value)
    if (
        parsed.scheme
        or parsed.netloc
        or not value.startswith("/")
        or value.startswith("//")
        or "\\" in value
        or any(ord(character) < 32 for character in value)
    ):
        return None
    return value


def _get_source(source_id: int) -> Source:
    source = db.session.get(Source, source_id)
    if source is None:
        abort(404)
    return source


@admin.route("/login", methods=["GET", "POST"])
@limiter.limit("5 per minute", methods=["POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("admin.sources"))

    form = AdminLoginForm()
    username = current_app.config.get("ADMIN_USERNAME", "")
    password_hash = current_app.config.get("ADMIN_PASSWORD_HASH", "")
    configured = bool(username and password_hash)
    status_code = 200
    if form.validate_on_submit():
        if not configured:
            flash("Akun admin belum dikonfigurasi oleh pengelola.", "error")
            status_code = 503
        else:
            try:
                password_matches = check_password_hash(
                    password_hash, form.password.data
                )
            except (TypeError, ValueError):
                current_app.logger.error("ADMIN_PASSWORD_HASH tidak valid.")
                password_matches = False
            if hmac.compare_digest(form.username.data, username) and password_matches:
                login_user(AdminUser(username), remember=False)
                return redirect(
                    _safe_next_url(request.args.get("next")) or url_for("admin.sources")
                )
            flash("Nama pengguna atau kata sandi tidak cocok.", "error")

    return (
        render_template(
            "admin/login.html",
            form=form,
            setup_required=not configured,
            page_title="Masuk admin",
            meta_description="Masuk ke panel pengelolaan sumber NewsHub.",
        ),
        status_code,
    )


@admin.post("/logout")
@login_required
def logout():
    logout_user()
    flash("Anda telah keluar.", "success")
    return redirect(url_for("admin.login"))


@admin.get("/sources")
@login_required
def sources():
    registered_sources = db.session.execute(
        select(Source).order_by(Source.name.asc())
    ).scalars()
    return render_template(
        "admin/sources.html",
        sources=registered_sources,
        page_title="Kelola sumber",
        meta_description="Kelola izin, feed, dan status sumber berita.",
    )


@admin.route("/sources/new", methods=["GET", "POST"])
@login_required
def create_source():
    return _source_form()


@admin.route("/sources/<int:source_id>/edit", methods=["GET", "POST"])
@login_required
def edit_source(source_id: int):
    return _source_form(_get_source(source_id))


def _source_form(source: Source | None = None):
    form = SourceForm(obj=source)
    if form.validate_on_submit():
        original_feed_url = source.feed_url if source else ""
        feed_changed = source is None or form.feed_url.data.strip() != original_feed_url
        if source is None:
            source = Source()
            db.session.add(source)
        source.name = form.name.data.strip()
        source.homepage_url = form.homepage_url.data.strip()
        source.feed_url = form.feed_url.data.strip()
        source.method = "rss"
        source.tos_url = (form.tos_url.data or "").strip()
        source.license_notes = (form.license_notes.data or "").strip()
        source.fetch_interval_minutes = form.fetch_interval_minutes.data
        if feed_changed:
            source.permission_verified = False
            source.enabled = False
            source.robots_checked_at = None
            source.robots_allowed = False
            source.robots_crawl_delay = None
            source.etag = None
            source.last_modified = None
            source.last_fetched_at = None
        else:
            source.permission_verified = bool(form.permission_verified.data)
            source.enabled = bool(form.enabled.data)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            flash("URL feed tersebut sudah terdaftar.", "error")
        else:
            if feed_changed:
                flash(
                    "URL feed berubah; izin dan robots.txt harus diverifikasi ulang.",
                    "warning",
                )
            else:
                flash("Data sumber berhasil disimpan.", "success")
            return redirect(url_for("admin.sources"))

    return render_template(
        "admin/source_form.html",
        form=form,
        source=source,
        page_title="Edit sumber" if source else "Tambah sumber",
        meta_description="Atur feed RSS dan verifikasi izin sumber berita.",
    )


@admin.post("/sources/<int:source_id>/test")
@login_required
def test_source(source_id: int):
    result = fetch_source(source_id, force=True, dry_run=True)
    flash(result.message, "success" if result.status == "tested" else "error")
    return redirect(url_for("admin.sources"))


@admin.post("/sources/<int:source_id>/toggle")
@login_required
def toggle_source(source_id: int):
    source = _get_source(source_id)
    if source.enabled:
        source.enabled = False
        source.last_status = "Dinonaktifkan oleh admin."
    elif not source.permission_verified:
        flash("Verifikasi izin sebelum mengaktifkan sumber.", "error")
        return redirect(url_for("admin.sources"))
    else:
        source.enabled = True
        source.last_status = "Menunggu pemeriksaan robots.txt."
    db.session.commit()
    flash("Status sumber diperbarui.", "success")
    return redirect(url_for("admin.sources"))


@admin.post("/sources/<int:source_id>/takedown")
@login_required
def takedown_source(source_id: int):
    source = _get_source(source_id)
    deleted = (
        db.session.execute(
            delete(ExternalItem).where(ExternalItem.source_id == source_id)
        ).rowcount
        or 0
    )
    source.enabled = False
    source.last_status = "Dinonaktifkan dan seluruh item dihapus atas permintaan."
    db.session.add(
        SourceFetchLog(
            source_id=source_id,
            status="takedown",
            message=f"Item dihapus: {deleted}.",
            completed_at=datetime.now(timezone.utc),
        )
    )
    db.session.commit()
    flash(f"Sumber dinonaktifkan; {deleted} item dihapus.", "success")
    return redirect(url_for("admin.sources"))


@admin.get("/fetch-logs")
@login_required
def fetch_logs():
    logs = db.session.execute(
        select(SourceFetchLog).order_by(SourceFetchLog.started_at.desc()).limit(100)
    ).scalars()
    return render_template(
        "admin/fetch_logs.html",
        logs=logs,
        page_title="Log pengambilan",
        meta_description="Riwayat pemeriksaan dan pembaruan feed.",
    )


@admin.get("/takedown-requests")
@login_required
def takedown_requests():
    requests = db.session.execute(
        select(TakedownRequest)
        .where(TakedownRequest.status == "pending")
        .order_by(TakedownRequest.created_at.desc())
        .limit(100)
    ).scalars()
    return render_template(
        "admin/takedown_requests.html",
        requests=requests,
        page_title="Permintaan penghapusan",
        meta_description="Tinjau permintaan penghapusan berita.",
    )


@admin.post("/items/<int:item_id>/remove")
@login_required
def remove_item(item_id: int):
    item = db.session.get(ExternalItem, item_id)
    if item is None:
        abort(404)
    source = item.source
    db.session.delete(item)
    source.last_status = "Satu item dihapus setelah peninjauan admin."
    db.session.commit()
    flash("Item dihapus.", "success")
    return redirect(url_for("admin.takedown_requests"))


@admin.post("/takedown-requests/<int:request_id>/resolve")
@login_required
def resolve_takedown_request(request_id: int):
    takedown = db.session.get(TakedownRequest, request_id)
    if takedown is None:
        abort(404)
    try:
        normalized_url = normalize_article_url(takedown.item_url)
    except ValueError:
        normalized_url = ""
    if normalized_url:
        item = db.session.execute(
            select(ExternalItem).where(ExternalItem.url == normalized_url)
        ).scalar_one_or_none()
        if item:
            item.source.enabled = False
            db.session.delete(item)
    takedown.status = "resolved"
    db.session.commit()
    flash("Permintaan ditandai selesai dan item yang cocok dihapus.", "success")
    return redirect(url_for("admin.takedown_requests"))
