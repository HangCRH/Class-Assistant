import secrets

from flask import render_template, request, session
from markupsafe import Markup

from services.common import json_error

SESSION_KEY = "_csrf_token"


def get_token():
    token = session.get(SESSION_KEY)
    if not token:
        token = secrets.token_urlsafe(32)
        session[SESSION_KEY] = token
    return token


def csrf_field():
    return Markup(
        '<input type="hidden" name="csrf_token" value="%s">' % get_token()
    )


def validate_request():
    if request.method in ("GET", "HEAD", "OPTIONS", "TRACE"):
        return None
    expected = session.get(SESSION_KEY)
    supplied = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token") or ""
    if expected and supplied and secrets.compare_digest(str(expected), str(supplied)):
        return None
    if request.path.startswith("/api/"):
        return json_error(400, "BAD_REQUEST", "CSRF 校验失败，请刷新页面后重试")
    return (
        render_template("error.html", code=400, message="请求校验失败，请刷新页面后重试"),
        400,
    )


def init_app(app):
    app.jinja_env.globals["csrf_token"] = get_token
    app.jinja_env.globals["csrf_field"] = csrf_field
    app.before_request(validate_request)
