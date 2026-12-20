from app import create_app
from tests.conftest import csrf_token, login, post_form


def test_first_run_setup_flow(tmp_path):
    application = create_app(
        {
            "DATABASE": str(tmp_path / "fresh.db"),
            "TESTING": True,
            "SECRET_KEY": "test-secret",
        }
    )
    client = application.test_client()

    response = client.get("/")
    assert response.status_code == 302
    assert "/setup" in response.headers["Location"]

    response = client.get("/setup")
    assert response.status_code == 200
    assert "初始化系统" in response.get_data(as_text=True)

    response = post_form(
        client, "/setup", {"username": "root", "password": "123", "confirm": "123"}
    )
    assert response.status_code == 200
    assert "密码至少 6 位" in response.get_data(as_text=True)

    response = post_form(
        client,
        "/setup",
        {"username": "root", "password": "123456", "confirm": "654321"},
    )
    assert response.status_code == 200
    assert "两次输入的密码不一致" in response.get_data(as_text=True)

    response = post_form(
        client,
        "/setup",
        {"username": "root", "password": "123456", "confirm": "123456"},
    )
    assert response.status_code == 302
    assert "/manage/class" in response.headers["Location"]

    response = client.get("/manage/class")
    assert response.status_code == 200
    assert "班级信息" in response.get_data(as_text=True)

    response = client.get("/setup")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]

    response = client.get("/api/students")
    assert response.status_code == 200
    assert response.get_json()["data"]["total"] == 0

    response = post_form(client, "/logout")
    assert response.status_code == 302
    login(client, "root", "123456")


def test_login_failure_and_inactive_account(client, admin_client):
    response = post_form(
        client, "/login", {"username": "admin", "password": "wrong"}
    )
    assert response.status_code == 200
    assert "用户名或密码错误" in response.get_data(as_text=True)

    response = post_form(
        admin_client, "/manage/accounts/3/toggle", {"next": "/manage/accounts"}
    )
    assert response.status_code == 302

    other = client.application.test_client()
    response = post_form(
        other, "/login", {"username": "visitor", "password": "visitor123"}
    )
    assert response.status_code == 200
    assert "账号已停用" in response.get_data(as_text=True)


def test_logout_requires_csrf_and_clears_session(admin_client):
    assert admin_client.get("/").status_code == 200
    response = admin_client.post("/logout")
    assert response.status_code == 400

    response = post_form(admin_client, "/logout")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]

    response = admin_client.get("/")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_security_headers_and_external_assets(client):
    response = client.get("/login")
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert "default-src 'self'" in response.headers["Content-Security-Policy"]
    assert response.headers["Cache-Control"] == "no-store"
    html = response.get_data(as_text=True)
    assert "js/theme-init.js" in html
    assert "<style>" not in html
    assert "onclick=" not in html
    assert csrf_token(client)
