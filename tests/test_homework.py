from tests.conftest import post_form


def test_homework_list_filters_and_pagination(admin_client):
    response = admin_client.get("/homework")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "作业一览" in html
    assert "作业五：文件读写" in html

    response = admin_client.get("/homework?filter=in_progress")
    html = response.get_data(as_text=True)
    assert "作业五：文件读写" in html
    assert "作业一：变量与输入" not in html

    response = admin_client.get("/homework?filter=closed")
    html = response.get_data(as_text=True)
    assert "作业一：变量与输入" in html

    response = admin_client.get("/homework?filter=missing")
    assert response.status_code == 200


def test_homework_add_validation_and_create(admin_client):
    response = post_form(
        admin_client, "/homework/add", {"title": "", "due_date": "2026-12-31"}
    )
    assert response.status_code == 200
    assert "作业名称不能为空" in response.get_data(as_text=True)

    response = post_form(
        admin_client,
        "/homework/add",
        {"title": "测试作业", "due_date": "not-a-date", "description": ""},
    )
    assert "截止日期格式不正确" in response.get_data(as_text=True)

    response = post_form(
        admin_client,
        "/homework/add",
        {"title": "测试作业", "due_date": "2026-12-31", "description": "说明"},
    )
    assert response.status_code == 302
    html = admin_client.get("/homework").get_data(as_text=True)
    assert "测试作业" in html


def test_homework_detail_save_and_export(admin_client):
    response = admin_client.get("/homework/1")
    assert response.status_code == 200
    assert response.get_data(as_text=True).count("status_") >= 20

    response = post_form(
        admin_client,
        "/homework/1/save",
        {"status_1": "submitted", "page": "1", "status": ""},
    )
    assert response.status_code == 302
    assert "/homework/1" in response.headers["Location"]

    response = admin_client.get("/homework/export.csv")
    assert response.status_code == 200
    assert response.data.startswith("\ufeff".encode("utf-8"))
    assert response.mimetype == "text/csv"
    text = response.data.decode("utf-8-sig")
    assert "学号,姓名,分组,连续未交次数" in text


def test_homework_requires_permission(visitor_client):
    response = visitor_client.get("/homework")
    assert response.status_code == 403
    html = response.get_data(as_text=True)
    assert "你没有权限查看此页面" in html
    assert 'class="sidebar"' in html
