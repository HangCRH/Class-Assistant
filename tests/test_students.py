from tests.conftest import post_form


def test_students_api_pagination_and_filters(admin_client):
    response = admin_client.get("/api/students?page=1&page_size=10")
    data = response.get_json()["data"]
    assert response.status_code == 200
    assert data["total"] == 40
    assert data["pages"] == 4
    assert len(data["items"]) == 10
    assert data["items"][0]["student_no"] == "24001"

    response = admin_client.get("/api/students?q=24001")
    assert response.get_json()["data"]["total"] == 1

    response = admin_client.get("/api/students?group=第一组")
    assert response.get_json()["data"]["total"] == 8

    response = admin_client.get("/api/students?page=99")
    assert response.get_json()["data"]["page"] == 4

    response = admin_client.get("/api/students?q=%25")
    assert response.get_json()["data"]["total"] == 0

    response = admin_client.get("/api/students?page=abc&page_size=999")
    data = response.get_json()["data"]
    assert data["page"] == 1
    assert data["page_size"] == 10


def test_student_detail_and_permission_blocks(admin_client, visitor_client):
    response = admin_client.get("/students/1")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "基础信息" in html
    assert "成绩情况" in html

    response = admin_client.get("/students/99999")
    assert response.status_code == 404

    response = visitor_client.get("/students/1")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "基础信息" in html
    assert "成绩情况" not in html
    assert "必点系数" not in html


def test_student_management_crud(admin_client):
    response = post_form(
        admin_client,
        "/manage/class/students/add",
        {
            "student_no": "24001",
            "name": "重复学号",
            "group_name": "第一组",
            "weight_mult": "1",
            "s_status": "1",
            "s_page": "1",
        },
        follow_redirects=True,
    )
    assert "学号已存在" in response.get_data(as_text=True)
    total_after_duplicate = admin_client.get(
        "/api/students?page=1&page_size=10"
    ).get_json()["data"]["total"]
    assert total_after_duplicate == 40

    response = post_form(
        admin_client,
        "/manage/class/students/add",
        {
            "student_no": "24998",
            "name": "非数字系数",
            "group_name": "第六组",
            "weight_mult": "nan",
            "s_status": "1",
            "s_page": "1",
        },
        follow_redirects=True,
    )
    assert "必点系数必须是数字" in response.get_data(as_text=True)
    assert "学号已存在" not in response.get_data(as_text=True)

    response = post_form(
        admin_client,
        "/manage/class/students/1/edit",
        {
            "name": "许雨轩",
            "group_name": "第一组",
            "weight_mult": "nan",
            "s_status": "1",
            "s_page": "1",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "必点系数必须是数字" in response.get_data(as_text=True)

    response = post_form(
        admin_client,
        "/manage/class/students/add",
        {
            "student_no": "24999",
            "name": "新同学",
            "group_name": "第六组",
            "weight_mult": "1.2",
            "s_status": "1",
            "s_page": "1",
        },
    )
    assert response.status_code == 302

    response = post_form(
        admin_client,
        "/manage/class/students/41/edit",
        {
            "name": "新同学改",
            "group_name": "第六组",
            "weight_mult": "1.3",
            "s_status": "1",
            "s_page": "1",
        },
    )
    assert response.status_code == 302

    response = post_form(
        admin_client,
        "/manage/class/students/41/delete",
        {"s_status": "1", "s_page": "1"},
    )
    assert response.status_code == 302

    response = admin_client.get("/students/41")
    assert response.status_code == 404
