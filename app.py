import argparse
import csv
import io
import logging
import math
import os
import secrets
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
import seed
from services import accounts as accounts_service
from services import auth, csrf, paging, permissions
from services import homework as homework_service
from services import roles as roles_service
from services import rollcall as rollcall_service
from services import settings as settings_service
from services import stats as stats_service
from services import students as students_service
from services.common import json_error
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
                session.clear()
                session["uid"] = account_id
                flash("管理员账号已创建，请完善班级信息", "success")
                return redirect(url_for("manage_class"))
        return render_template("setup.html", error=error, username=username)

    @app.route("/login", methods=["GET", "POST"])
    def login():
        conn = db.get_db()
        error = None
        username = ""
        if request.method == "POST":
            username = (request.form.get("username") or "").strip()
            password = request.form.get("password") or ""
            account, error = accounts_service.authenticate(conn, username, password)
            if account is not None:
                session.clear()
                session["uid"] = account["id"]
                return redirect(url_for("dashboard"))
        return render_template("login.html", error=error, username=username)

    @app.route("/logout", methods=["POST"])
    def logout():
        session.clear()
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
                        "title": "我的加权总评",
                        "desc": "当前成绩汇总",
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
                    "label": "加权总评",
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
            pending = stats_service.pending_exam_count(conn)
            if pending:
                todos.append(
                    {
                        "title": "待录入成绩的成绩项",
                        "desc": "还有学生缺少成绩记录的成绩项",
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
                    "label": "班级平均分",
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
            rollcall_data=rollcall_data,
            homework_data=homework_data,
            grades_data=grades_data,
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
        raw_statuses = request.args.get("statuses")
        if raw_statuses is None:
            filter_key = request.args.get("filter", "all")
            if filter_key in homework_service.STATUS_FILTERS:
                active_statuses = [filter_key]
            else:
                active_statuses = list(homework_service.STATUS_FILTERS)
        else:
            active_statuses = []
            for part in raw_statuses.split(","):
                key = part.strip()
                if key in homework_service.STATUS_FILTERS and key not in active_statuses:
                    active_statuses.append(key)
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
        return render_template(
            "homework.html",
            assignments=assignments,
            meta=meta,
            pager=pager,
            filter_counts=filter_counts,
            active_statuses=active_statuses,
            warnings=warnings,
            filter_data=filter_data,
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
    @require_perm("homework.export")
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

    @app.route("/homework/<int:assignment_id>")
    @require_perm("homework.view")
    def homework_detail(assignment_id):
        conn = db.get_db()
        student_ids = homework_service.resolve_student_ids(
            conn, request.args.get("students")
        )
        raw_statuses = request.args.get("statuses")
        if raw_statuses is None:
            legacy_status = request.args.get("status", "")
            if legacy_status in homework_service.STATUSES:
                statuses = [legacy_status]
            else:
                statuses = list(homework_service.STATUSES)
        else:
            statuses = []
            for part in raw_statuses.split(","):
                key = part.strip()
                if key in homework_service.STATUSES and key not in statuses:
                    statuses.append(key)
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
    # ---------- 成绩分析 ----------

    def _active_students_brief(conn):
        rows = conn.execute(
            "SELECT id, student_no, name, group_name FROM students WHERE active = 1 "
            "ORDER BY student_no ASC, id ASC"
        ).fetchall()
        return [dict(row) for row in rows]

    def _exam_option(exam):
        return {
            "id": exam["id"],
            "name": exam["name"],
            "subject": exam["subject"],
            "label": "%s（%s）" % (exam["name"], _exam_subject_label(exam["subject"])),
        }

    @app.route("/grades")
    @require_perm("grades.view")
    def grades_list():
        conn = db.get_db()
        selected_exam_ids = _resolve_selected_ids(
            conn,
            request.args.get("exams"),
            "SELECT id FROM exams ORDER BY id ASC",
        )
        selected_student_ids = _resolve_selected_ids(
            conn,
            request.args.get("students"),
            "SELECT id FROM students WHERE active = 1 ORDER BY student_no ASC, id ASC",
        )
        grade_settings = stats_service.get_grade_settings(conn)
        requested_mode = (request.args.get("mode") or "").strip()
        if requested_mode in stats_service.FORMULA_MODES:
            formula_mode = requested_mode
        else:
            formula_mode = grade_settings["formula_mode"]
        raw_bonus = request.args.get("bonus")
        if raw_bonus in ("0", "1"):
            include_bonus = raw_bonus == "1"
        else:
            include_bonus = grade_settings["include_bonus"]
        levels = stats_service.list_grade_levels(conn)
        records = stats_service.compute_grades(
            conn,
            exam_ids=selected_exam_ids,
            student_ids=selected_student_ids,
            formula_mode=formula_mode,
            include_bonus=include_bonus,
            levels=levels,
        )
        summary = stats_service.summarize(records, levels)
        page, page_size = paging.parse_page_args(request.args)
        meta = paging.page_meta(len(records), page, page_size)
        paged_records = records[meta["offset"]:meta["offset"] + page_size]
        all_exams = stats_service.list_exams(conn)
        selected_exam_set = set(selected_exam_ids)
        exams = [exam for exam in all_exams if exam["id"] in selected_exam_set]
        effective_formula_mode = stats_service.resolve_formula_mode(formula_mode, exams)
        students = _active_students_brief(conn)
        filter_data = {
            "exams": [_exam_option(exam) for exam in all_exams],
            "students": students,
            "selected_exam_ids": selected_exam_ids,
            "selected_student_ids": selected_student_ids,
        }
        pager = build_pager(meta)
        selection = {
            "exam_ids": selected_exam_ids,
            "student_ids": selected_student_ids,
        }
        return render_template(
            "grades.html",
            records=paged_records,
            exams=exams,
            summary=summary,
            levels=levels,
            meta=meta,
            pager=pager,
            selection=selection,
            selected_exam_ids=selected_exam_ids,
            selected_student_ids=selected_student_ids,
            formula_mode=formula_mode,
            effective_formula_mode=effective_formula_mode,
            include_bonus=include_bonus,
            grade_settings=grade_settings,
            filter_data=filter_data,
        )

    @app.route("/grades/edit", methods=["GET", "POST"])
    @require_perm("grades.record")
    def grades_edit():
        conn = db.get_db()
        own_subject = (g.account["subject"] or "").strip()
        allow_other = can("grades.subject.other")
        all_exams = stats_service.list_exams(conn)
        editable_exams = [
            exam
            for exam in all_exams
            if _subject_write_allowed(own_subject, allow_other, exam["subject"])
        ]
        editable_ids = {exam["id"] for exam in editable_exams}
        editable_exam_map = {exam["id"]: exam for exam in editable_exams}
        active_students = _active_students_brief(conn)
        active_student_ids = {student["id"] for student in active_students}

        if request.method == "POST":
            raw_exams = request.form.get("exams")
            if raw_exams is None:
                allowed_exam_ids = [exam["id"] for exam in editable_exams]
            else:
                parsed_exams = _parse_csv_ids(raw_exams) or []
                allowed_exam_ids = [eid for eid in parsed_exams if eid in editable_ids]
            allowed_exam_set = set(allowed_exam_ids)
            page = paging.parse_page(request.form.get("page", 1))
            cells = []
            seen_cells = set()
            for key in request.form.keys():
                for prefix in ("score_", "bonus_", "absent_"):
                    if not key.startswith(prefix):
                        continue
                    parts = key[len(prefix):].split("_")
                    if len(parts) != 2:
                        break
                    try:
                        student_id = int(parts[0])
                        exam_id = int(parts[1])
                    except ValueError:
                        break
                    pair = (student_id, exam_id)
                    if pair not in seen_cells:
                        seen_cells.add(pair)
                        cells.append(pair)
                    break
            entries = []
            error = None
            for student_id, exam_id in cells:
                if exam_id not in allowed_exam_set:
                    continue
                if student_id not in active_student_ids:
                    continue
                exam = editable_exam_map[exam_id]
                absent_raw = (
                    request.form.get("absent_%d_%d" % (student_id, exam_id)) or ""
                ).strip().lower()
                if absent_raw in ("1", "on", "true"):
                    entries.append(("absent", exam_id, student_id, None, 0.0))
                    continue
                raw_score = (
                    request.form.get("score_%d_%d" % (student_id, exam_id)) or ""
                ).strip()
                raw_bonus = (
                    request.form.get("bonus_%d_%d" % (student_id, exam_id)) or ""
                ).strip()
                if raw_score == "":
                    if raw_bonus != "":
                        error = "附加分必须配合分数填写"
                        break
                    entries.append(("unset", exam_id, student_id, None, 0.0))
                    continue
                try:
                    score_value = float(raw_score)
                except ValueError:
                    error = "分数必须是数字"
                    break
                if not math.isfinite(score_value):
                    error = "分数必须是数字"
                    break
                min_score = float(exam["min_score"])
                max_score = float(exam["max_score"])
                if score_value < min_score or score_value > max_score:
                    error = "分数必须在 %g 到 %g 之间" % (min_score, max_score)
                    break
                if raw_bonus == "":
                    bonus_value = 0.0
                else:
                    try:
                        bonus_value = float(raw_bonus)
                    except ValueError:
                        error = "附加分必须是数字"
                        break
                    if not math.isfinite(bonus_value):
                        error = "附加分必须是数字"
                        break
                    bonus_max = float(exam["bonus_max"])
                    if bonus_value < 0 or bonus_value > bonus_max:
                        error = "附加分必须在 0 到 %g 之间" % bonus_max
                        break
                entries.append(
                    ("scored", exam_id, student_id, score_value, bonus_value)
                )
            if error:
                flash(error, "error")
            else:
                for kind, exam_id, student_id, score_value, bonus_value in entries:
                    if kind == "absent":
                        conn.execute(
                            "INSERT INTO scores (exam_id, student_id, score, absent, bonus) "
                            "VALUES (?, ?, NULL, 1, 0) "
                            "ON CONFLICT(exam_id, student_id) DO UPDATE SET "
                            "score = NULL, absent = 1, bonus = 0",
                            (exam_id, student_id),
                        )
                    elif kind == "unset":
                        conn.execute(
                            "DELETE FROM scores WHERE exam_id = ? AND student_id = ?",
                            (exam_id, student_id),
                        )
                    else:
                        conn.execute(
                            "INSERT INTO scores (exam_id, student_id, score, absent, bonus) "
                            "VALUES (?, ?, ?, 0, ?) "
                            "ON CONFLICT(exam_id, student_id) DO UPDATE SET "
                            "score = excluded.score, absent = 0, bonus = excluded.bonus",
                            (exam_id, student_id, score_value, bonus_value),
                        )
                conn.commit()
                flash("成绩已保存", "success")
            params = {}
            if "exams" in request.form:
                params["exams"] = request.form.get("exams", "")
            if "students" in request.form:
                params["students"] = request.form.get("students", "")
            if page > 1:
                params["page"] = page
            return redirect(url_for("grades_edit", **params))

        parsed_exams = _parse_csv_ids(request.args.get("exams"))
        if parsed_exams is None:
            selected_exam_ids = [exam["id"] for exam in editable_exams]
        else:
            selected_exam_ids = [eid for eid in parsed_exams if eid in editable_ids]
        parsed_students = _parse_csv_ids(request.args.get("students"))
        if parsed_students is None:
            selected_student_ids = [student["id"] for student in active_students]
        else:
            selected_student_ids = [
                sid for sid in parsed_students if sid in active_student_ids
            ]
        selected_student_set = set(selected_student_ids)
        ordered_selected_students = [
            student for student in active_students if student["id"] in selected_student_set
        ]
        selected_exam_set = set(selected_exam_ids)
        displayed_exams = [
            exam for exam in editable_exams if exam["id"] in selected_exam_set
        ]
        page, page_size = paging.parse_page_args(request.args)
        meta = paging.page_meta(len(ordered_selected_students), page, page_size)
        page_students = ordered_selected_students[
            meta["offset"]:meta["offset"] + page_size
        ]
        displayed_exam_ids = [exam["id"] for exam in displayed_exams]
        scores_map = {}
        if page_students and displayed_exam_ids:
            page_student_ids = [student["id"] for student in page_students]
            placeholders_s = ",".join("?" for _ in page_student_ids)
            placeholders_e = ",".join("?" for _ in displayed_exam_ids)
            score_rows = conn.execute(
                "SELECT exam_id, student_id, score, bonus, absent FROM scores "
                "WHERE student_id IN (" + placeholders_s + ") "
                "AND exam_id IN (" + placeholders_e + ")",
                page_student_ids + displayed_exam_ids,
            ).fetchall()
            for row in score_rows:
                scores_map[(row["exam_id"], row["student_id"])] = row
        rows_out = []
        for student in page_students:
            values = {}
            for exam in displayed_exams:
                row = scores_map.get((exam["id"], student["id"]))
                if row is None:
                    values[exam["id"]] = {"score": "", "bonus": "", "absent": False}
                elif row["absent"]:
                    values[exam["id"]] = {"score": "", "bonus": "", "absent": True}
                elif row["score"] is None:
                    values[exam["id"]] = {"score": "", "bonus": "", "absent": False}
                else:
                    bonus_value = float(row["bonus"] or 0.0)
                    values[exam["id"]] = {
                        "score": "%g" % float(row["score"]),
                        "bonus": "" if bonus_value == 0 else "%g" % bonus_value,
                        "absent": False,
                    }
            rows_out.append(
                {
                    "id": student["id"],
                    "student_no": student["student_no"],
                    "name": student["name"],
                    "scores": values,
                }
            )
        subject_blocked = not allow_other and not own_subject
        can_record_any = bool(editable_exams)
        filter_exams = []
        for exam in editable_exams:
            item = dict(exam)
            item["label"] = _exam_option(exam)["label"]
            filter_exams.append(item)
        filter_data = {
            "exams": filter_exams,
            "students": active_students,
            "selected_exam_ids": selected_exam_ids,
            "selected_student_ids": selected_student_ids,
        }
        pager = build_pager(meta)
        return render_template(
            "grades_edit.html",
            displayed_exams=displayed_exams,
            rows=rows_out,
            meta=meta,
            pager=pager,
            filter_data=filter_data,
            can_record_any=can_record_any,
            subject_blocked=subject_blocked,
            selected_exam_ids=selected_exam_ids,
            selected_student_ids=selected_student_ids,
        )

    @app.route("/grades/exams", methods=["GET", "POST"])
    @require_perm("grades.manage")
    def grades_exams():
        conn = db.get_db()
        own_subject = (g.account["subject"] or "").strip()
        subject_editable = can("grades.subject.other")
        subject_blocked = not subject_editable and not own_subject
        form = {
            "name": "",
            "weight": "",
            "subject": own_subject,
            "min_score": "0",
            "max_score": "100",
            "bonus_max": "0",
        }
        if request.method == "POST":
            posted_subject = (request.form.get("subject") or "").strip()
            form = {
                "name": (request.form.get("name") or "").strip(),
                "weight": (request.form.get("weight") or "").strip(),
                "subject": posted_subject if subject_editable else own_subject,
                "min_score": (request.form.get("min_score") or "0").strip(),
                "max_score": (request.form.get("max_score") or "100").strip(),
                "bonus_max": (request.form.get("bonus_max") or "0").strip(),
            }
            subject, subject_error = _resolve_subject(
                own_subject, subject_editable, posted_subject
            )
            if subject_error:
                flash(subject_error, "error")
            else:
                if subject_editable and not posted_subject:
                    form["subject"] = subject
                ok, message = stats_service.create_exam(
                    conn,
                    form["name"],
                    form["weight"],
                    subject,
                    form["min_score"],
                    form["max_score"],
                    form["bonus_max"],
                )
                if ok:
                    flash(message, "success")
                    return redirect(url_for("grades_exams"))
                flash(message, "error")
        exams = stats_service.list_exams(conn)
        weight_groups = {}
        for exam in exams:
            label = _exam_subject_label(exam["subject"])
            weight_groups[label] = weight_groups.get(label, 0.0) + float(exam["weight"])
        subject_weights = [
            {"subject": label, "total": total}
            for label, total in weight_groups.items()
        ]
        weight_warnings = [
            item for item in subject_weights if abs(item["total"] - 1.0) > 1e-6
        ]
        levels = stats_service.list_grade_levels(conn)
        grade_settings = stats_service.get_grade_settings(conn)
        return render_template(
            "grades_exams.html",
            exams=exams,
            subject_weights=subject_weights,
            weight_warnings=weight_warnings,
            levels=levels,
            grade_settings=grade_settings,
            form=form,
            own_subject=own_subject,
            subject_editable=subject_editable,
            subject_blocked=subject_blocked,
        )

    @app.route("/grades/exams/<int:exam_id>/edit", methods=["POST"])
    @require_perm("grades.manage")
    def grades_exam_edit(exam_id):
        conn = db.get_db()
        exam = stats_service.get_exam(conn, exam_id)
        if exam is None:
            abort(404)
        own_subject = (g.account["subject"] or "").strip()
        subject_editable = can("grades.subject.other")
        if not _subject_write_allowed(own_subject, subject_editable, exam["subject"]):
            return permissions.forbidden_response("grades.subject.other")
        posted_subject = (request.form.get("subject") or "").strip()
        if not subject_editable and posted_subject and posted_subject != own_subject:
            return permissions.forbidden_response("grades.subject.other")
        subject, subject_error = _resolve_subject(
            own_subject, subject_editable, posted_subject
        )
        if subject_error:
            flash(subject_error, "error")
            return redirect(url_for("grades_exams"))
        ok, message = stats_service.update_exam(
            conn,
            exam_id,
            (request.form.get("name") or "").strip(),
            (request.form.get("weight") or "").strip(),
            subject,
            (request.form.get("min_score") or "0").strip(),
            (request.form.get("max_score") or "100").strip(),
            (request.form.get("bonus_max") or "0").strip(),
        )
        flash(message, "success" if ok else "error")
        return redirect(url_for("grades_exams"))

    @app.route("/grades/exams/<int:exam_id>/delete", methods=["POST"])
    @require_perm("grades.manage")
    def grades_exam_delete(exam_id):
        conn = db.get_db()
        exam = stats_service.get_exam(conn, exam_id)
        if exam is None:
            abort(404)
        own_subject = (g.account["subject"] or "").strip()
        if not _subject_write_allowed(
            own_subject, can("grades.subject.other"), exam["subject"]
        ):
            return permissions.forbidden_response("grades.subject.other")
        ok, message = stats_service.delete_exam(conn, exam_id)
        flash(message, "success" if ok else "error")
        return redirect(url_for("grades_exams"))

    @app.route("/grades/config", methods=["POST"])
    @require_perm("grades.manage")
    def grades_config_save():
        ok, message = stats_service.update_grade_settings(
            db.get_db(), request.form
        )
        flash(message, "success" if ok else "error")
        return redirect(url_for("grades_exams"))

    @app.route("/grades/levels/add", methods=["POST"])
    @require_perm("grades.manage")
    def grades_level_add():
        ok, message = stats_service.create_grade_level(
            db.get_db(),
            request.form.get("name", ""),
            request.form.get("min_score", ""),
        )
        flash(message, "success" if ok else "error")
        return redirect(url_for("grades_exams"))

    @app.route("/grades/levels/<int:level_id>/edit", methods=["POST"])
    @require_perm("grades.manage")
    def grades_level_edit(level_id):
        ok, message = stats_service.update_grade_level(
            db.get_db(),
            level_id,
            request.form.get("name", ""),
            request.form.get("min_score", ""),
        )
        flash(message, "success" if ok else "error")
        return redirect(url_for("grades_exams"))

    @app.route("/grades/levels/<int:level_id>/delete", methods=["POST"])
    @require_perm("grades.manage")
    def grades_level_delete(level_id):
        ok, message = stats_service.delete_grade_level(db.get_db(), level_id)
        flash(message, "success" if ok else "error")
        return redirect(url_for("grades_exams"))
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
            conn, g.actor, target, request.form.get("password") or ""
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
