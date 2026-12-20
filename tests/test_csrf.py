from tests.conftest import post_form


def test_form_post_without_csrf_rejected(client):
    response = client.post(
        "/login", data={"username": "admin", "password": "admin123"}
    )
    assert response.status_code == 400
    assert "请求校验失败" in response.get_data(as_text=True)


def test_api_post_without_csrf_rejected(admin_client):
    response = admin_client.post("/api/rollcall")
    assert response.status_code == 400
    body = response.get_json()
    assert body["ok"] is False
    assert body["error"]["code"] == "BAD_REQUEST"


def test_form_post_with_csrf_succeeds(client):
    response = post_form(
        client, "/login", {"username": "admin", "password": "admin123"}
    )
    assert response.status_code == 302
