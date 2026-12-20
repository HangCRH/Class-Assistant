import argparse
import csv
import io
import logging
import os
import secrets
from urllib.parse import urlsplit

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
        display_name = account["display_name"] or account["username"]
        type_label = "老师" if account["type"] == "teacher" else "学生"
        class_settings = settings_service.get_all_settings(conn)

        if account["type"] == "student":
            student = None
            if account["student_id"]:
                student = students_service.get_student(conn, account["student_id"])
            if student is None:
                return render_template(
                    "dashboard.html",
                    display_name=display_name,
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
                display_name=display_name,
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
            )

        quick_links = []
        if can("class.view"):
            quick_links.append({"href": url_for("manage_class"), "label": "班级设置"})
        if can("account.view"):
            quick_links.append({"href": url_for("manage_accounts"), "label": "账号管理"})
        if can("settings.view"):
            quick_links.append({"href": url_for("manage_settings"), "label": "系统设置"})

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
        if can("grades.edit"):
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
            display_name=display_name,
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

    # ---------- 加权点名 ----------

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
        filter_key = request.args.get("filter", "all")
        if filter_key not in ("all", "in_progress", "closed", "missing"):
            filter_key = "all"
        page = paging.parse_page(request.args.get("page", 1))
        assignments, meta = homework_service.list_assignments(
            conn, page, 10, filter_key
        )
        filter_counts = homework_service.get_assignment_filter_counts(conn)
        warnings = homework_service.missing_streaks(conn, 2)[:10]
        pager = build_pager(meta)
        return render_template(
            "homework.html",
            assignments=assignments,
            meta=meta,
            filter_key=filter_key,
            filter_counts=filter_counts,
            warnings=warnings,
            pager=pager,
        )

    @app.route("/homework/add", methods=["GET", "POST"])
    @require_perm("homework.create")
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

    @app.route("/homework/export.csv")
    @require_perm("homework.export")
    def homework_export():
        warnings = homework_service.missing_streaks(db.get_db(), 2)
        buffer = io.StringIO(newline="")
        buffer.write("\ufeff")
        writer = csv.writer(buffer)
        writer.writerow(["学号", "姓名", "分组", "连续未交次数"])
        for item in warnings:
            writer.writerow(
                [item["student_no"], item["name"], item["group_name"], item["streak"]]
            )
        response = Response(
            buffer.getvalue().encode("utf-8"), mimetype="text/csv; charset=utf-8"
        )
        response.headers["Content-Disposition"] = (
            'attachment; filename="homework-warnings.csv"'
        )
        return response

    @app.route("/homework/<int:assignment_id>")
    @require_perm("homework.view")
    def homework_detail(assignment_id):
        conn = db.get_db()
        assignment = homework_service.get_assignment(conn, assignment_id)
        if assignment is None:
            abort(404)
        status = request.args.get("status", "")
        if status not in ("", "submitted", "late", "missing"):
            status = ""
        page = paging.parse_page(request.args.get("page", 1))
        students, meta = homework_service.list_assignment_students(
            conn, assignment_id, page, 20, status
        )
        counts = homework_service.get_assignment_status_counts(conn, assignment_id)
        pager = build_pager(meta)
        return render_template(
            "homework_detail.html",
            assignment=assignment,
            students=students,
            meta=meta,
            counts=counts,
            status=status,
            pager=pager,
        )

    @app.route("/homework/<int:assignment_id>/save", methods=["POST"])
    @require_perm("homework.edit")
    def homework_save(assignment_id):
        conn = db.get_db()
        assignment = homework_service.get_assignment(conn, assignment_id)
        if assignment is None:
            abort(404)
        ok, message = homework_service.save_submissions(
            conn, assignment_id, request.form
        )
        flash(message, "success" if ok else "error")
        status = request.form.get("status", "")
        if status not in ("", "submitted", "late", "missing"):
            status = ""
        page = paging.parse_page(request.form.get("page", 1))
        params = {}
        if status:
            params["status"] = status
        if page > 1:
            params["page"] = page
        return redirect(url_for("homework_detail", assignment_id=assignment_id, **params))

    # ---------- 成绩分析 ----------

    @app.route("/grades")
    @require_perm("grades.view")
    def grades_list():
        conn = db.get_db()
        group = (request.args.get("group") or "").strip()
        subject = (request.args.get("subject") or "").strip()
        subject_counts = stats_service.get_exam_subject_counts(conn)
        subject_names = {item["name"] for item in subject_counts["subjects"]}
        if subject not in subject_names:
            subject = ""
        records = stats_service.compute_grades(conn, subject=subject or None)
        group_counts = students_service.get_group_counts(conn, status="1")
        if group:
            records = [item for item in records if item["group_name"] == group]
        summary = stats_service.summarize(records)
        page = paging.parse_page(request.args.get("page", 1))
        meta = paging.page_meta(len(records), page, 20)
        start = meta["offset"]
        paged = records[start:start + 20]
        exams = stats_service.list_exams(conn, subject=subject or None)
        pager = build_pager(meta)
        return render_template(
            "grades.html",
            records=paged,
            exams=exams,
            summary=summary,
            meta=meta,
            group=group,
            group_counts=group_counts,
            subject=subject,
            subject_counts=subject_counts,
            pager=pager,
        )

    @app.route("/grades/edit", methods=["GET", "POST"])
    @require_perm("grades.edit")
    def grades_edit():
        conn = db.get_db()
        exams = stats_service.list_exams(conn)
        exam_by_id = {str(exam["id"]): exam for exam in exams}
        exam_id_set = set(exam_by_id)
        subject_counts = stats_service.get_exam_subject_counts(conn)
        subject_names = {item["name"] for item in subject_counts["subjects"]}

        def normalize_filters(raw_subject, raw_exam):
            subject_filter = (raw_subject or "").strip()
            if subject_filter not in subject_names:
                subject_filter = ""
            exam_filter = (raw_exam or "").strip()
            if exam_filter not in exam_id_set:
                exam_filter = ""
            elif subject_filter and (
                _exam_subject_label(exam_by_id[exam_filter]["subject"])
                != subject_filter
            ):
                exam_filter = ""
            return subject_filter, exam_filter

        if request.method == "POST":
            subject_filter, exam_filter = normalize_filters(
                request.form.get("subject"), request.form.get("exam")
            )
            allowed_exam_ids = {
                exam["id"]
                for exam in exams
                if not subject_filter
                or _exam_subject_label(exam["subject"]) == subject_filter
            }
            page = paging.parse_page(request.form.get("page", 1))
            entries = []
            error = None
            for key in request.form.keys():
                if not key.startswith("score_"):
                    continue
                parts = key.split("_")
                if len(parts) != 3:
                    continue
                try:
                    student_id = int(parts[1])
                    exam_id = int(parts[2])
                except ValueError:
                    continue
                if exam_id not in allowed_exam_ids:
                    continue
                raw = (request.form.get(key) or "").strip()
                if raw == "":
                    entries.append((exam_id, student_id, None))
                    continue
                try:
                    value = float(raw)
                except ValueError:
                    error = "分数必须是数字"
                    break
                if value < 0 or value > 100:
                    error = "分数必须在 0 到 100 之间"
                    break
                entries.append((exam_id, student_id, value))
            if error:
                flash(error, "error")
            else:
                for exam_id, student_id, value in entries:
                    exists = conn.execute(
                        "SELECT 1 FROM students WHERE id = ? AND active = 1",
                        (student_id,),
                    ).fetchone()
                    if exists is None:
                        continue
                    conn.execute(
                        "INSERT INTO scores (exam_id, student_id, score) VALUES (?, ?, ?) "
                        "ON CONFLICT(exam_id, student_id) DO UPDATE SET score = excluded.score",
                        (exam_id, student_id, value),
                    )
                conn.commit()
                if entries:
                    flash("成绩已保存", "success")
            params = {}
            if subject_filter:
                params["subject"] = subject_filter
            if exam_filter:
                params["exam"] = exam_filter
            if page > 1:
                params["page"] = page
            return redirect(url_for("grades_edit", **params))

        subject_filter, exam_filter = normalize_filters(
            request.args.get("subject"), request.args.get("exam")
        )
        page = paging.parse_page(request.args.get("page", 1))
        students, meta = students_service.list_active_students_paged(conn, page, 20)
        pager = build_pager(meta)
        exam_options = [
            exam for exam in exams
            if not subject_filter
            or _exam_subject_label(exam["subject"]) == subject_filter
        ]
        displayed_exams = [
            exam for exam in exam_options
            if not exam_filter or str(exam["id"]) == exam_filter
        ]
        scores_map = {}
        if students and displayed_exams:
            student_ids = [item["id"] for item in students]
            exam_ids = [exam["id"] for exam in displayed_exams]
            placeholders_s = ",".join("?" for _ in student_ids)
            placeholders_e = ",".join("?" for _ in exam_ids)
            rows = conn.execute(
                "SELECT exam_id, student_id, score FROM scores "
                "WHERE student_id IN (" + placeholders_s + ") "
                "AND exam_id IN (" + placeholders_e + ")",
                student_ids + exam_ids,
            ).fetchall()
            for row in rows:
                if row["score"] is not None:
                    scores_map[(row["exam_id"], row["student_id"])] = row["score"]
        rows_out = []
        for student in students:
            values = {}
            for exam in displayed_exams:
                value = scores_map.get((exam["id"], student["id"]))
                values[exam["id"]] = "" if value is None else ("%g" % value)
            rows_out.append(
                {
                    "id": student["id"],
                    "student_no": student["student_no"],
                    "name": student["name"],
                    "scores": values,
                }
            )
        return render_template(
            "grades_edit.html",
            exams=exams,
            exam_options=exam_options,
            displayed_exams=displayed_exams,
            exam_filter=exam_filter,
            subject_filter=subject_filter,
            subject_counts=subject_counts,
            rows=rows_out,
            meta=meta,
            pager=pager,
        )

    @app.route("/grades/exams", methods=["GET", "POST"])
    @require_perm("grades.exam.create")
    def grades_exams():
        conn = db.get_db()
        own_subject = (g.account["subject"] or "").strip()
        subject_editable = can("grades.subject.other")
        subject_blocked = not subject_editable and not own_subject
        form = {"name": "", "weight": "", "subject": own_subject}
        if request.method == "POST":
            posted_subject = (request.form.get("subject") or "").strip()
            form = {
                "name": (request.form.get("name") or "").strip(),
                "weight": (request.form.get("weight") or "").strip(),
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
                ok, message = stats_service.create_exam(
                    conn, form["name"], form["weight"], subject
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
        return render_template(
            "grades_exams.html",
            exams=exams,
            subject_weights=subject_weights,
            weight_warnings=weight_warnings,
            form=form,
            own_subject=own_subject,
            subject_editable=subject_editable,
            subject_blocked=subject_blocked,
        )

    # ---------- 管理中心 ----------

    @app.route("/manage")
    def manage_index():
        for perm_key, endpoint in (
            ("class.view", "manage_class"),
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
    @require_perm("class.view")
    def manage_class():
        conn = db.get_db()
        class_info = settings_service.get_all_settings(conn)

        s_group = (request.args.get("s_group") or "").strip()
        s_status = request.args.get("s_status", "1")
        if s_status not in ("1", "0", ""):
            s_status = "1"
        s_page = paging.parse_page(request.args.get("s_page", 1))
        students, s_meta = students_service.list_students_for_manage(
            conn, s_page, 10, s_group, s_status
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
            filtered_teachers, t_page, 10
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
            request.form.get("display_name", ""),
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
                form["display_name"],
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
        filter_key = request.args.get("filter", "all")
        if filter_key not in ("all", "system", "custom"):
            filter_key = "all"
        page = paging.parse_page(request.args.get("page", 1))
        roles = roles_service.list_visible_roles(conn, g.actor, filter_key)
        counts = roles_service.role_filter_counts(conn, g.actor)
        paged, meta = accounts_service.paginate_items(roles, page, 10)
        pager = build_pager(meta)
        return render_manage(
            "manage/roles.html",
            "manage/_roles_content.html",
            "roles",
            roles=paged,
            meta=meta,
            filter_key=filter_key,
            counts=counts,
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
                        "requires": " ".join(permissions.IMPLICATIONS.get(item["key"], ())),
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
        values = settings_service.get_all_settings(conn)
        system_info = {
            "database": os.path.basename(app.config.get("DATABASE", db.DATABASE_PATH)),
            "accounts": accounts_service.count_accounts(conn),
            "version": APP_VERSION,
        }
        return render_manage(
            "manage/settings.html",
            "manage/_settings_content.html",
            "settings",
            values=values,
            system_info=system_info,
        )

    @app.route("/manage/settings", methods=["POST"])
    @require_perm("settings.edit")
    def manage_settings_save():
        ok, message = settings_service.update_system_settings(
            db.get_db(), request.form
        )
        flash(message, "success" if ok else "error")
        return redirect(url_for("manage_settings"))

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
