from flask import g, redirect, request, session, url_for

import db
from services import accounts as accounts_service
from services import permissions, user_sessions
from services import settings as settings_service
from services.common import json_error
from services.roles import effective_role_perms

DEFAULT_SITE_TITLE = "ClassMate 班级助手"


def accounts_exist(conn):
    return conn.execute("SELECT 1 FROM accounts LIMIT 1").fetchone() is not None


def _load_permissions(conn, account):
    role = conn.execute(
        "SELECT * FROM roles WHERE id = ?", (account["role_id"],)
    ).fetchone()
    if role is None:
        perms = set()
        is_super = False
    elif role["code"] == "super_admin":
        perms = set(permissions.PERMISSION_KEYS)
        is_super = True
    else:
        perms = effective_role_perms(conn, role)
        is_super = False
    g.account = account
    g.role = role
    g.perms = perms
    g.is_super_admin = is_super
    g.actor = {
        "id": account["id"],
        "role_id": account["role_id"],
        "perms": perms,
        "is_super_admin": is_super,
    }


def _before_request():
    path = request.path
    if path.startswith("/static/"):
        return None

    conn = db.get_db()
    g.account = None
    g.role = None
    g.session_id = None
    g.perms = set()
    g.is_super_admin = False
    g.actor = {"id": None, "role_id": None, "perms": set(), "is_super_admin": False}

    is_api = path.startswith("/api/")
    has_accounts = accounts_exist(conn)

    if is_api:
        if not has_accounts:
            return json_error(401, "UNAUTHORIZED", "系统尚未初始化，请先完成首次配置")
        uid = session.get("uid")
        if not uid:
            return json_error(401, "UNAUTHORIZED", "请先登录")
        account = accounts_service.load_account(conn, uid)
        if account is None or not account["active"]:
            session.clear()
            return json_error(401, "UNAUTHORIZED", "登录已失效，请重新登录")
        session_row = user_sessions.validate_session(
            conn, session.get("sid"), uid
        )
        if session_row is None:
            session.clear()
            return json_error(401, "UNAUTHORIZED", "登录已失效，请重新登录")
        g.session_id = session_row["id"]
        _load_permissions(conn, account)
        return None

    if path == "/setup":
        if has_accounts:
            return redirect(url_for("login"))
        return None

    if not has_accounts:
        return redirect(url_for("setup"))

    if path == "/login":
        if session.get("uid"):
            account = accounts_service.load_account(conn, session.get("uid"))
            if account is not None and account["active"]:
                session_row = user_sessions.validate_session(
                    conn, session.get("sid"), session.get("uid")
                )
                if session_row is not None:
                    return redirect(url_for("dashboard"))
            session.clear()
        return None

    uid = session.get("uid")
    if not uid:
        if request.headers.get("X-Partial") == "1":
            return "", 401
        return redirect(url_for("login"))

    account = accounts_service.load_account(conn, uid)
    if account is None or not account["active"]:
        session.clear()
        if request.headers.get("X-Partial") == "1":
            return "", 401
        return redirect(url_for("login"))

    session_row = user_sessions.validate_session(conn, session.get("sid"), uid)
    if session_row is None:
        session.clear()
        if request.headers.get("X-Partial") == "1":
            return "", 401
        return redirect(url_for("login"))
    g.session_id = session_row["id"]
    _load_permissions(conn, account)
    return None


def init_app(app):
    app.before_request(_before_request)
    app.jinja_env.globals["can"] = permissions.has_perm
    app.jinja_env.globals["can_access_class"] = permissions.can_access_class

    @app.context_processor
    def inject_current_account():
        class_info = {
            "class_name": "",
            "class_term": "",
            "class_school": "",
            "class_note": "",
        }
        try:
            class_info = settings_service.get_all_settings(db.get_db())
        except Exception:
            pass
        return {
            "current_account": getattr(g, "account", None),
            "current_role": getattr(g, "role", None),
            "is_super_admin": getattr(g, "is_super_admin", False),
            "site_title": DEFAULT_SITE_TITLE,
            "class_info": class_info,
        }
