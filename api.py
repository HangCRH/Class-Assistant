from flask import Blueprint, g, request

import db
from services import accounts as accounts_service
from services import paging, permissions
from services import rollcall as rollcall_service
from services import settings as settings_service
from services import students as students_service
from services.common import json_error, json_ok

bp = Blueprint("api", __name__, url_prefix="/api")


def _page_payload(items, meta):
    return {
        "items": items,
        "page": meta["page"],
        "page_size": meta["page_size"],
        "total": meta["total"],
        "pages": meta["pages"],
    }


@bp.route("/students", methods=["GET"])
def api_students():
    conn = db.get_db()
    page, page_size = paging.parse_page_args(request.args)
    q = (request.args.get("q") or "").strip()[:50]
    group = (request.args.get("group") or "").strip()
    items, meta = students_service.list_active_students_paged(
        conn, page, page_size, q=q, group=group
    )
    if not permissions.can_access_class():
        items = [
            {key: value for key, value in item.items() if key != "weight_mult"}
            for item in items
        ]
    return json_ok(_page_payload(items, meta))


@bp.route("/accounts", methods=["GET"])
@permissions.require_perm("account.view", api=True)
def api_accounts():
    conn = db.get_db()
    page, page_size = paging.parse_page_args(request.args)
    filters = {
        "type": request.args.get("type", ""),
        "active": request.args.get("active", ""),
        "q": request.args.get("q", ""),
    }
    visible = accounts_service.list_visible_accounts(conn, g.actor, filters)
    keyword_only = accounts_service.list_visible_accounts(
        conn, g.actor, {"q": filters["q"]}
    )
    counts = {
        "all": len(keyword_only),
        "teacher": sum(1 for item in keyword_only if item["type"] == "teacher"),
        "student": sum(1 for item in keyword_only if item["type"] == "student"),
        "active": sum(1 for item in keyword_only if item["active"]),
        "inactive": sum(1 for item in keyword_only if not item["active"]),
    }
    items_page, meta = accounts_service.paginate_items(visible, page, page_size)
    items = []
    for item in items_page:
        items.append(
            {
                "id": item["id"],
                "username": item["username"],
                "display_name": item.get("display_name", ""),
                "shown_name": item.get("shown_name", item["username"]),
                "type": item["type"],
                "role_id": item["role_id"],
                "role_name": item["role_name"],
                "role_code": item["role_code"],
                "active": item["active"],
                "created_at": item["created_at"],
                "is_self": item["is_self"],
            }
        )
    payload = _page_payload(items, meta)
    payload["counts"] = counts
    return json_ok(payload)


@bp.route("/class/info", methods=["GET"])
@permissions.require_perm("class.view", api=True)
def api_class_info():
    conn = db.get_db()
    return json_ok(settings_service.get_all_settings(conn))


@bp.route("/rollcall", methods=["POST"])
@permissions.require_perm("rollcall.use", api=True)
def api_rollcall():
    conn = db.get_db()
    result = rollcall_service.perform_rollcall(conn)
    if result is None:
        return json_error(400, "BAD_REQUEST", "名单为空，请先添加学生")
    return json_ok(result)


@bp.after_request
def add_no_store(response):
    response.headers["Cache-Control"] = "no-store"
    return response


def init_app(app):
    app.register_blueprint(bp)
