from pathlib import Path

from flask import Blueprint, current_app, jsonify, send_file

system = Blueprint("system", __name__)


@system.get("/health")
def health():
    return jsonify(status="ok")


@system.get("/favicon.ico")
def favicon():
    return send_file(
        Path(current_app.root_path).parent / "favicon.ico",
        mimetype="image/vnd.microsoft.icon",
    )
