from flask import abort, flash, g, redirect, render_template, request, url_for

import db
from services import csv_io, paging, permissions
from services import gradebook as stats_service
from services.common import url_with_params
from services.permissions import has_perm as can
from services.permissions import require_perm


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


def _subject_write_allowed(own_subject, allow_other, target_subject):
    if allow_other:
        return True
    own_subject = (own_subject or "").strip()
    if not own_subject:
        return False
    return (target_subject or "").strip() == own_subject


def _active_students_brief(conn):
    rows = conn.execute(
        "SELECT id, student_no, name, group_name FROM students WHERE active = 1 "
        "ORDER BY student_no ASC, id ASC"
    ).fetchall()
    return [dict(row) for row in rows]


def _resolve_subject_context(conn, raw_subject, use_own=True):
    subjects = stats_service.list_subjects(conn)
    own_subject = (g.account["subject"] or "").strip()
    current = None
    if raw_subject:
        try:
            current = stats_service.get_subject(conn, int(raw_subject))
        except (TypeError, ValueError):
            current = stats_service.get_subject_by_name(conn, raw_subject)
    if current is None and use_own and own_subject:
        current = stats_service.get_subject_by_name(conn, own_subject)
    if current is None and subjects:
        current = subjects[0]
    return current


def _subject_id_from_form(form):
    raw = (form.get("subject_id") or form.get("scope_subject_id") or "").strip()
    if not raw:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _resolve_selected_ids(conn, raw, all_ids):
    parsed = _parse_csv_ids(raw)
    if parsed is None:
        return list(all_ids)
    allowed = set(all_ids)
    return [item for item in parsed if item in allowed]


def _parse_big_exam_specs(form, subjects):
    specs = []
    for subject in subjects:
        sid = subject["id"]
        checked = (form.get("subject_%d" % sid) or "").strip().lower()
        if checked not in ("1", "on", "true"):
            continue
        specs.append(
            {
                "subject_id": sid,
                "weight": form.get("weight_%d" % sid),
                "min_score": form.get("min_score_%d" % sid),
                "max_score": form.get("max_score_%d" % sid),
                "bonus_max": form.get("bonus_max_%d" % sid),
            }
        )
    return specs


def _format_value(value):
    if value is None:
        return ""
    return "%g" % float(value)


def register_grade_routes(app, build_pager):
    # ---------- 成绩统计 ----------

    def _visible_exams(conn):
        own_subject = (g.account["subject"] or "").strip()
        allow_other = can("grades.subject.other")
        exam_manager = can("grades.exam.manage")
        all_exams = stats_service.list_big_exams(conn)
        visible_exams = []
        for exam in all_exams:
            if not allow_other and not exam_manager:
                if exam["status"] == "draft":
                    continue
                if own_subject and own_subject not in exam["subject_names"]:
                    continue
            visible_exams.append(exam)
        return visible_exams

    def _grade_export_params(
        view,
        include_bonus,
        selected_student_ids,
        subject_id=None,
        task_ids=None,
        exam_ids=None,
    ):
        params = {
            "view": view,
            "students": ",".join(str(item) for item in selected_student_ids),
            "bonus": "1" if include_bonus else "0",
        }
        if view == "subject":
            if subject_id is not None:
                params["subject"] = subject_id
            params["tasks"] = ",".join(str(item) for item in (task_ids or []))
        elif view == "exam":
            params["exams"] = ",".join(str(item) for item in (exam_ids or []))
        return params

    def _grade_no_export_redirect():
        params = {}
        for key in ("view", "subject", "tasks", "exams", "students", "bonus"):
            if key in request.args:
                params[key] = request.args.get(key, "")
        return redirect(url_with_params("grades_list", params))

    @app.route("/grades")
    @require_perm("grades.view")
    def grades_list():
        conn = db.get_db()
        subjects = stats_service.list_subjects(conn)
        view = (request.args.get("view") or "subject").strip()
        if view not in ("subject", "exam", "all"):
            view = "subject"
        grade_settings = stats_service.get_grade_settings(conn)
        raw_bonus = request.args.get("bonus")
        if raw_bonus in ("0", "1"):
            include_bonus = raw_bonus == "1"
        else:
            include_bonus = grade_settings["include_bonus"]
        active_students = _active_students_brief(conn)
        all_student_ids = [student["id"] for student in active_students]
        selected_student_ids = _resolve_selected_ids(
            conn, request.args.get("students"), all_student_ids
        )
        page, page_size = paging.parse_page_args(request.args)
        filter_data = {
            "students": active_students,
            "selected_student_ids": selected_student_ids,
        }
        context = {
            "view": view,
            "subjects": subjects,
            "include_bonus": include_bonus,
            "grade_settings": grade_settings,
            "filter_data": filter_data,
            "selected_student_ids": selected_student_ids,
            "active_students": active_students,
        }
        if view == "subject":
            current_subject = _resolve_subject_context(conn, request.args.get("subject"))
            context["current_subject"] = current_subject
            if current_subject is None:
                context.update(
                    {
                        "subject_view": None,
                        "records": [],
                        "meta": paging.page_meta(0, 1, page_size),
                        "pager": build_pager(paging.page_meta(0, 1, page_size)),
                        "selected_task_ids": [],
                        "export_url": "",
                    }
                )
                return render_template("grades.html", **context)
            all_tasks = [
                task
                for task in stats_service.list_grade_items(
                    conn, subject_id=current_subject["id"]
                )
                if task["exam_id"] is None
                or task["exam_status"] in ("published", "locked")
            ]
            all_task_ids = [task["id"] for task in all_tasks]
            selected_task_ids = _resolve_selected_ids(
                conn, request.args.get("tasks"), all_task_ids
            )
            subject_view = stats_service.compute_subject_grades(
                conn,
                current_subject["id"],
                task_ids=selected_task_ids,
                student_ids=selected_student_ids,
                include_bonus=include_bonus,
            )
            records = subject_view["records"]
            meta = paging.page_meta(len(records), page, page_size)
            paged_records = records[meta["offset"]:meta["offset"] + page_size]
            filter_data["tasks"] = [
                {
                    "id": task["id"],
                    "label": task["name"],
                    "sub": "%s%s" % (
                        (task["exam_name"] + " · ") if task["exam_name"] else "",
                        "%g%%" % (float(task["weight"]) * 100),
                    ),
                    "tabKey": task["subject_name"],
                    "tabLabel": task["subject_name"],
                }
                for task in all_tasks
            ]
            filter_data["selected_task_ids"] = selected_task_ids
            export_url = ""
            if subject_view["tasks"] and records:
                export_url = url_with_params(
                    "grades_export",
                    _grade_export_params(
                        "subject",
                        include_bonus,
                        selected_student_ids,
                        subject_id=current_subject["id"],
                        task_ids=selected_task_ids,
                    ),
                )
            context.update(
                {
                    "subject_view": subject_view,
                    "records": paged_records,
                    "meta": meta,
                    "pager": build_pager(meta),
                    "selected_task_ids": selected_task_ids,
                    "export_url": export_url,
                }
            )
            return render_template("grades.html", **context)

        if view == "exam":
            visible_exams = _visible_exams(conn)
            visible_ids = [exam["id"] for exam in visible_exams]
            selected_exam_ids = _resolve_selected_ids(
                conn, request.args.get("exams"), visible_ids
            )
            exam_map = {exam["id"]: exam for exam in visible_exams}
            exam_views = []
            for exam_id in selected_exam_ids:
                if exam_id not in exam_map:
                    continue
                exam_view = stats_service.compute_exam_grades(
                    conn,
                    exam_id,
                    student_ids=selected_student_ids,
                    include_bonus=include_bonus,
                )
                if exam_view is not None:
                    exam_views.append(exam_view)
            total_students = len(selected_student_ids)
            meta = paging.page_meta(total_students, page, page_size)
            for exam_view in exam_views:
                exam_view["page_records"] = exam_view["records"][
                    meta["offset"]:meta["offset"] + page_size
                ]
            filter_data["exams"] = [
                {
                    "id": exam["id"],
                    "label": exam["name"],
                    "sub": "%s · %s" % (
                        {"draft": "草稿", "published": "已发布", "locked": "已锁定"}.get(
                            exam["status"], exam["status"]
                        ),
                        "、".join(exam["subject_names"]) or "未设置科目",
                    ),
                    "tabs": [
                        {"key": name, "label": name} for name in exam["subject_names"]
                    ]
                    or [{"key": "未分科", "label": "未分科"}],
                }
                for exam in visible_exams
            ]
            filter_data["selected_exam_ids"] = selected_exam_ids
            export_url = ""
            if any(exam_view["records"] for exam_view in exam_views):
                export_url = url_with_params(
                    "grades_export",
                    _grade_export_params(
                        "exam",
                        include_bonus,
                        selected_student_ids,
                        exam_ids=selected_exam_ids,
                    ),
                )
            context.update(
                {
                    "exam_views": exam_views,
                    "meta": meta,
                    "pager": build_pager(meta),
                    "selected_exam_ids": selected_exam_ids,
                    "export_url": export_url,
                }
            )
            return render_template("grades.html", **context)

        all_view = stats_service.compute_all_subject_summary(
            conn,
            student_ids=selected_student_ids,
            include_bonus=include_bonus,
        )
        records = all_view["records"]
        meta = paging.page_meta(len(records), page, page_size)
        export_url = ""
        if all_view["subjects"] and records:
            export_url = url_with_params(
                "grades_export",
                _grade_export_params(
                    "all", include_bonus, selected_student_ids
                ),
            )
        context.update(
            {
                "all_view": all_view,
                "records": records[meta["offset"]:meta["offset"] + page_size],
                "meta": meta,
                "pager": build_pager(meta),
                "export_url": export_url,
            }
        )
        return render_template("grades.html", **context)

    @app.route("/grades/export.csv")
    @require_perm("grades.view")
    def grades_export():
        conn = db.get_db()
        view = (request.args.get("view") or "subject").strip()
        if view not in ("subject", "exam", "all"):
            view = "subject"
        grade_settings = stats_service.get_grade_settings(conn)
        raw_bonus = request.args.get("bonus")
        if raw_bonus in ("0", "1"):
            include_bonus = raw_bonus == "1"
        else:
            include_bonus = grade_settings["include_bonus"]
        active_students = _active_students_brief(conn)
        all_student_ids = [student["id"] for student in active_students]
        selected_student_ids = _resolve_selected_ids(
            conn, request.args.get("students"), all_student_ids
        )
        if not selected_student_ids:
            flash("当前筛选下没有可导出的成绩数据", "error")
            return _grade_no_export_redirect()

        if view == "subject":
            current_subject = _resolve_subject_context(
                conn, request.args.get("subject")
            )
            if current_subject is None:
                flash("当前筛选下没有可导出的成绩数据", "error")
                return _grade_no_export_redirect()
            all_tasks = [
                task
                for task in stats_service.list_grade_items(
                    conn, subject_id=current_subject["id"]
                )
                if task["exam_id"] is None
                or task["exam_status"] in ("published", "locked")
            ]
            all_task_ids = [task["id"] for task in all_tasks]
            selected_task_ids = _resolve_selected_ids(
                conn, request.args.get("tasks"), all_task_ids
            )
            if not selected_task_ids:
                flash("当前筛选下没有可导出的成绩数据", "error")
                return _grade_no_export_redirect()
            subject_view = stats_service.compute_subject_grades(
                conn,
                current_subject["id"],
                task_ids=selected_task_ids,
                student_ids=selected_student_ids,
                include_bonus=include_bonus,
            )
            records = subject_view["records"]
            if not records or not subject_view["tasks"]:
                flash("当前筛选下没有可导出的成绩数据", "error")
                return _grade_no_export_redirect()
            headers = ["排名", "学号", "姓名", "分组"]
            for task in subject_view["tasks"]:
                headers.append(
                    "%s（%g%%）" % (task["name"], float(task["weight"]) * 100)
                )
            headers.extend(["总评", "等级"])
            rows = []
            for record in records:
                row = [
                    record["rank"] if record["rank"] is not None else "—",
                    record["student_no"],
                    record["name"],
                    record["group_name"],
                ]
                for item in record["items"]:
                    if item["status"] == "normal":
                        value = item["score_text"]
                        if include_bonus and item["bonus_text"] != "—":
                            value += "+" + item["bonus_text"]
                    elif item["status"] == "absent":
                        value = "缺考"
                    elif item["status"] == "not_applicable":
                        value = "不适用"
                    else:
                        value = "未录入"
                    row.append(value)
                row.extend([record["total_text"], record["level"]])
                rows.append(row)
            filename = "%s-成绩统计.csv" % current_subject["name"]
            return csv_io.csv_response(headers, rows, filename, "grades.csv")

        if view == "exam":
            visible_exams = _visible_exams(conn)
            visible_ids = [exam["id"] for exam in visible_exams]
            selected_exam_ids = _resolve_selected_ids(
                conn, request.args.get("exams"), visible_ids
            )
            if not selected_exam_ids:
                flash("当前筛选下没有可导出的成绩数据", "error")
                return _grade_no_export_redirect()
            headers = [
                "大考",
                "考试状态",
                "排名",
                "学号",
                "姓名",
                "科目",
                "状态",
                "得分",
                "附加分",
                "折算分",
                "考试总分",
                "等级",
            ]
            rows = []
            for exam_id in selected_exam_ids:
                exam_view = stats_service.compute_exam_grades(
                    conn,
                    exam_id,
                    student_ids=selected_student_ids,
                    include_bonus=include_bonus,
                )
                if exam_view is None:
                    continue
                exam = exam_view["exam"]
                exam_status_label = {
                    "draft": "草稿",
                    "published": "已发布",
                    "locked": "已锁定",
                }.get(exam["status"], exam["status"])
                for record in exam_view["records"]:
                    for cell in record["items"]:
                        is_normal = cell["status"] == "normal"
                        rows.append(
                            [
                                exam["name"],
                                exam_status_label,
                                record["rank"] if record["rank"] is not None else "—",
                                record["student_no"],
                                record["name"],
                                cell["subject_name"],
                                cell["status_label"],
                                cell["score_text"] if is_normal else "",
                                cell["bonus_text"]
                                if is_normal and cell["bonus_text"] != "—"
                                else "",
                                cell["normalized_text"],
                                record["total_text"],
                                record["level"],
                            ]
                        )
            if not rows:
                flash("当前筛选下没有可导出的成绩数据", "error")
                return _grade_no_export_redirect()
            return csv_io.csv_response(
                headers, rows, "成绩统计-按考试.csv", "grades-exams.csv"
            )

        all_view = stats_service.compute_all_subject_summary(
            conn,
            student_ids=selected_student_ids,
            include_bonus=include_bonus,
        )
        records = all_view["records"]
        if not all_view["subjects"] or not records:
            flash("当前筛选下没有可导出的成绩数据", "error")
            return _grade_no_export_redirect()
        headers = ["排名", "学号", "姓名", "分组"]
        headers.extend(subject["subject_name"] for subject in all_view["subjects"])
        headers.extend(["全科总评", "缺科数", "等级"])
        rows = []
        for record in records:
            row = [
                record["rank"] if record["rank"] is not None else "—",
                record["student_no"],
                record["name"],
                record["group_name"],
            ]
            for item in record["items"]:
                text = item["total_text"]
                if item["level"] and item["level"] != "—":
                    text = "%s（%s）" % (text, item["level"])
                row.append(text)
            row.extend([record["total_text"], record["missing_count"], record["level"]])
            rows.append(row)
        return csv_io.csv_response(
            headers, rows, "成绩统计-全科汇总.csv", "grades-all.csv"
        )

    def _task_import_context(conn, task_id):
        task = stats_service.get_grade_item(conn, task_id)
        if task is None or task["parent_id"] is not None:
            abort(404)
        own_subject = (g.account["subject"] or "").strip()
        if not _subject_write_allowed(
            own_subject, can("grades.subject.other"), task["subject_name"]
        ):
            return task, permissions.forbidden_response("grades.subject.other")
        if task["exam_id"] is not None and task["exam_status"] not in (
            "published",
            "locked",
        ):
            flash("该大考尚未发布或已不可用", "error")
            return task, redirect(
                url_for("grades_edit", subject=task["subject_id"])
            )
        if task["exam_id"] is not None and task["exam_status"] == "locked":
            flash("该大考已锁定，成绩只读", "error")
            return task, redirect(url_for("grades_task_edit", task_id=task_id))
        return task, None

    @app.route("/grades/edit/<int:task_id>/export.csv")
    @require_perm("grades.view")
    def grades_task_export(task_id):
        conn = db.get_db()
        task = stats_service.get_grade_item(conn, task_id)
        if task is None or task["parent_id"] is not None:
            abort(404)
        if task["exam_id"] is not None and task["exam_status"] not in (
            "published",
            "locked",
        ):
            abort(404)
        active_students = _active_students_brief(conn)
        selected_ids = _resolve_selected_ids(
            conn,
            request.args.get("students"),
            [student["id"] for student in active_students],
        )
        filter_params = {"students": request.args.get("students", "")} if "students" in request.args else {}
        redirect_params = {"task_id": task_id, **filter_params}
        if not selected_ids:
            flash("当前筛选下没有可导出的成绩数据", "error")
            own_subject = (g.account["subject"] or "").strip()
            if can("grades.record") and _subject_write_allowed(
                own_subject, can("grades.subject.other"), task["subject_name"]
            ):
                return redirect(
                    url_with_params("grades_task_edit", redirect_params)
                )
            return redirect(
                url_with_params(
                    "grades_list",
                    {"view": "subject", "subject": task["subject_id"]},
                )
            )
        data = stats_service.get_task_export_data(conn, task_id, selected_ids)
        if data is None or not data["rows"]:
            flash("当前筛选下没有可导出的成绩数据", "error")
            return redirect(url_with_params("grades_task_edit", redirect_params))
        filename = "%s-成绩表.csv" % task["name"]
        return csv_io.csv_response(
            data["headers"], data["rows"], filename, "grades-task.csv"
        )

    @app.route("/grades/edit/<int:task_id>/import")
    @require_perm("grades.record")
    def grades_task_import(task_id):
        conn = db.get_db()
        task, forbidden = _task_import_context(conn, task_id)
        if forbidden is not None:
            return forbidden
        filter_params = (
            {"students": request.args.get("students", "")}
            if "students" in request.args
            else {}
        )
        redirect_params = {"task_id": task_id, **filter_params}
        return render_template(
            "grades_import.html",
            task=task,
            preview=None,
            csv_text="",
            filename="",
            filter_params=filter_params,
            back_url=url_with_params("grades_task_edit", redirect_params),
            template_url=url_with_params(
                "grades_task_export", redirect_params
            ),
            reimport_url=url_with_params(
                "grades_task_import", redirect_params
            ),
        )

    @app.route(
        "/grades/edit/<int:task_id>/import/preview", methods=["POST"]
    )
    @require_perm("grades.record")
    def grades_task_import_preview(task_id):
        conn = db.get_db()
        task, forbidden = _task_import_context(conn, task_id)
        if forbidden is not None:
            return forbidden
        filter_params = (
            {"students": request.form.get("students", "")}
            if "students" in request.form
            else {}
        )
        redirect_params = {"task_id": task_id, **filter_params}
        text, filename, error = csv_io.read_csv_upload(
            request.files.get("csv_file")
        )
        if error:
            flash(error, "error")
            return redirect(
                url_with_params("grades_task_import", redirect_params)
            )
        preview, error = stats_service.prepare_grade_import(
            conn, task_id, text
        )
        if error:
            flash(error, "error")
            return redirect(
                url_with_params("grades_task_import", redirect_params)
            )
        return render_template(
            "grades_import.html",
            task=task,
            preview=preview,
            csv_text=text,
            filename=filename,
            filter_params=filter_params,
            back_url=url_with_params(
                "grades_task_edit", redirect_params
            ),
            template_url=url_with_params(
                "grades_task_export", redirect_params
            ),
            reimport_url=url_with_params(
                "grades_task_import", redirect_params
            ),
        )

    @app.route(
        "/grades/edit/<int:task_id>/import/confirm", methods=["POST"]
    )
    @require_perm("grades.record")
    def grades_task_import_confirm(task_id):
        conn = db.get_db()
        _task, forbidden = _task_import_context(conn, task_id)
        if forbidden is not None:
            return forbidden
        filter_params = (
            {"students": request.form.get("students", "")}
            if "students" in request.form
            else {}
        )
        redirect_params = {"task_id": task_id, **filter_params}
        csv_text = request.form.get("csv_text") or ""
        if not csv_text.strip():
            flash("导入内容已失效，请重新上传 CSV 文件", "error")
            return redirect(
                url_with_params("grades_task_import", redirect_params)
            )
        preview, error = stats_service.prepare_grade_import(
            conn, task_id, csv_text
        )
        if error:
            flash(error, "error")
            return redirect(
                url_with_params("grades_task_import", redirect_params)
            )
        existing_action = (request.form.get("existing_action") or "overwrite").strip()
        error_action = (request.form.get("error_action") or "skip").strip()
        ok, message = stats_service.import_grade_entries(
            conn,
            task_id,
            preview["entries"],
            existing_action=existing_action,
            error_action=error_action,
        )
        flash(message, "success" if ok else "error")
        if ok:
            return redirect(
                url_with_params("grades_task_edit", redirect_params)
            )
        return redirect(
            url_with_params("grades_task_import", redirect_params)
        )

    # ---------- 成绩录入 ----------

    @app.route("/grades/edit")
    @require_perm("grades.record")
    def grades_edit():
        conn = db.get_db()
        subjects = stats_service.list_subjects(conn)
        own_subject = (g.account["subject"] or "").strip()
        allow_other = can("grades.subject.other")
        subject_blocked = not allow_other and not own_subject
        current_subject = _resolve_subject_context(conn, request.args.get("subject"))
        groups = []
        allowed = False
        if current_subject is not None:
            allowed = _subject_write_allowed(
                own_subject, allow_other, current_subject["name"]
            )
        if current_subject is not None and allowed:
            all_tasks = stats_service.list_grade_items(
                conn, subject_id=current_subject["id"]
            )
            active_total = conn.execute(
                "SELECT COUNT(*) AS cnt FROM students WHERE active = 1"
            ).fetchone()["cnt"]
            exam_groups = {}
            tag_groups = {}
            for task in all_tasks:
                progress = stats_service.task_progress(conn, task["id"], active_total)
                if task["exam_id"] is not None:
                    if task["exam_status"] not in ("published", "locked"):
                        continue
                    key = "exam_%d" % task["exam_id"]
                    if key not in exam_groups:
                        exam_groups[key] = {
                            "key": key,
                            "kind": "exam",
                            "title": task["exam_name"],
                            "subtitle": {
                                "published": "已发布，可录入",
                                "locked": "已锁定，只读",
                            }.get(task["exam_status"], ""),
                            "status": task["exam_status"],
                            "tasks": [],
                        }
                    item = dict(task)
                    item["progress"] = progress
                    item["locked"] = task["exam_status"] == "locked"
                    exam_groups[key]["tasks"].append(item)
                else:
                    tag = (task["tag"] or "").strip()
                    key = "tag_%s" % (tag or "__none__")
                    if key not in tag_groups:
                        tag_groups[key] = {
                            "key": key,
                            "kind": "tag",
                            "title": tag or "未分类",
                            "subtitle": "按自定义分类",
                            "status": "",
                            "tasks": [],
                        }
                    item = dict(task)
                    item["progress"] = progress
                    item["locked"] = False
                    tag_groups[key]["tasks"].append(item)
            groups = list(exam_groups.values()) + list(tag_groups.values())
        return render_template(
            "grades_edit.html",
            subjects=subjects,
            current_subject=current_subject,
            own_subject=own_subject,
            allow_other=allow_other,
            subject_blocked=subject_blocked,
            subject_allowed=allowed,
            groups=groups,
        )

    @app.route("/grades/edit/<int:task_id>", methods=["GET", "POST"])
    @require_perm("grades.record")
    def grades_task_edit(task_id):
        conn = db.get_db()
        task = stats_service.get_grade_item(conn, task_id)
        if task is None or task["parent_id"] is not None:
            abort(404)
        own_subject = (g.account["subject"] or "").strip()
        if not _subject_write_allowed(
            own_subject, can("grades.subject.other"), task["subject_name"]
        ):
            return permissions.forbidden_response("grades.subject.other")
        if task["exam_id"] is not None and task["exam_status"] not in ("published", "locked"):
            flash("该大考尚未发布或已不可用", "error")
            return redirect(url_for("grades_edit", subject=task["subject_id"]))
        locked = task["exam_id"] is not None and task["exam_status"] == "locked"
        active_students = _active_students_brief(conn)
        active_ids = {student["id"] for student in active_students}

        if request.method == "POST":
            if locked:
                flash("该大考已锁定，成绩只读", "error")
                return redirect(url_for("grades_task_edit", task_id=task_id))
            student_ids = []
            for key in request.form.keys():
                if key.startswith("status_"):
                    try:
                        value = int(key[len("status_"):])
                    except ValueError:
                        continue
                    if value in active_ids and value not in student_ids:
                        student_ids.append(value)
            ok, message = stats_service.save_task_entries(
                conn, task_id, request.form, student_ids
            )
            flash(message, "success" if ok else "error")
            params = {}
            if "students" in request.form:
                params["students"] = request.form.get("students", "")
            page = paging.parse_page(request.form.get("page", 1))
            if page > 1:
                params["page"] = page
            return redirect(url_for("grades_task_edit", task_id=task_id, **params))

        selected_student_ids = _resolve_selected_ids(
            conn,
            request.args.get("students"),
            [student["id"] for student in active_students],
        )
        selected_set = set(selected_student_ids)
        ordered_students = [
            student for student in active_students if student["id"] in selected_set
        ]
        page, page_size = paging.parse_page_args(request.args)
        meta = paging.page_meta(len(ordered_students), page, page_size)
        page_students = ordered_students[meta["offset"]:meta["offset"] + page_size]
        page_ids = [student["id"] for student in page_students]
        entries = stats_service.get_task_entries(conn, task_id, page_ids)
        rows = []
        for student in page_students:
            entry = entries.get(student["id"])
            status = entry["status"] if entry is not None else "unset"
            rows.append(
                {
                    "id": student["id"],
                    "student_no": student["student_no"],
                    "name": student["name"],
                    "status": status,
                    "score": _format_value(entry["score"]) if entry is not None else "",
                    "bonus": (
                        _format_value(entry["bonus"])
                        if entry is not None and float(entry["bonus"] or 0) > 0
                        else ""
                    ),
                    "sub_scores": {
                        sub["id"]: _format_value(
                            (entry["sub_scores"] or {}).get(sub["id"])
                        )
                        if entry is not None
                        else ""
                        for sub in task["subitems"]
                    },
                }
            )
        filter_data = {
            "students": active_students,
            "selected_student_ids": selected_student_ids,
        }
        filter_params = (
            {"students": request.args.get("students", "")}
            if "students" in request.args
            else {}
        )
        link_params = {"task_id": task_id, **filter_params}
        can_edit = can("grades.record") and not locked
        export_url = (
            url_with_params("grades_task_export", link_params)
            if meta["total"] > 0
            else ""
        )
        import_url = (
            url_with_params("grades_task_import", link_params)
            if can_edit and meta["total"] > 0
            else ""
        )
        return render_template(
            "grades_task_edit.html",
            task=task,
            rows=rows,
            subitems=task["subitems"],
            meta=meta,
            pager=build_pager(meta),
            filter_data=filter_data,
            selected_student_ids=selected_student_ids,
            locked=locked,
            can_edit=can_edit,
            export_url=export_url,
            import_url=import_url,
        )

    # ---------- 大考管理 ----------

    def _decorate_big_exams(conn, exams):
        active_total = conn.execute(
            "SELECT COUNT(*) AS cnt FROM students WHERE active = 1"
        ).fetchone()["cnt"]
        result = []
        for exam in exams:
            item = dict(exam)
            subjects = []
            for subj in exam["subjects"]:
                subj_item = dict(subj)
                subj_item["progress"] = (
                    stats_service.task_progress(conn, subj["item_id"], active_total)
                    if subj["item_id"]
                    else {
                        "active_total": int(active_total),
                        "filled": 0,
                        "pending": int(active_total),
                        "complete": False,
                    }
                )
                subjects.append(subj_item)
            item["subjects"] = subjects
            item["teacher_warnings"] = stats_service.big_exam_teacher_warnings(conn, item)
            result.append(item)
        return result

    @app.route("/grades/big-exams")
    @require_perm("grades.exam.manage")
    def grades_big_exams():
        conn = db.get_db()
        exams = _decorate_big_exams(conn, stats_service.list_big_exams(conn))
        subjects = stats_service.list_subjects(conn)
        return render_template(
            "grades_big_exams.html",
            exams=exams,
            subjects=subjects,
        )

    @app.route("/grades/big-exams/add", methods=["POST"])
    @require_perm("grades.exam.manage")
    def grades_big_exam_add():
        conn = db.get_db()
        subjects = stats_service.list_subjects(conn)
        specs = _parse_big_exam_specs(request.form, subjects)
        ok, message = stats_service.create_big_exam(
            conn,
            request.form.get("name", ""),
            request.form.get("exam_date", ""),
            request.form.get("description", ""),
            specs,
            created_by=g.account["id"],
        )
        flash(message, "success" if ok else "error")
        if ok:
            row = conn.execute("SELECT MAX(id) AS id FROM exams").fetchone()
            exam = stats_service.get_big_exam(conn, row["id"]) if row else None
            if exam is not None:
                warnings = stats_service.big_exam_teacher_warnings(conn, exam)
                if warnings:
                    flash(
                        "以下科目暂无任课教师，发布后可能无人录入：%s"
                        % "、".join(warnings),
                        "warning",
                    )
        return redirect(url_for("grades_big_exams"))

    @app.route("/grades/big-exams/<int:exam_id>/edit", methods=["POST"])
    @require_perm("grades.exam.manage")
    def grades_big_exam_edit(exam_id):
        conn = db.get_db()
        subjects = stats_service.list_subjects(conn)
        specs = _parse_big_exam_specs(request.form, subjects)
        ok, message = stats_service.update_big_exam(
            conn,
            exam_id,
            request.form.get("name", ""),
            request.form.get("exam_date", ""),
            request.form.get("description", ""),
            specs,
        )
        flash(message, "success" if ok else "error")
        return redirect(url_for("grades_big_exams"))

    @app.route("/grades/big-exams/<int:exam_id>/publish", methods=["POST"])
    @require_perm("grades.exam.manage")
    def grades_big_exam_publish(exam_id):
        conn = db.get_db()
        ok, message = stats_service.publish_big_exam(conn, exam_id)
        flash(message, "success" if ok else "error")
        if ok:
            exam = stats_service.get_big_exam(conn, exam_id)
            warnings = stats_service.big_exam_teacher_warnings(conn, exam or {})
            if warnings:
                flash(
                    "以下科目暂无任课教师，发布后可能无人录入：%s"
                    % "、".join(warnings),
                    "warning",
                )
        return redirect(url_for("grades_big_exams"))

    @app.route("/grades/big-exams/<int:exam_id>/lock", methods=["POST"])
    @require_perm("grades.exam.manage")
    def grades_big_exam_lock(exam_id):
        ok, message = stats_service.lock_big_exam(db.get_db(), exam_id)
        flash(message, "success" if ok else "error")
        return redirect(url_for("grades_big_exams"))

    @app.route("/grades/big-exams/<int:exam_id>/reopen", methods=["POST"])
    @require_perm("grades.exam.manage")
    def grades_big_exam_reopen(exam_id):
        ok, message = stats_service.reopen_big_exam(db.get_db(), exam_id)
        flash(message, "success" if ok else "error")
        return redirect(url_for("grades_big_exams"))

    @app.route("/grades/big-exams/<int:exam_id>/delete", methods=["POST"])
    @require_perm("grades.exam.manage")
    def grades_big_exam_delete(exam_id):
        ok, message = stats_service.delete_big_exam(db.get_db(), exam_id)
        flash(message, "success" if ok else "error")
        return redirect(url_for("grades_big_exams"))

    # ---------- 成绩项与科目设置 ----------

    @app.route("/grades/exams", methods=["GET", "POST"])
    @require_perm("grades.manage")
    def grades_exams():
        conn = db.get_db()
        subjects = stats_service.list_subjects(conn)
        own_subject = (g.account["subject"] or "").strip()
        allow_other = can("grades.subject.other")
        subject_blocked = not allow_other and not own_subject
        raw_subject = request.args.get("subject") or request.form.get("subject")
        current_subject = _resolve_subject_context(conn, raw_subject)
        if request.method == "POST":
            if current_subject is None or not _subject_write_allowed(
                own_subject, allow_other, current_subject["name"]
            ):
                return permissions.forbidden_response("grades.subject.other")
            ok, message = stats_service.create_grade_item(
                conn,
                request.form.get("name", ""),
                request.form.get("weight", ""),
                current_subject["id"],
                request.form.get("min_score", "0"),
                request.form.get("max_score", "100"),
                request.form.get("bonus_max", "0"),
                tag=request.form.get("tag", ""),
            )
            flash(message, "success" if ok else "error")
            return redirect(
                url_for("grades_exams", subject=current_subject["id"])
            )
        tasks = (
            stats_service.list_grade_items(conn, subject_id=current_subject["id"])
            if current_subject is not None
            else []
        )
        weight_total = sum(
            float(task["weight"])
            for task in tasks
            if task["exam_id"] is None and int(task["include_in_total"] or 0) == 1
        )
        weight_total += sum(
            float(task["weight"])
            for task in tasks
            if task["exam_id"] is not None
            and task["exam_status"] in ("published", "locked")
            and int(task["include_in_total"] or 0) == 1
        )
        official_ready = bool(tasks) and abs(weight_total - 1.0) <= 1e-6
        levels_global = stats_service.list_grade_levels(conn, None)
        levels_subject = (
            stats_service.list_grade_levels(conn, current_subject["id"])
            if current_subject is not None
            else []
        )
        grade_settings = stats_service.get_grade_settings(conn)
        return render_template(
            "grades_exams.html",
            subjects=subjects,
            current_subject=current_subject,
            own_subject=own_subject,
            allow_other=allow_other,
            subject_blocked=subject_blocked,
            tasks=tasks,
            weight_total=weight_total,
            official_ready=official_ready,
            levels_global=levels_global,
            levels_subject=levels_subject,
            grade_settings=grade_settings,
        )

    @app.route("/grades/subjects/add", methods=["POST"])
    @require_perm("grades.manage")
    def grades_subject_add():
        if not can("grades.subject.other") and not can("grades.exam.manage"):
            return permissions.forbidden_response("grades.subject.other")
        conn = db.get_db()
        ok, message = stats_service.create_subject(conn, request.form.get("name", ""))
        flash(message, "success" if ok else "error")
        return redirect(url_for("grades_exams"))

    @app.route("/grades/subjects/<int:subject_id>/edit", methods=["POST"])
    @require_perm("grades.manage")
    def grades_subject_edit(subject_id):
        if not can("grades.subject.other") and not can("grades.exam.manage"):
            return permissions.forbidden_response("grades.subject.other")
        conn = db.get_db()
        ok, message = stats_service.update_subject(
            conn, subject_id, request.form.get("name", "")
        )
        flash(message, "success" if ok else "error")
        return redirect(url_for("grades_exams", subject=subject_id))

    @app.route("/grades/subjects/<int:subject_id>/delete", methods=["POST"])
    @require_perm("grades.manage")
    def grades_subject_delete(subject_id):
        if not can("grades.subject.other") and not can("grades.exam.manage"):
            return permissions.forbidden_response("grades.subject.other")
        conn = db.get_db()
        ok, message = stats_service.delete_subject(conn, subject_id)
        flash(message, "success" if ok else "error")
        return redirect(url_for("grades_exams"))

    @app.route("/grades/items/<int:item_id>/edit", methods=["POST"])
    @require_perm("grades.manage")
    def grades_item_edit(item_id):
        conn = db.get_db()
        item = stats_service.get_grade_item(conn, item_id)
        if item is None:
            abort(404)
        own_subject = (g.account["subject"] or "").strip()
        allow_other = can("grades.subject.other")
        if not _subject_write_allowed(own_subject, allow_other, item["subject_name"]):
            return permissions.forbidden_response("grades.subject.other")
        target_subject_id = item["subject_id"]
        posted_subject = _subject_id_from_form(request.form)
        if posted_subject is not None and posted_subject != item["subject_id"]:
            if not allow_other:
                return permissions.forbidden_response("grades.subject.other")
            target = stats_service.get_subject(conn, posted_subject)
            if target is None:
                flash("科目不存在", "error")
                return redirect(url_for("grades_exams", subject=item["subject_id"]))
            target_subject_id = posted_subject
        ok, message = stats_service.update_grade_item(
            conn,
            item_id,
            request.form.get("name", ""),
            request.form.get("weight", ""),
            target_subject_id,
            request.form.get("min_score", "0"),
            request.form.get("max_score", "100"),
            request.form.get("bonus_max", "0"),
            tag=request.form.get("tag", ""),
        )
        flash(message, "success" if ok else "error")
        return redirect(url_for("grades_exams", subject=target_subject_id))

    @app.route("/grades/items/<int:item_id>/delete", methods=["POST"])
    @require_perm("grades.manage")
    def grades_item_delete(item_id):
        conn = db.get_db()
        item = stats_service.get_grade_item(conn, item_id)
        if item is None:
            abort(404)
        own_subject = (g.account["subject"] or "").strip()
        if not _subject_write_allowed(
            own_subject, can("grades.subject.other"), item["subject_name"]
        ):
            return permissions.forbidden_response("grades.subject.other")
        subject_id = item["subject_id"]
        ok, message = stats_service.delete_grade_item(conn, item_id)
        flash(message, "success" if ok else "error")
        return redirect(url_for("grades_exams", subject=subject_id))

    @app.route("/grades/items/<int:item_id>/subitems/add", methods=["POST"])
    @require_perm("grades.manage")
    def grades_subitem_add(item_id):
        conn = db.get_db()
        task = stats_service.get_grade_item(conn, item_id)
        if task is None:
            abort(404)
        own_subject = (g.account["subject"] or "").strip()
        if not _subject_write_allowed(
            own_subject, can("grades.subject.other"), task["subject_name"]
        ):
            return permissions.forbidden_response("grades.subject.other")
        ok, message = stats_service.create_subitem(
            conn,
            item_id,
            request.form.get("name", ""),
            request.form.get("min_score", "0"),
            request.form.get("max_score", "100"),
        )
        flash(message, "success" if ok else "error")
        return redirect(url_for("grades_exams", subject=task["subject_id"]))

    @app.route("/grades/subitems/<int:subitem_id>/edit", methods=["POST"])
    @require_perm("grades.manage")
    def grades_subitem_edit(subitem_id):
        conn = db.get_db()
        row = conn.execute(
            "SELECT g.parent_id, p.subject_id, s.name AS subject_name "
            "FROM grade_items g JOIN grade_items p ON p.id = g.parent_id "
            "JOIN subjects s ON s.id = p.subject_id WHERE g.id = ?",
            (subitem_id,),
        ).fetchone()
        if row is None:
            abort(404)
        own_subject = (g.account["subject"] or "").strip()
        if not _subject_write_allowed(
            own_subject, can("grades.subject.other"), row["subject_name"]
        ):
            return permissions.forbidden_response("grades.subject.other")
        ok, message = stats_service.update_subitem(
            conn,
            subitem_id,
            request.form.get("name", ""),
            request.form.get("min_score", "0"),
            request.form.get("max_score", "100"),
        )
        flash(message, "success" if ok else "error")
        return redirect(url_for("grades_exams", subject=row["subject_id"]))

    @app.route("/grades/subitems/<int:subitem_id>/delete", methods=["POST"])
    @require_perm("grades.manage")
    def grades_subitem_delete(subitem_id):
        conn = db.get_db()
        row = conn.execute(
            "SELECT g.parent_id, p.subject_id, s.name AS subject_name "
            "FROM grade_items g JOIN grade_items p ON p.id = g.parent_id "
            "JOIN subjects s ON s.id = p.subject_id WHERE g.id = ?",
            (subitem_id,),
        ).fetchone()
        if row is None:
            abort(404)
        own_subject = (g.account["subject"] or "").strip()
        if not _subject_write_allowed(
            own_subject, can("grades.subject.other"), row["subject_name"]
        ):
            return permissions.forbidden_response("grades.subject.other")
        ok, message = stats_service.delete_subitem(conn, subitem_id)
        flash(message, "success" if ok else "error")
        return redirect(url_for("grades_exams", subject=row["subject_id"]))

    @app.route("/grades/config", methods=["POST"])
    @require_perm("grades.manage")
    def grades_config_save():
        ok, message = stats_service.update_grade_settings(db.get_db(), request.form)
        flash(message, "success" if ok else "error")
        subject = request.form.get("return_subject") or None
        if subject:
            return redirect(url_for("grades_exams", subject=subject))
        return redirect(url_for("grades_exams"))

    # ---------- 等级设置 ----------

    def _level_redirect(form):
        subject = (form.get("return_subject") or "").strip()
        if subject:
            return redirect(url_for("grades_exams", subject=subject))
        return redirect(url_for("grades_exams"))

    @app.route("/grades/levels/add", methods=["POST"])
    @require_perm("grades.manage")
    def grades_level_add():
        scope = _subject_id_from_form(request.form)
        ok, message = stats_service.create_grade_level(
            db.get_db(),
            request.form.get("name", ""),
            request.form.get("min_score", ""),
            subject_id=scope,
        )
        flash(message, "success" if ok else "error")
        return _level_redirect(request.form)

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
        return _level_redirect(request.form)

    @app.route("/grades/levels/<int:level_id>/delete", methods=["POST"])
    @require_perm("grades.manage")
    def grades_level_delete(level_id):
        ok, message = stats_service.delete_grade_level(db.get_db(), level_id)
        flash(message, "success" if ok else "error")
        return _level_redirect(request.form)
