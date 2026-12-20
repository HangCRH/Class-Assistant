from tests.conftest import post_form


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
