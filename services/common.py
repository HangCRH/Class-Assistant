from datetime import datetime

from flask import jsonify, url_for


def url_with_params(endpoint, params):
    clean = {key: value for key, value in params.items() if value is not None}
    return url_for(endpoint, **clean)


def now_text():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def today_text():
    return datetime.now().strftime("%Y-%m-%d")


def json_ok(data):
    return jsonify({"ok": True, "data": data})


def json_error(status, code, message):
    return jsonify({"ok": False, "error": {"code": code, "message": message}}), status
