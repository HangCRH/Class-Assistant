import argparse
import csv
import io
import logging
import os
import secrets
from datetime import timedelta
from urllib.parse import quote, urlsplit

from flask import (
    Flask,
    Response,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

import api
import db
import grades_routes
import seed
from services import accounts as accounts_service
from services import auth, csrf, csv_io, paging, permissions, user_sessions
from services import gradebook as stats_service
from services import homework as homework_service
from services import roles as roles_service
from services import rollcall as rollcall_service
from services import settings as settings_service
from services import students as students_service
from services.common import json_error, url_with_params
from services.permissions import has_perm as can
from services.permissions import require_perm

APP_VERSION = "1.0.0"
CSP_POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; font-src 'self'; connect-src 'self'; "
    "frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
)


def _env_flag(name, default=False):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def _configure_logging(app):
    level_name = os.environ.get("CLASSMATE_LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    app.logger.setLevel(level)


def _configure_security_headers(app):
    @app.after_request
    def apply_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("Content-Security-Policy", CSP_POLICY)
        if not request.path.startswith("/static/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response


def _load_secret_key():
    env_key = os.environ.get("CLASSMATE_SECRET_KEY")
    if env_key:
        return env_key
    path = os.path.join(db.BASE_DIR, ".secret_key")
    try:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                key = f.read().strip()
            if key:
                return key
        key = secrets.token_hex(32)
        with open(path, "w", encoding="utf-8") as f:
            f.write(key)
        return key
    except OSError:
        return secrets.token_hex(32)


def _safe_next(value, default):
    if value and value.startswith("/manage/"):
        parts = urlsplit(value)
        if not parts.scheme and not parts.netloc and "\\" not in value:
            return value
    return default


def _resolve_subject(own_subject, allow_other, posted_subject):
    own_subject = (own_subject or "").strip()
    if allow_other:
        subject = (posted_subject or "").strip()
        if not subject:
            subject = own_subject
        if not subject:
            return None, "请填写科目"
    else:
        if not own_subject:
            return None, "当前账号未设置任教学科，请联系管理员在教师资料中设置科目后重试"
        subject = own_subject
    if len(subject) > 50:
        return None, "科目不能超过 50 个字符"
    return subject, None


def _parse_csv_ids(raw):
    if raw is None:
        return None
    result = []
    for part in str(raw).split(","):
        part = part.strip()
        if not part:
            continue
        try:
            value = int(part)
        except ValueError:
            continue
        if value > 0 and value not in result:
            result.append(value)
    return result


def _resolve_selected_ids(conn, raw, all_sql):
    all_ids = [row["id"] for row in conn.execute(all_sql).fetchall()]
    parsed = _parse_csv_ids(raw)
    if parsed is None:
        return all_ids
    allowed = set(all_ids)
    return [item for item in parsed if item in allowed]


def _subject_write_allowed(own_subject, allow_other, target_subject):
    if allow_other:
        return True
    own_subject = (own_subject or "").strip()
    if not own_subject:
        return False
    return (target_subject or "").strip() == own_subject


def _parse_homework_list_statuses(args):
    raw_statuses = args.get("statuses")
    if raw_statuses is None:
        filter_key = args.get("filter", "all")
        if filter_key in homework_service.STATUS_FILTERS:
            return [filter_key]
        return list(homework_service.STATUS_FILTERS)
    active_statuses = []
    for part in raw_statuses.split(","):
        key = part.strip()
        if key in homework_service.STATUS_FILTERS and key not in active_statuses:
            active_statuses.append(key)
    return active_statuses


def _parse_homework_detail_statuses(args):
    raw_statuses = args.get("statuses")
    if raw_statuses is None:
        legacy_status = args.get("status", "")
        if legacy_status in homework_service.STATUSES:
            return [legacy_status]
        return list(homework_service.STATUSES)
    statuses = []
    for part in raw_statuses.split(","):
        key = part.strip()
        if key in homework_service.STATUSES and key not in statuses:
            statuses.append(key)
    return statuses


def _filter_query_params(args, keys):
    return {key: args.get(key, "") for key in keys if key in args}


def _class_export_filename(conn, base_name):
    info = settings_service.get_all_settings(conn)
    class_name = (
        (info.get("class_name") or "")
        .replace("\r", " ")
        .replace("\n", " ")
        .strip()
    )
    return f"{class_name}-{base_name}.csv" if class_name else f"{base_name}.csv"


def _exam_subject_label(subject):
    return (subject or "").strip() or stats_service.UNKNOWN_SUBJECT


def build_pager(meta, param_name="page"):
    base_args = dict(request.view_args or {})
    base_args.update(request.args.to_dict(flat=True))

    def make_url(num):
        params = dict(base_args)
        params[param_name] = num
        return url_for(request.endpoint, **params)

    total_pages = meta["pages"]
    current = meta["page"]
    if total_pages <= 7:
        nums = list(range(1, total_pages + 1))
    else:
        nums = sorted(set([1, total_pages, current - 1, current, current + 1]))
        nums = [num for num in nums if 1 <= num <= total_pages]

    items = []
    last = 0
    for num in nums:
        if last and num > last + 1:
            items.append({"gap": True})
        items.append({"num": num, "url": make_url(num), "active": num == current})
        last = num
    return {
        "meta": meta,
        "prev_url": make_url(current - 1) if current > 1 else None,
        "next_url": make_url(current + 1) if current < total_pages else None,
        "items": items,
    }


def register_error_handlers(app):
    @app.errorhandler(404)
    def not_found(error):
        if request.path.startswith("/api/"):
            return json_error(404, "NOT_FOUND", "接口不存在")
        return render_template("error.html", code=404, message="页面不存在，可能已被移走"), 404

    @app.errorhandler(405)
    def method_not_allowed(error):
        if request.path.startswith("/api/"):
            return json_error(405, "METHOD_NOT_ALLOWED", "请求方法不正确")
        return render_template("error.html", code=405, message="请求方法不正确"), 405

    @app.errorhandler(400)
    def bad_request(error):
        if request.path.startswith("/api/"):
            return json_error(400, "BAD_REQUEST", "请求参数不正确")
        return render_template("error.html", code=400, message="请求无效"), 400

    @app.errorhandler(413)
    def payload_too_large(error):
        if request.path.startswith("/api/"):
            return json_error(413, "PAYLOAD_TOO_LARGE", "请求内容过大")
        return render_template("error.html", code=413, message="请求内容过大"), 413

    @app.errorhandler(500)
    def internal_error(error):
        if request.path.startswith("/api/"):
            return json_error(500, "INTERNAL_ERROR", "服务器内部错误")
        return render_template("error.html", code=500, message="服务器内部错误"), 500


def register_routes(app):
    def render_manage(full_template, partial_template, active_tab, **context):
        if request.headers.get("X-Partial") == "1":
            return render_template(partial_template, **context)
        return render_template(full_template, active_tab=active_tab, **context)

    def _start_login_session(conn, account_id, duration_minutes=None):
        token = user_sessions.create_session(
            conn,
            account_id,
            duration_minutes=duration_minutes,
            ip=request.remote_addr or "",
            user_agent=request.headers.get("User-Agent", ""),
        )
        session.clear()
        session.permanent = True
        session["uid"] = account_id
        session["sid"] = token

    # ---------- 认证 ----------

    @app.route("/setup", methods=["GET", "POST"])
    def setup():
        conn = db.get_db()
        if auth.accounts_exist(conn):
            return redirect(url_for("login"))
        error = None
        username = ""
        if request.method == "POST":
            username = (request.form.get("username") or "").strip()
            password = request.form.get("password") or ""
            confirm = request.form.get("confirm") or ""
            account_id, error = accounts_service.create_first_admin(
                conn, username, password, confirm
            )
            if account_id is not None:
                _start_login_session(conn, account_id)
                flash("管理员账号已创建，请完善班级信息", "success")
                return redirect(url_for("manage_class"))
        return render_template("setup.html", error=error, username=username)

    @app.route("/login", methods=["GET", "POST"])
    def login():
        conn = db.get_db()
        error = None
        username = ""
        session_duration = "permanent"
        duration_value = ""
        duration_unit = "hour"
        if request.method == "POST":
            username = (request.form.get("username") or "").strip()
            password = request.form.get("password") or ""
            session_duration = (
                request.form.get("session_duration") or "permanent"
            ).strip()
            if session_duration not in ("permanent", "custom"):
                session_duration = "permanent"
            duration_value = (request.form.get("duration_value") or "").strip()
            duration_unit = (request.form.get("duration_unit") or "hour").strip()
            if duration_unit not in user_sessions.DURATION_UNITS:
                duration_unit = "hour"
            account, error = accounts_service.authenticate(conn, username, password)
            if account is not None:
                duration_minutes, duration_error = user_sessions.parse_duration(
                    session_duration, duration_value, duration_unit
                )
                if duration_error:
                    error = duration_error
                else:
                    _start_login_session(conn, account["id"], duration_minutes)
                    return redirect(url_for("dashboard"))
        return render_template(
            "login.html",
            error=error,
            username=username,
            session_duration=session_duration,
            duration_value=duration_value,
            duration_unit=duration_unit,
        )

    @app.route("/logout", methods=["POST"])
    def logout():
        conn = db.get_db()
        sid = session.get("sid")
        uid = session.get("uid")
        if sid and uid:
            user_sessions.revoke_token(conn, sid, uid)
        session.clear()
        return redirect(url_for("login"))

    @app.route("/account")
    def account_page():
        conn = db.get_db()
        account = g.account
        linked_student = None
        if account["type"] == "student" and account["student_id"]:
            linked_student = students_service.get_student(
                conn, account["student_id"], include_inactive=True
            )
        sessions = user_sessions.list_sessions(conn, account["id"])
        return render_template(
            "account.html",
            account=account,
            linked_student=linked_student,
            sessions=sessions,
            current_session_id=g.session_id,
        )

    @app.route("/account/profile", methods=["POST"])
    def account_profile_save():
        ok, message = accounts_service.update_display_name(
            db.get_db(), g.account["id"], request.form.get("display_name", "")
        )
        flash(message, "success" if ok else "error")
        return redirect(url_for("account_page"))

    @app.route("/account/password", methods=["POST"])
    def account_password_change():
        ok, message = accounts_service.change_password(
            db.get_db(),
            g.account["id"],
            request.form.get("current_password") or "",
            request.form.get("new_password") or "",
            request.form.get("confirm_password") or "",
        )
        if ok:
            session.clear()
            flash(message, "success")
            return redirect(url_for("login"))
        flash(message, "error")
        return redirect(url_for("account_page"))

    @app.route("/account/sessions/<int:session_id>/logout", methods=["POST"])
    def account_session_logout(session_id):
        conn = db.get_db()
        row = user_sessions.get_session(conn, session_id, g.account["id"])
        if row is None:
            flash("登录设备不存在或已退出", "error")
            return redirect(url_for("account_page"))
        is_current = session_id == g.session_id
        user_sessions.revoke_session(conn, session_id, g.account["id"])
        if is_current:
            session.clear()
            flash("当前设备已退出，请重新登录", "success")
            return redirect(url_for("login"))
        flash("该设备已退出登录", "success")
        return redirect(url_for("account_page"))

    @app.route("/account/sessions/logout-all", methods=["POST"])
    def account_sessions_logout_all():
        user_sessions.revoke_all_for_account(db.get_db(), g.account["id"])
        session.clear()
        flash("已退出所有设备", "success")
        return redirect(url_for("login"))

    # ---------- 首页 ----------

    @app.route("/")
    def dashboard():
        conn = db.get_db()
        account = g.account
        role = g.role
        shown_name = account["shown_name"]
        type_label = "老师" if account["type"] == "teacher" else "学生"
        class_settings = settings_service.get_all_settings(conn)

        if account["type"] == "student":
            student = None
            if account["student_id"]:
                student = students_service.get_student(conn, account["student_id"])
            if student is None:
                return render_template(
                    "dashboard.html",
                    shown_name=shown_name,
                    type_label=type_label,
                    subject="",
                    role_name=role["name"] if role else "",
                    quick_links=[],
                    todos=[],
                    cards=[],
                    recent_calls=[],
                    my_calls=[],
                    student_view=None,
                    class_name=class_settings["class_name"],
                    class_info=class_settings,
                )

            hw_summary = homework_service.student_homework_summary(
                conn, student["id"]
            )
            grade_summary = stats_service.get_student_grade_summary(conn, student["id"])
            call_summary = rollcall_service.student_call_summary(conn, student["id"])
            detail_url = url_for("student_detail", student_id=student["id"])
            quick_links = [{"href": detail_url, "label": "我的信息"}]
            if hw_summary["total"] > 0:
                quick_links.append(
                    {"href": url_for("my_homework_export"), "label": "导出我的作业"}
                )
            if grade_summary["has_exams"]:
                quick_links.append(
                    {"href": url_for("my_grades_export"), "label": "导出我的成绩"}
                )

            todos = []
            if hw_summary["missing"] > 0:
                todos.append(
                    {
                        "title": "我的未交作业",
                        "desc": "尚未提交的作业",
                        "count": hw_summary["missing"],
                        "count_unit": "项",
                        "href": detail_url,
                        "action": "查看",
                    }
                )
            if hw_summary["streak"] >= 2:
                todos.append(
                    {
                        "title": "连续未交提醒",
                        "desc": "最近连续未交的作业次数",
                        "count": hw_summary["streak"],
                        "count_unit": "次",
                        "href": detail_url,
                        "action": "查看",
                    }
                )
            if grade_summary["total_text"] != "—":
                todos.append(
                    {
                        "title": "我的全科总评",
                        "desc": "各科总评折算后合成，缺科不参与排名",
                        "count": grade_summary["total_text"],
                        "count_unit": "分",
                        "href": detail_url,
                        "action": "查看",
                    }
                )

            cards = [
                {
                    "label": "被点次数",
                    "value": call_summary["called"],
                    "hint": "查看我的点名记录",
                    "href": detail_url,
                },
                {
                    "label": "未交作业",
                    "value": hw_summary["missing"],
                    "hint": "共 %d 项作业" % hw_summary["total"],
                    "href": detail_url,
                },
                {
                    "label": "全科总评",
                    "value": grade_summary["total_text"],
                    "hint": "查看我的成绩",
                    "href": detail_url,
                },
                {
                    "label": "班级排名",
                    "value": grade_summary["rank_text"],
                    "hint": "全班排名",
                    "href": detail_url,
                },
            ]
            return render_template(
                "dashboard.html",
                shown_name=shown_name,
                type_label=type_label,
                subject="",
                role_name=role["name"] if role else "",
                quick_links=quick_links,
                todos=todos,
                cards=cards,
                recent_calls=[],
                my_calls=call_summary["recent"],
                student_view=student,
                class_name=class_settings["class_name"],
                class_info=class_settings,
            )

        quick_links = []
        if can("class.view"):
            quick_links.append({"href": url_for("manage_class"), "label": "班级设置"})
        if can("account.view"):
            quick_links.append({"href": url_for("manage_accounts"), "label": "账号管理"})
        if can("settings.view"):
            quick_links.append({"href": url_for("manage_settings"), "label": "系统信息"})

        todos = []
        if can("homework.view"):
            streaks = homework_service.missing_streaks(conn, 2)
            if streaks:
                todos.append(
                    {
                        "title": "连续未交预警",
                        "desc": "连续 2 次及以上未交的学生",
                        "count": len(streaks),
                        "count_unit": "人",
                        "href": url_for("homework_list") + "#warnings",
                        "action": "查看",
                    }
                )
            assignment_counts = homework_service.get_assignment_filter_counts(conn)
            if assignment_counts["missing"]:
                todos.append(
                    {
                        "title": "有未交学生的作业",
                        "desc": "仍有学生未提交的作业",
                        "count": assignment_counts["missing"],
                        "count_unit": "项",
                        "href": url_for("homework_list", filter="missing"),
                        "action": "查看",
                    }
                )
        if can("grades.record"):
            own_subject = (account["subject"] or "").strip()
            allow_other = can("grades.subject.other")
            if allow_other:
                subject_id = None
            else:
                subject = (
                    stats_service.get_subject_by_name(conn, own_subject)
                    if own_subject
                    else None
                )
                subject_id = subject["id"] if subject is not None else -1
            pending = stats_service.pending_task_count(conn, subject_id=subject_id)
            if pending:
                todos.append(
                    {
                        "title": "待录入成绩的任务",
                        "desc": "还有学生缺少成绩记录的成绩任务",
                        "count": pending,
                        "count_unit": "项",
                        "href": url_for("grades_edit"),
                        "action": "去录入",
                    }
                )

        cards = [
            {
                "label": "在册学生",
                "value": students_service.count_active_students(conn),
                "hint": "查看学生名单",
                "href": url_for("students_list"),
            }
        ]
        if can("rollcall.view"):
            cards.append(
                {
                    "label": "累计点名",
                    "value": rollcall_service.total_calls(conn),
                    "hint": "查看点名页",
                    "href": url_for("rollcall_page"),
                }
            )
        if can("homework.view"):
            cards.append(
                {
                    "label": "作业数",
                    "value": homework_service.count_assignments(conn),
                    "hint": "查看作业统计",
                    "href": url_for("homework_list"),
                }
            )
        if can("grades.view"):
            cards.append(
                {
                    "label": "全科平均分",
                    "value": stats_service.class_average_text(conn),
                    "hint": "查看成绩分析",
                    "href": url_for("grades_list"),
                }
            )

        recent_calls = (
            rollcall_service.history(conn, 6) if can("rollcall.view") else []
        )
        return render_template(
            "dashboard.html",
            shown_name=shown_name,
            type_label=type_label,
            subject=account["subject"],
            role_name=role["name"] if role else "",
            quick_links=quick_links,
            todos=todos,
            cards=cards,
            recent_calls=recent_calls,
            my_calls=[],
            student_view=None,
            class_name=class_settings["class_name"],
            class_info=class_settings,
        )

    # ---------- 学生名单与详情 ----------

    @app.route("/students")
    def students_list():
        conn = db.get_db()
        group_counts = students_service.get_group_counts(conn, status="1")
        return render_template("students.html", group_counts=group_counts)

    @app.route("/students/<int:student_id>")
    def student_detail(student_id):
        conn = db.get_db()
        student = students_service.get_student(conn, student_id)
        if student is None:
            abort(404)
        own_student = (
            g.account["type"] == "student" and g.account["student_id"] == student_id
        )
        rollcall_data = (
            rollcall_service.student_call_summary(conn, student_id)
            if can("rollcall.view") or own_student
            else None
        )
        homework_data = (
            homework_service.student_homework_summary(conn, student_id)
            if can("homework.view") or own_student
            else None
        )
        grades_data = (
            stats_service.get_student_grade_summary(conn, student_id)
            if can("grades.view") or own_student
            else None
        )
        return render_template(
            "student_detail.html",
            student=student,
            own_student=own_student,
            rollcall_data=rollcall_data,
            homework_data=homework_data,
            grades_data=grades_data,
        )

    def _require_own_student(conn):
        if g.account["type"] != "student" or not g.account["student_id"]:
            return None
        return students_service.get_student(conn, g.account["student_id"])

    @app.route("/my/homework.csv")
    def my_homework_export():
        conn = db.get_db()
        student = _require_own_student(conn)
        if student is None:
            return permissions.forbidden_response()
        rows = homework_service.student_homework_export_rows(conn, student["id"])
        if not rows:
            flash("当前没有可导出的作业数据", "error")
            return redirect(url_for("dashboard"))
        headers = ["作业名称", "科目", "截止日期", "提交状态"]
        data = [
            [item["title"], item["subject"], item["due_date"], item["status_label"]]
            for item in rows
        ]
        filename = _class_export_filename(conn, f"{student['name']}-我的作业")
        return csv_io.csv_response(headers, data, filename, "my-homework.csv")

    @app.route("/my/grades.csv")
    def my_grades_export():
        conn = db.get_db()
        student = _require_own_student(conn)
        if student is None:
            return permissions.forbidden_response()
        data = stats_service.student_grade_export_data(conn, student["id"])
        if not data["has_data"]:
            flash("当前没有可导出的成绩数据", "error")
            return redirect(url_for("dashboard"))
        filename = _class_export_filename(conn, f"{student['name']}-我的成绩")
        return csv_io.csv_response(
            data["headers"], data["rows"], filename, "my-grades.csv"
        )

    # ---------- 随机点名 ----------

    @app.route("/rollcall")
    @require_perm("rollcall.view")
    def rollcall_page():
        conn = db.get_db()
        state = rollcall_service.snapshot(conn)
        return render_template("rollcall.html", state=state)

    # ---------- 作业统计 ----------

    @app.route("/homework")
    @require_perm("homework.view")
    def homework_list():
        conn = db.get_db()
        assignment_ids = homework_service.resolve_assignment_ids(
            conn, request.args.get("assignments")
        )
        student_ids = homework_service.resolve_student_ids(
            conn, request.args.get("students")
        )
        active_statuses = _parse_homework_list_statuses(request.args)
        all_rows = homework_service.compute_assignment_rows(
            conn, assignment_ids=assignment_ids, student_ids=student_ids
        )
        filter_counts = homework_service.assignment_filter_counts(all_rows)
        rows = homework_service.filter_assignment_rows(all_rows, active_statuses)
        page, page_size = paging.parse_page_args(request.args)
        meta = paging.page_meta(len(rows), page, page_size)
        assignments = rows[meta["offset"]:meta["offset"] + page_size]
        warnings = homework_service.missing_streaks(
            conn, 2, assignment_ids=assignment_ids, student_ids=student_ids
        )[:10]
        filter_data = {
            "assignments": homework_service.list_assignments_brief(conn),
            "students": homework_service.list_active_students_brief(conn),
            "selected_assignment_ids": assignment_ids,
            "selected_student_ids": student_ids,
        }
        pager = build_pager(meta)
        export_params = {
            "assignments": ",".join(str(item) for item in assignment_ids),
            "students": ",".join(str(item) for item in student_ids),
            "statuses": ",".join(active_statuses),
        }
        warning_export_url = (
            url_with_params(
                "homework_export",
                {
                    "assignments": export_params["assignments"],
                    "students": export_params["students"],
                },
            )
            if warnings
            else ""
        )
        matrix_export_url = (
            url_with_params("homework_export_matrix", export_params)
            if rows and student_ids
            else ""
        )
        return render_template(
            "homework.html",
            assignments=assignments,
            meta=meta,
            pager=pager,
            filter_counts=filter_counts,
            active_statuses=active_statuses,
            warnings=warnings,
            filter_data=filter_data,
            warning_export_url=warning_export_url,
            matrix_export_url=matrix_export_url,
        )

    @app.route("/homework/add", methods=["GET", "POST"])
    @require_perm("homework.manage")
    def homework_add():
        own_subject = (g.account["subject"] or "").strip()
        subject_editable = can("homework.subject.other")
        subject_blocked = not subject_editable and not own_subject
        form = {
            "title": "",
            "due_date": "",
            "description": "",
            "subject": own_subject,
        }
        if request.method == "POST":
            posted_subject = (request.form.get("subject") or "").strip()
            form = {
                "title": (request.form.get("title") or "").strip(),
                "due_date": (request.form.get("due_date") or "").strip(),
                "description": (request.form.get("description") or "").strip(),
                "subject": posted_subject if subject_editable else own_subject,
            }
            subject, subject_error = _resolve_subject(
                own_subject, subject_editable, posted_subject
            )
            if subject_error:
                flash(subject_error, "error")
            else:
                if subject_editable and not posted_subject:
                    form["subject"] = subject
                ok, message = homework_service.create_assignment(
                    db.get_db(),
                    form["title"],
                    form["due_date"],
                    form["description"],
                    subject,
                )
                if ok:
                    flash(message, "success")
                    return redirect(url_for("homework_list"))
                flash(message, "error")
        return render_template(
            "homework_add.html",
            form=form,
            own_subject=own_subject,
            subject_editable=subject_editable,
            subject_blocked=subject_blocked,
        )

    @app.route("/homework/<int:assignment_id>/edit", methods=["GET", "POST"])
    @require_perm("homework.manage")
    def homework_edit(assignment_id):
        conn = db.get_db()
        assignment = homework_service.get_assignment(conn, assignment_id)
        if assignment is None:
            abort(404)
        own_subject = (g.account["subject"] or "").strip()
        subject_editable = can("homework.subject.other")
        subject_blocked = not subject_editable and not own_subject
        if not _subject_write_allowed(
            own_subject, subject_editable, assignment["subject"]
        ):
            return permissions.forbidden_response("homework.subject.other")
        form = {
            "title": assignment["title"],
            "due_date": assignment["due_date"],
            "description": assignment["description"],
            "subject": assignment["subject"],
        }
        if request.method == "POST":
            posted_subject = (request.form.get("subject") or "").strip()
            form = {
                "title": (request.form.get("title") or "").strip(),
                "due_date": (request.form.get("due_date") or "").strip(),
                "description": (request.form.get("description") or "").strip(),
                "subject": posted_subject if subject_editable else own_subject,
            }
            subject, subject_error = _resolve_subject(
                own_subject, subject_editable, posted_subject
            )
            if subject_error:
                flash(subject_error, "error")
            else:
                if subject_editable and not posted_subject:
                    form["subject"] = subject
                ok, message = homework_service.update_assignment(
                    conn,
                    assignment_id,
                    form["title"],
                    form["due_date"],
                    form["description"],
                    subject,
                )
                if ok:
                    flash(message, "success")
                    return redirect(
                        url_for("homework_detail", assignment_id=assignment_id)
                    )
                flash(message, "error")
        return render_template(
            "homework_edit.html",
            assignment=assignment,
            form=form,
            own_subject=own_subject,
            subject_editable=subject_editable,
            subject_blocked=subject_blocked,
        )

    @app.route("/homework/<int:assignment_id>/delete", methods=["POST"])
    @require_perm("homework.manage")
    def homework_delete(assignment_id):
        conn = db.get_db()
        assignment = homework_service.get_assignment(conn, assignment_id)
        if assignment is None:
            abort(404)
        own_subject = (g.account["subject"] or "").strip()
        if not _subject_write_allowed(
            own_subject, can("homework.subject.other"), assignment["subject"]
        ):
            return permissions.forbidden_response("homework.subject.other")
        ok, message = homework_service.delete_assignment(conn, assignment_id)
        flash(message, "success" if ok else "error")
        return redirect(url_for("homework_list"))

    @app.route("/homework/export.csv")
    @require_perm("homework.view")
    def homework_export():
        conn = db.get_db()
        assignment_ids = homework_service.resolve_assignment_ids(
            conn, request.args.get("assignments")
        )
        student_ids = homework_service.resolve_student_ids(
            conn, request.args.get("students")
        )
        class_info = settings_service.get_all_settings(conn)
        warnings = homework_service.missing_streaks(
            conn, 2, assignment_ids=assignment_ids, student_ids=student_ids
        )
        buffer = io.StringIO(newline="")
        buffer.write("\ufeff")
        writer = csv.writer(buffer)
        for label, key in (
            ("班级", "class_name"),
            ("学年学期", "class_term"),
            ("学校", "class_school"),
            ("备注", "class_note"),
        ):
            value = (class_info.get(key) or "").strip()
            if value:
                writer.writerow([label, value])
        if any(
            (class_info.get(key) or "").strip()
            for key in ("class_name", "class_term", "class_school", "class_note")
        ):
            writer.writerow([])
        writer.writerow(["学号", "姓名", "分组", "连续未交次数"])
        for item in warnings:
            writer.writerow(
                [item["student_no"], item["name"], item["group_name"], item["streak"]]
            )
        response = Response(
            buffer.getvalue().encode("utf-8"), mimetype="text/csv; charset=utf-8"
        )
        class_name = (
            (class_info.get("class_name") or "")
            .replace("\r", " ")
            .replace("\n", " ")
            .strip()
        )
        filename = "作业预警.csv" if not class_name else f"{class_name}-作业预警.csv"
        response.headers["Content-Disposition"] = (
            'attachment; filename="homework-warnings.csv"; '
            "filename*=UTF-8''" + quote(filename)
        )
        return response

    def _homework_assignment_brief(conn, assignment_id):
        row = conn.execute(
            "SELECT id, title, due_date, description, subject FROM assignments WHERE id = ?",
            (assignment_id,),
        ).fetchone()
        return dict(row) if row is not None else None

    def _homework_import_assignment(conn, assignment_id):
        assignment = _homework_assignment_brief(conn, assignment_id)
        if assignment is None:
            abort(404)
        own_subject = (g.account["subject"] or "").strip()
        if not _subject_write_allowed(
            own_subject, can("homework.subject.other"), assignment["subject"]
        ):
            return assignment, permissions.forbidden_response("homework.subject.other")
        return assignment, None

    @app.route("/homework/export-matrix.csv")
    @require_perm("homework.view")
    def homework_export_matrix():
        conn = db.get_db()
        assignment_ids = homework_service.resolve_assignment_ids(
            conn, request.args.get("assignments")
        )
        student_ids = homework_service.resolve_student_ids(
            conn, request.args.get("students")
        )
        active_statuses = _parse_homework_list_statuses(request.args)
        data = homework_service.matrix_export_data(
            conn,
            assignment_ids=assignment_ids,
            student_ids=student_ids,
            statuses=active_statuses,
        )
        if not data["rows"]:
            flash("当前筛选下没有可导出的作业数据", "error")
            params = _filter_query_params(
                request.args, ("assignments", "students", "statuses", "filter")
            )
            return redirect(url_with_params("homework_list", params))
        filename = _class_export_filename(conn, "作业提交汇总")
        return csv_io.csv_response(
            data["headers"], data["rows"], filename, "homework-matrix.csv"
        )

    @app.route("/homework/<int:assignment_id>/export.csv")
    @require_perm("homework.view")
    def homework_export_single(assignment_id):
        conn = db.get_db()
        assignment = _homework_assignment_brief(conn, assignment_id)
        if assignment is None:
            abort(404)
        student_ids = homework_service.resolve_student_ids(
            conn, request.args.get("students")
        )
        statuses = _parse_homework_detail_statuses(request.args)
        rows = homework_service.list_assignment_export_rows(
            conn,
            assignment_id,
            student_ids=student_ids,
            statuses=statuses,
        )
        params = _filter_query_params(
            request.args, ("students", "statuses", "status")
        )
        if not rows:
            flash("当前筛选下没有可导出的提交数据", "error")
            return redirect(
                url_with_params(
                    "homework_detail",
                    {"assignment_id": assignment_id, **params},
                )
            )
        headers = ["学号", "姓名", "分组", "提交状态"]
        data = [
            [row["student_no"], row["name"], row["group_name"], row["status_label"]]
            for row in rows
        ]
        filename = _class_export_filename(conn, f"{assignment['title']}-提交表")
        return csv_io.csv_response(
            headers, data, filename, "homework-submissions.csv"
        )

    @app.route("/homework/<int:assignment_id>/import")
    @require_perm("homework.record")
    def homework_import(assignment_id):
        conn = db.get_db()
        assignment, forbidden = _homework_import_assignment(conn, assignment_id)
        if forbidden is not None:
            return forbidden
        filter_params = _filter_query_params(
            request.args, ("students", "statuses", "status")
        )
        return render_template(
            "homework_import.html",
            assignment=assignment,
            preview=None,
            csv_text="",
            filename="",
            filter_params=filter_params,
            back_url=url_with_params(
                "homework_detail",
                {"assignment_id": assignment_id, **filter_params},
            ),
            template_url=url_with_params(
                "homework_export_single",
                {"assignment_id": assignment_id, **filter_params},
            ),
            reimport_url=url_with_params(
                "homework_import",
                {"assignment_id": assignment_id, **filter_params},
            ),
        )

    @app.route("/homework/<int:assignment_id>/import/preview", methods=["POST"])
    @require_perm("homework.record")
    def homework_import_preview(assignment_id):
        conn = db.get_db()
        assignment, forbidden = _homework_import_assignment(conn, assignment_id)
        if forbidden is not None:
            return forbidden
        filter_params = _filter_query_params(
            request.form, ("students", "statuses", "status")
        )
        redirect_params = {"assignment_id": assignment_id, **filter_params}
        text, filename, error = csv_io.read_csv_upload(
            request.files.get("csv_file")
        )
        if error:
            flash(error, "error")
            return redirect(url_with_params("homework_import", redirect_params))
        preview, error = homework_service.prepare_submission_import(
            conn, assignment_id, text
        )
        if error:
            flash(error, "error")
            return redirect(url_with_params("homework_import", redirect_params))
        return render_template(
            "homework_import.html",
            assignment=assignment,
            preview=preview,
            csv_text=text,
            filename=filename,
            filter_params=filter_params,
            back_url=url_with_params("homework_detail", redirect_params),
            template_url=url_with_params(
                "homework_export_single", redirect_params
            ),
            reimport_url=url_with_params("homework_import", redirect_params),
        )

    @app.route("/homework/<int:assignment_id>/import/confirm", methods=["POST"])
    @require_perm("homework.record")
    def homework_import_confirm(assignment_id):
        conn = db.get_db()
        _assignment, forbidden = _homework_import_assignment(conn, assignment_id)
        if forbidden is not None:
            return forbidden
        filter_params = _filter_query_params(
            request.form, ("students", "statuses", "status")
        )
        redirect_params = {"assignment_id": assignment_id, **filter_params}
        csv_text = request.form.get("csv_text") or ""
        if not csv_text.strip():
            flash("导入内容已失效，请重新上传 CSV 文件", "error")
            return redirect(url_with_params("homework_import", redirect_params))
        preview, error = homework_service.prepare_submission_import(
            conn, assignment_id, csv_text
        )
        if error:
            flash(error, "error")
            return redirect(url_with_params("homework_import", redirect_params))
        existing_action = (request.form.get("existing_action") or "overwrite").strip()
        error_action = (request.form.get("error_action") or "skip").strip()
        ok, message = homework_service.import_submission_statuses(
            conn,
            assignment_id,
            preview["entries"],
            existing_action=existing_action,
            error_action=error_action,
        )
        flash(message, "success" if ok else "error")
        if ok:
            return redirect(
                url_with_params("homework_detail", redirect_params)
            )
        return redirect(url_with_params("homework_import", redirect_params))

    @app.route("/homework/<int:assignment_id>")
    @require_perm("homework.view")
    def homework_detail(assignment_id):
        conn = db.get_db()
        student_ids = homework_service.resolve_student_ids(
            conn, request.args.get("students")
        )
        statuses = _parse_homework_detail_statuses(request.args)
        assignment = homework_service.get_assignment(
            conn, assignment_id, student_ids=student_ids
        )
        if assignment is None:
            abort(404)
        page, page_size = paging.parse_page_args(request.args)
        students, meta = homework_service.list_assignment_students(
            conn, assignment_id, page, page_size, statuses, student_ids=student_ids
        )
        counts = homework_service.get_assignment_status_counts(
            conn, assignment_id, student_ids=student_ids
        )
        own_subject = (g.account["subject"] or "").strip()
        allowed = _subject_write_allowed(
            own_subject, can("homework.subject.other"), assignment["subject"]
        )
        can_record = can("homework.record") and allowed
        can_manage_this = can("homework.manage") and allowed
        filter_data = {
            "assignments": homework_service.list_assignments_brief(conn),
            "students": homework_service.list_active_students_brief(conn),
            "selected_student_ids": student_ids,
        }
        link_params = _filter_query_params(
            request.args, ("students", "statuses", "status")
        )
        export_url = (
            url_with_params(
                "homework_export_single",
                {"assignment_id": assignment_id, **link_params},
            )
            if meta["total"] > 0
            else ""
        )
        import_url = (
            url_with_params(
                "homework_import",
                {"assignment_id": assignment_id, **link_params},
            )
            if can_record
            else ""
        )
        pager = build_pager(meta)
        return render_template(
            "homework_detail.html",
            assignment=assignment,
            students=students,
            meta=meta,
            counts=counts,
            statuses=statuses,
            pager=pager,
            filter_data=filter_data,
            can_record=can_record,
            can_manage_this=can_manage_this,
            export_url=export_url,
            import_url=import_url,
        )

    @app.route("/homework/<int:assignment_id>/save", methods=["POST"])
    @require_perm("homework.record")
    def homework_save(assignment_id):
        conn = db.get_db()
        assignment = homework_service.get_assignment(conn, assignment_id)
        if assignment is None:
            abort(404)
        own_subject = (g.account["subject"] or "").strip()
        if not _subject_write_allowed(
            own_subject, can("homework.subject.other"), assignment["subject"]
        ):
            return permissions.forbidden_response("homework.subject.other")
        ok, message = homework_service.save_submissions(
            conn, assignment_id, request.form
        )
        flash(message, "success" if ok else "error")
        page = paging.parse_page(request.form.get("page", 1))
        params = {}
        for key in ("statuses", "students", "status"):
            if key in request.form:
                params[key] = request.form.get(key, "")
        if page > 1:
            params["page"] = page
        return redirect(
            url_for("homework_detail", assignment_id=assignment_id, **params)
        )
    grades_routes.register_grade_routes(app, build_pager)

    # ---------- 管理中心 ----------

    @app.route("/manage")
    def manage_index():
        if permissions.can_access_class():
            return redirect(url_for("manage_class"))
        for perm_key, endpoint in (
            ("account.view", "manage_accounts"),
            ("role.view", "manage_roles"),
            ("settings.view", "manage_settings"),
        ):
            if can(perm_key):
                return redirect(url_for(endpoint))
        return render_template(
            "manage/base_manage.html",
            active_tab="",
            forbidden_perm=None,
            forbidden_name="",
        ), 403

    def _class_students_redirect(form):
        s_group = (form.get("s_group") or "").strip()
        s_status = form.get("s_status", "1")
        if s_status not in ("1", "0", ""):
            s_status = "1"
        s_page = paging.parse_page(form.get("s_page", 1))
        params = {"s_status": s_status, "s_page": s_page}
        if s_group:
            params["s_group"] = s_group
        return redirect(url_for("manage_class", **params) + "#students")

    @app.route("/manage/class")
    def manage_class():
        if not permissions.can_access_class():
            return permissions.forbidden_response("class.view")
        conn = db.get_db()
        class_info = settings_service.get_all_settings(conn)

        s_group = (request.args.get("s_group") or "").strip()
        s_status = request.args.get("s_status", "1")
        if s_status not in ("1", "0", ""):
            s_status = "1"
        s_page = paging.parse_page(request.args.get("s_page", 1))
        page_size = paging.request_page_size(request.args)
        students, s_meta = students_service.list_students_for_manage(
            conn, s_page, page_size, s_group, s_status
        )
        group_counts = students_service.get_group_counts(conn, status=s_status)
        status_counts = students_service.get_status_counts(conn, s_group)
        s_pager = build_pager(s_meta, param_name="s_page")

        t_filter = request.args.get("t_filter", "all")
        if t_filter not in ("all", "active", "inactive"):
            t_filter = "all"
        t_page = paging.parse_page(request.args.get("t_page", 1))
        if can("account.view"):
            all_teachers = accounts_service.list_visible_accounts(
                conn, g.actor, {"type": "teacher"}
            )
        else:
            all_teachers = []
        teacher_counts = {
            "all": len(all_teachers),
            "active": sum(1 for item in all_teachers if item["active"]),
            "inactive": sum(1 for item in all_teachers if not item["active"]),
        }
        if t_filter == "active":
            filtered_teachers = [item for item in all_teachers if item["active"]]
        elif t_filter == "inactive":
            filtered_teachers = [item for item in all_teachers if not item["active"]]
        else:
            filtered_teachers = all_teachers
        teachers, t_meta = accounts_service.paginate_items(
            filtered_teachers, t_page, page_size
        )
        t_pager = build_pager(t_meta, param_name="t_page")
        return render_manage(
            "manage/class.html",
            "manage/_class_content.html",
            "class",
            class_info=class_info,
            students=students,
            s_meta=s_meta,
            s_pager=s_pager,
            s_group=s_group,
            s_status=s_status,
            group_counts=group_counts,
            status_counts=status_counts,
            teachers=teachers,
            t_meta=t_meta,
            t_pager=t_pager,
            t_filter=t_filter,
            teacher_counts=teacher_counts,
        )

    @app.route("/manage/class/info", methods=["POST"])
    @require_perm("class.edit")
    def manage_class_info_save():
        ok, message = settings_service.update_class_info(db.get_db(), request.form)
        flash(message, "success" if ok else "error")
        return redirect(url_for("manage_class") + "#class-info")

    @app.route("/manage/class/students/add", methods=["POST"])
    @require_perm("student.create")
    def manage_student_add():
        ok, message = students_service.create_student(db.get_db(), request.form)
        flash(message, "success" if ok else "error")
        return _class_students_redirect(request.form)

    @app.route("/manage/class/students/<int:student_id>/edit", methods=["POST"])
    @require_perm("student.edit")
    def manage_student_edit(student_id):
        ok, message = students_service.update_student(
            db.get_db(), student_id, request.form
        )
        flash(message, "success" if ok else "error")
        return _class_students_redirect(request.form)

    @app.route("/manage/class/students/<int:student_id>/delete", methods=["POST"])
    @require_perm("student.delete")
    def manage_student_delete(student_id):
        ok, message = students_service.deactivate_student(db.get_db(), student_id)
        flash(message, "success" if ok else "error")
        return _class_students_redirect(request.form)

    def _read_student_csv_upload():
        return csv_io.read_csv_upload(request.files.get("csv_file"))

    @app.route("/manage/class/students/import")
    @require_perm("student.create")
    def manage_student_import():
        return render_manage(
            "manage/student_import.html",
            "manage/_student_import_content.html",
            "class",
            preview=None,
            csv_text="",
            filename="",
        )

    @app.route("/manage/class/students/import/preview", methods=["POST"])
    @require_perm("student.create")
    def manage_student_import_preview():
        conn = db.get_db()
        text, filename, error = _read_student_csv_upload()
        if error:
            flash(error, "error")
            return redirect(url_for("manage_student_import"))
        preview, error = students_service.prepare_student_import(conn, text)
        if error:
            flash(error, "error")
            return redirect(url_for("manage_student_import"))
        return render_manage(
            "manage/student_import.html",
            "manage/_student_import_content.html",
            "class",
            preview=preview,
            csv_text=text,
            filename=filename,
        )

    @app.route("/manage/class/students/import/confirm", methods=["POST"])
    @require_perm("student.create")
    def manage_student_import_confirm():
        conn = db.get_db()
        csv_text = request.form.get("csv_text") or ""
        if not csv_text.strip():
            flash("导入内容已失效，请重新上传 CSV 文件", "error")
            return redirect(url_for("manage_student_import"))
        preview, error = students_service.prepare_student_import(conn, csv_text)
        if error:
            flash(error, "error")
            return redirect(url_for("manage_student_import"))
        duplicate_action = (request.form.get("duplicate_action") or "skip").strip()
        error_action = (request.form.get("error_action") or "skip").strip()
        if duplicate_action == "cancel" or error_action == "cancel":
            flash("已取消导入，未写入任何学生", "success")
            return redirect(url_for("manage_student_import"))
        if duplicate_action == "replace" and not can("student.edit"):
            return permissions.forbidden_response("student.edit")
        ok, message = students_service.import_students(
            conn,
            preview["entries"],
            duplicate_action=duplicate_action,
            error_action=error_action,
        )
        flash(message, "success" if ok else "error")
        if ok:
            return redirect(url_for("manage_class") + "#students")
        return redirect(url_for("manage_student_import"))

    @app.route("/manage/class/students/import/template.csv")
    @require_perm("student.create")
    def manage_student_import_template():
        buffer = io.StringIO(newline="")
        buffer.write("\ufeff")
        writer = csv.writer(buffer)
        writer.writerow(["学号", "姓名", "分组", "必点系数"])
        writer.writerow(["24001", "张三", "第一组", "1.0"])
        response = Response(
            buffer.getvalue().encode("utf-8"), mimetype="text/csv; charset=utf-8"
        )
        response.headers["Content-Disposition"] = (
            'attachment; filename="student-import-template.csv"; '
            "filename*=UTF-8''" + quote("学生导入模板.csv")
        )
        return response

    @app.route("/students/export.csv")
    def students_export():
        conn = db.get_db()
        can_manage_students = permissions.can_access_class()
        raw_columns = request.args.get("columns")
        if raw_columns is None:
            requested_columns = list(students_service.PUBLIC_EXPORT_COLUMNS)
        else:
            requested_columns = [
                part.strip()
                for part in raw_columns.split(",")
                if part.strip() in students_service.EXPORT_COLUMN_ORDER
            ]
        if request.args.get("export_submit") == "1" and not requested_columns:
            flash("请至少选择一列再导出", "error")
            if can_manage_students:
                return redirect(url_for("manage_class") + "#students")
            return redirect(url_for("students_list"))
        if any(
            column in students_service.PROTECTED_EXPORT_COLUMNS
            for column in requested_columns
        ) and not can_manage_students:
            return permissions.forbidden_response("class.view")
        selected_columns = [
            column
            for column in students_service.EXPORT_COLUMN_ORDER
            if column in requested_columns
        ] or list(students_service.PUBLIC_EXPORT_COLUMNS)
        group = (
            request.args.get("s_group") or request.args.get("group") or ""
        ).strip()
        q = (request.args.get("q") or "").strip()[:50]
        if can_manage_students:
            status = request.args.get("s_status", "1")
            if status not in ("0", "1", ""):
                status = "1"
        else:
            status = "1"
        students = students_service.list_students_for_export(
            conn, group=group, status=status, q=q
        )
        buffer = io.StringIO(newline="")
        buffer.write("\ufeff")
        writer = csv.writer(buffer)
        writer.writerow(
            [students_service.EXPORT_COLUMN_LABELS[column] for column in selected_columns]
        )
        for student in students:
            row_values = []
            for column in selected_columns:
                if column == "student_no":
                    row_values.append(student["student_no"])
                elif column == "name":
                    row_values.append(student["name"])
                elif column == "group_name":
                    row_values.append(student["group_name"])
                elif column == "weight_mult":
                    row_values.append("%g" % float(student["weight_mult"]))
                elif column == "status":
                    row_values.append("在册" if student["active"] else "已移出")
            writer.writerow(row_values)
        response = Response(
            buffer.getvalue().encode("utf-8"), mimetype="text/csv; charset=utf-8"
        )
        response.headers["Content-Disposition"] = (
            'attachment; filename="students.csv"; '
            "filename*=UTF-8''" + quote("学生名单.csv")
        )
        return response

    @app.route("/manage/class/teachers/<int:account_id>/edit", methods=["POST"])
    @require_perm("account.edit")
    def manage_teacher_edit(account_id):
        conn = db.get_db()
        target = accounts_service.load_account(conn, account_id)
        if target is None or not accounts_service.can_manage_account(
            conn, g.actor, target
        ):
            return permissions.forbidden_response("account.view")
        ok, message = accounts_service.update_profile(
            conn,
            g.actor,
            target,
            request.form.get("subject", ""),
            student_id=request.form.get("student_id"),
            update_student_link=target["type"] == "student",
            display_name=request.form.get("display_name", ""),
        )
        flash(message, "success" if ok else "error")
        default_url = url_for("manage_class") + "#teachers"
        return redirect(_safe_next(request.form.get("next"), default_url))

    @app.route("/manage/accounts")
    @require_perm("account.view")
    def manage_accounts():
        initial_type = (request.args.get("type") or "").strip()
        if initial_type not in ("teacher", "student"):
            initial_type = ""
        return render_manage(
            "manage/accounts.html",
            "manage/_accounts_content.html",
            "accounts",
            initial_type=initial_type,
            actor_id=g.account["id"],
        )

    @app.route("/manage/accounts/add", methods=["GET", "POST"])
    @require_perm("account.create")
    def manage_account_add():
        conn = db.get_db()
        form = {
            "username": "",
            "display_name": "",
            "subject": "",
            "type": request.args.get("type") or "teacher",
            "role_id": "",
            "student_id": "",
        }
        if form["type"] not in ("teacher", "student"):
            form["type"] = "teacher"
        if request.method == "POST":
            form = {
                "username": (request.form.get("username") or "").strip(),
                "display_name": (request.form.get("display_name") or "").strip(),
                "subject": (request.form.get("subject") or "").strip(),
                "type": request.form.get("type") or "teacher",
                "role_id": (request.form.get("role_id") or "").strip(),
                "student_id": (request.form.get("student_id") or "").strip(),
            }
            if form["type"] not in ("teacher", "student"):
                form["type"] = "teacher"
            ok, message = accounts_service.create_account(
                conn,
                g.actor,
                form["username"],
                request.form.get("password") or "",
                form["type"],
                request.form.get("role_id") or "",
                form["subject"],
                student_id=form["student_id"],
                display_name=form["display_name"],
                confirm_password=request.form.get("confirm_password") or "",
            )
            if ok:
                flash(message, "success")
                return redirect(url_for("manage_accounts"))
            flash(message, "error")
        roles = accounts_service.assignable_roles(conn, g.actor, "teacher")
        linkable_students = accounts_service.list_linkable_students(conn)
        return render_manage(
            "manage/account_add.html",
            "manage/_account_add_content.html",
            "accounts",
            form=form,
            roles=roles,
            linkable_students=linkable_students,
        )

    @app.route("/manage/accounts/<int:account_id>")
    @require_perm("account.view")
    def manage_account_detail(account_id):
        conn = db.get_db()
        target = accounts_service.load_account(conn, account_id)
        if target is None or not accounts_service.can_manage_account(
            conn, g.actor, target
        ):
            return permissions.forbidden_response("account.view")
        role = roles_service.get_role(conn, target["role_id"])
        role_perm_count = len(roles_service.effective_role_perms(conn, role)) if role else 0
        is_self = target["id"] == g.account["id"]
        assignable = []
        if can("account.assign_role") and not is_self:
            assignable = accounts_service.assignable_roles(conn, g.actor, target["type"])
        back = "teachers" if request.args.get("from") == "teachers" else "accounts"
        linked_student = None
        linkable_students = []
        if target["type"] == "student":
            if target["student_id"]:
                linked_student = students_service.get_student(
                    conn, target["student_id"], include_inactive=True
                )
            linkable_students = accounts_service.list_linkable_students(
                conn, exclude_account_id=target["id"]
            )
        return render_manage(
            "manage/account_detail.html",
            "manage/_account_detail_content.html",
            "accounts",
            target=target,
            role_perm_count=role_perm_count,
            assignable_roles=assignable,
            is_self=is_self,
            back=back,
            linked_student=linked_student,
            linkable_students=linkable_students,
        )

    @app.route("/manage/accounts/<int:account_id>/reset", methods=["POST"])
    @require_perm("account.edit")
    def manage_account_reset(account_id):
        conn = db.get_db()
        target = accounts_service.load_account(conn, account_id)
        if target is None or not accounts_service.can_manage_account(
            conn, g.actor, target
        ):
            return permissions.forbidden_response("account.view")
        ok, message = accounts_service.reset_password(
            conn,
            g.actor,
            target,
            request.form.get("password") or "",
            request.form.get("confirm_password") or "",
        )
        flash(message, "success" if ok else "error")
        default_url = url_for("manage_account_detail", account_id=account_id)
        return redirect(_safe_next(request.form.get("next"), default_url))

    @app.route("/manage/accounts/<int:account_id>/toggle", methods=["POST"])
    @require_perm("account.edit")
    def manage_account_toggle(account_id):
        conn = db.get_db()
        target = accounts_service.load_account(conn, account_id)
        if target is None or not accounts_service.can_manage_account(
            conn, g.actor, target
        ):
            return permissions.forbidden_response("account.view")
        ok, message = accounts_service.toggle_account(conn, g.actor, target)
        flash(message, "success" if ok else "error")
        return redirect(_safe_next(request.form.get("next"), url_for("manage_accounts")))

    @app.route("/manage/accounts/<int:account_id>/role", methods=["POST"])
    @require_perm("account.assign_role")
    def manage_account_role(account_id):
        conn = db.get_db()
        target = accounts_service.load_account(conn, account_id)
        if target is None or not accounts_service.can_manage_account(
            conn, g.actor, target
        ):
            return permissions.forbidden_response("account.view")
        ok, message = accounts_service.change_account_role(
            conn, g.actor, target, request.form.get("role_id") or ""
        )
        flash(message, "success" if ok else "error")
        default_url = url_for("manage_account_detail", account_id=account_id)
        return redirect(_safe_next(request.form.get("next"), default_url))

    @app.route("/manage/roles")
    @require_perm("role.view")
    def manage_roles():
        conn = db.get_db()
        page, page_size = paging.parse_page_args(request.args)
        roles = roles_service.list_visible_roles(conn, g.actor)
        paged, meta = accounts_service.paginate_items(roles, page, page_size)
        pager = build_pager(meta)
        return render_manage(
            "manage/roles.html",
            "manage/_roles_content.html",
            "roles",
            roles=paged,
            meta=meta,
            pager=pager,
        )

    @app.route("/manage/roles/add", methods=["GET", "POST"])
    @require_perm("role.create")
    def manage_role_add():
        conn = db.get_db()
        form = {"name": "", "description": ""}
        if request.method == "POST":
            form = {
                "name": (request.form.get("name") or "").strip(),
                "description": (request.form.get("description") or "").strip(),
            }
            ok, message = roles_service.create_role(
                conn, form["name"], form["description"]
            )
            if ok:
                flash(message, "success")
                return redirect(url_for("manage_roles"))
            flash(message, "error")
        return render_manage(
            "manage/role_add.html",
            "manage/_role_add_content.html",
            "roles",
            form=form,
        )

    @app.route("/manage/roles/reset-defaults", methods=["POST"])
    @require_perm("role.grant")
    def manage_roles_reset_defaults():
        if not g.is_super_admin:
            return permissions.forbidden_response("role.grant")
        ok, message = roles_service.reset_system_defaults(db.get_db())
        flash(message, "success" if ok else "error")
        return redirect(url_for("manage_roles"))

    @app.route("/manage/roles/<int:role_id>/permissions", methods=["GET", "POST"])
    @require_perm("role.grant")
    def manage_role_permissions(role_id):
        conn = db.get_db()
        role = roles_service.get_role(conn, role_id)
        if role is None:
            abort(404)
        if not roles_service.can_manage_role(conn, g.actor, role):
            return permissions.forbidden_response("role.grant")
        editable = roles_service.can_grant_role(conn, g.actor, role)
        if request.method == "POST":
            if not editable:
                return permissions.forbidden_response("role.grant")
            submitted = request.form.getlist("perms")
            ok, message = roles_service.grant_role_permissions(
                conn, g.actor, role, submitted
            )
            flash(message, "success" if ok else "error")
            return redirect(url_for("manage_role_permissions", role_id=role_id))

        role_perms = roles_service.effective_role_perms(conn, role)
        implications = permissions.load_implications(conn)
        groups = []
        for group_name in permissions.PERMISSION_GROUPS:
            items = []
            for item in permissions.PERMISSION_CATALOG:
                if item["group_name"] != group_name:
                    continue
                available = editable and (
                    g.is_super_admin or item["key"] in g.perms
                )
                items.append(
                    {
                        "key": item["key"],
                        "name": item["name"],
                        "description": item["description"],
                        "requires": " ".join(
                            permissions.implied_keys(item["key"], implications)
                        ),
                        "checked": item["key"] in role_perms,
                        "disabled": not available,
                    }
                )
            if items:
                groups.append({"name": group_name, "items": items})
        notice = None
        if role["code"] == "super_admin":
            notice = "超级管理员始终拥有全部权限，不可修改。"
        elif not editable:
            if not g.is_super_admin and role["id"] == g.account["role_id"]:
                notice = "不能修改自己所属角色的权限。"
            elif role["is_system"] and not g.is_super_admin:
                notice = "系统角色的权限仅超级管理员可修改。"
            else:
                notice = "当前账号不能修改该角色的权限。"
        return render_manage(
            "manage/role_permissions.html",
            "manage/_role_permissions_content.html",
            "roles",
            role=role,
            groups=groups,
            editable=editable,
            notice=notice,
        )

    @app.route("/manage/roles/<int:role_id>/edit", methods=["POST"])
    @require_perm("role.edit")
    def manage_role_edit(role_id):
        conn = db.get_db()
        role = roles_service.get_role(conn, role_id)
        if role is None:
            abort(404)
        ok, message = roles_service.update_role_meta(
            conn,
            g.actor,
            role,
            request.form.get("name", ""),
            request.form.get("description", ""),
        )
        flash(message, "success" if ok else "error")
        return redirect(url_for("manage_roles"))

    @app.route("/manage/roles/<int:role_id>/delete", methods=["POST"])
    @require_perm("role.delete")
    def manage_role_delete(role_id):
        conn = db.get_db()
        role = roles_service.get_role(conn, role_id)
        if role is None:
            abort(404)
        ok, message = roles_service.delete_role(conn, g.actor, role)
        flash(message, "success" if ok else "error")
        return redirect(url_for("manage_roles"))

    @app.route("/manage/settings", methods=["GET"])
    @require_perm("settings.view")
    def manage_settings():
        conn = db.get_db()
        system_info = {
            "database": os.path.basename(app.config.get("DATABASE", db.DATABASE_PATH)),
            "accounts": accounts_service.count_accounts(conn),
            "version": APP_VERSION,
        }
        return render_manage(
            "manage/settings.html",
            "manage/_settings_content.html",
            "settings",
            system_info=system_info,
        )

    @app.route("/personalize")
    def personalize_page():
        return render_template("personalize.html")

    @app.route("/404")
    def page_404():
        abort(404)


def create_app(config=None):
    app = Flask(__name__)
    app.config["DATABASE"] = os.environ.get("CLASSMATE_DB") or db.DATABASE_PATH
    app.config["SECRET_KEY"] = (
        os.environ.get("CLASSMATE_SECRET_KEY") or _load_secret_key()
    )
    if config:
        app.config.update(config)
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_SECURE"] = _env_flag("CLASSMATE_COOKIE_SECURE")
    app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=3650)
    app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024

    _configure_logging(app)

    db.init_app(app)
    auth.init_app(app)
    csrf.init_app(app)
    api.init_app(app)

    database_path = os.path.abspath(app.config["DATABASE"])
    database_dir = os.path.dirname(database_path)
    if database_dir and not os.path.isdir(database_dir):
        os.makedirs(database_dir, exist_ok=True)
    with app.app_context():
        conn = db.connect(database_path)
        try:
            db.apply_schema(conn)
            seed.init_system_data(conn)
            cleared = user_sessions.clear_all(conn)
            if cleared:
                app.logger.info("已清除 %d 个历史登录会话", cleared)
        finally:
            conn.close()

    register_error_handlers(app)
    register_routes(app)
    _configure_security_headers(app)
    app.logger.info("ClassMate 已初始化，数据库：%s", database_path)
    return app


def main():
    parser = argparse.ArgumentParser(description="ClassMate 班级助手")
    parser.add_argument(
        "--host",
        default=os.environ.get("CLASSMATE_HOST") or os.environ.get("HOST") or "127.0.0.1",
        help="监听地址；局域网访问使用 0.0.0.0",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("CLASSMATE_PORT") or os.environ.get("PORT") or "5000"),
        help="监听端口",
    )
    parser.add_argument(
        "--database",
        default=None,
        help="数据库文件路径；默认读取 CLASSMATE_DB 或使用 data.db",
    )
    args = parser.parse_args()
    config = {}
    if args.database:
        config["DATABASE"] = os.path.abspath(args.database)
    application = create_app(config or None)
    application.run(host=args.host, port=args.port, debug=False)


if __name__ == "__main__":
    main()
