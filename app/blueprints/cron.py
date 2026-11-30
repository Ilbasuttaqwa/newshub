import hmac

from flask import Blueprint, current_app, jsonify, request

from ..extensions import csrf, limiter
from ..services.aggregator.ingest import (
    cleanup_old_items,
    fetch_due_sources,
    fetch_results_as_dict,
)

cron = Blueprint("cron", __name__, url_prefix="/api/cron")


def _authorized() -> bool:
    expected = current_app.config.get("CRON_SECRET", "")
    if not expected:
        current_app.logger.error("CRON_SECRET is not configured.")
        return False
    scheme, separator, supplied = request.headers.get("Authorization", "").partition(
        " "
    )
    return (
        separator == " "
        and scheme.lower() == "bearer"
        and hmac.compare_digest(expected, supplied)
    )


@cron.route("/fetch-feeds", methods=["GET", "POST"])
@csrf.exempt
@limiter.limit("30 per minute")
def fetch_feeds():
    if not _authorized():
        status = 503 if not current_app.config.get("CRON_SECRET") else 401
        return jsonify(error="unauthorized"), status
    results = fetch_due_sources()
    return jsonify(processed=len(results), results=fetch_results_as_dict(results))


@cron.route("/cleanup", methods=["GET", "POST"])
@csrf.exempt
@limiter.limit("30 per minute")
def cleanup():
    if not _authorized():
        status = 503 if not current_app.config.get("CRON_SECRET") else 401
        return jsonify(error="unauthorized"), status
    retention = current_app.config["TAKEDOWN_RETENTION_DAYS"]
    return jsonify(deleted=cleanup_old_items(retention))
