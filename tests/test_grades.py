from tests.conftest import create_teacher_with_perms, post_form


def test_grades_page_has_stats_ranking_and_missing(admin_client):
    response = admin_client.get("/grades")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "加权总评" in html
    assert "分数段分布" in html
    assert "—" in html

    response = admin_client.get("/grades?group=第一组")
    assert response.status_code == 200
    assert "第一组" in response.get_data(as_text=True)


def test_grades_edit_all_and_single_exam(admin_client):
    response = admin_client.get("/grades/edit")
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert html.count("score-input") == 60

    response = admin_client.get("/grades/edit?exam=1")
    html = response.get_data(as_text=True)
    assert html.count("score-input") == 20

    response = post_form(
        admin_client,
        "/grades/edit",
        {"score_1_1": "88", "exam": "1", "page": "1"},
    )
    assert response.status_code == 302
    assert "exam=1" in response.headers["Location"]

    response = post_form(
        admin_client,
        "/grades/edit",
        {"score_1_1": "120", "exam": "1", "page": "1"},
        follow_redirects=True,
    )
    assert "分数必须在 0 到 100 之间" in response.get_data(as_text=True)


def test_exam_settings_add_and_weight_warning(admin_client):
    response = admin_client.get("/grades/exams")
    assert response.status_code == 200

    response = post_form(
        admin_client, "/grades/exams", {"name": "实验", "weight": "0.1"}
    )
    assert response.status_code == 302
    html = admin_client.get("/grades/exams").get_data(as_text=True)
    assert "实验" in html
    assert "建议调整为 100%" in html

    response = post_form(
        admin_client, "/grades/exams", {"name": "实验", "weight": "0.1"}
    )
    assert "成绩项名称已存在" in response.get_data(as_text=True)


def test_grades_subject_lock_permission_and_filter(admin_client, app):
    response = post_form(
        admin_client,
        "/grades/exams",
        {"name": "物理实验", "weight": "0.5", "subject": "物理"},
    )
    assert response.status_code == 302
    html = admin_client.get("/grades/exams").get_data(as_text=True)
    assert "物理实验" in html
    assert "物理" in html

    filtered = admin_client.get("/grades?subject=物理").get_data(as_text=True)
    assert "物理实验" in filtered
    assert "平时成绩" not in filtered
    assert "全部" in filtered

    edit_html = admin_client.get("/grades/edit?subject=物理").get_data(as_text=True)
    assert "物理实验" in edit_html
    assert "平时成绩" not in edit_html
    assert edit_html.count("score-input") == 20

    limited = create_teacher_with_perms(app, "math_exam", "数学", ["grades.exam.create"])
    response = post_form(
        limited,
        "/grades/exams",
        {"name": "数学单元", "weight": "0.5", "subject": "物理"},
    )
    assert response.status_code == 302
    with app.app_context():
        import db

        conn = db.get_db()
        row = conn.execute(
            "SELECT subject FROM exams WHERE name = '数学单元'"
        ).fetchone()
        assert row["subject"] == "数学"

    other = create_teacher_with_perms(
        app,
        "other_exam",
        "数学",
        ["grades.exam.create", "grades.subject.other"],
    )
    response = post_form(
        other,
        "/grades/exams",
        {"name": "英语测验", "weight": "0.5", "subject": "英语"},
    )
    assert response.status_code == 302
    with app.app_context():
        import db

        conn = db.get_db()
        row = conn.execute(
            "SELECT subject FROM exams WHERE name = '英语测验'"
        ).fetchone()
        assert row["subject"] == "英语"

    blocked = create_teacher_with_perms(app, "no_subject_exam", "", ["grades.exam.create"])
    response = post_form(
        blocked,
        "/grades/exams",
        {"name": "未设置科目成绩项", "weight": "0.5", "subject": "随便"},
    )
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "未设置任教学科" in html
    with app.app_context():
        import db

        conn = db.get_db()
        exists = conn.execute(
            "SELECT 1 FROM exams WHERE name = '未设置科目成绩项'"
        ).fetchone()
        assert exists is None

    warnings = admin_client.get("/grades/exams").get_data(as_text=True)
    assert "科目「数学」权重合计为 50%，建议调整为 100%" in warnings


def test_grades_exam_duplicate_name_allowed_in_different_subject(admin_client):
    response = post_form(
        admin_client,
        "/grades/exams",
        {"name": "阶段测试", "weight": "0.5", "subject": "语文"},
    )
    assert response.status_code == 302
    response = post_form(
        admin_client,
        "/grades/exams",
        {"name": "阶段测试", "weight": "0.5", "subject": "英语"},
    )
    assert response.status_code == 302
    response = post_form(
        admin_client,
        "/grades/exams",
        {"name": "阶段测试", "weight": "0.5", "subject": "语文"},
    )
    assert response.status_code == 200
    assert "成绩项名称已存在" in response.get_data(as_text=True)
