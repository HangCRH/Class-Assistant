from datetime import datetime

from flask import jsonify


def now_text():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def today_text():
    return datetime.now().strftime("%Y-%m-%d")


def json_ok(data):
    return jsonify({"ok": True, "data": data})


def json_error(status, code, message):
    return jsonify({"ok": False, "error": {"code": code, "message": message}}), status
