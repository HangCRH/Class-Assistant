from app import create_app
from tests.conftest import post_api, post_form


def test_rollcall_api_returns_pool_and_updates_history(admin_client):
    response = admin_client.get("/rollcall")
    assert response.status_code == 200
    assert "候选池" in response.get_data(as_text=True)

    response = post_api(admin_client, "/api/rollcall")
    body = response.get_json()
    assert response.status_code == 200
    assert body["ok"] is True
    data = body["data"]
    assert data["chosen"]["id"]
    assert len(data["pool"]) == 35
    assert "ranking" in data
    assert "history" in data
    assert data["total_calls"] == 81


def test_rollcall_empty_roster_returns_400(tmp_path):
    application = create_app(
        {
            "DATABASE": str(tmp_path / "empty.db"),
            "TESTING": True,
            "SECRET_KEY": "test-secret",
        }
    )
    client = application.test_client()
    response = post_form(
        client,
        "/setup",
        {"username": "root", "password": "123456", "confirm": "123456"},
    )
    assert response.status_code == 302

    response = post_api(client, "/api/rollcall")
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "BAD_REQUEST"

    html = client.get("/rollcall").get_data(as_text=True)
    assert "名单为空" in html


def test_rollcall_requires_permission(visitor_client):
    response = visitor_client.get("/rollcall")
    assert response.status_code == 403
    assert "你没有权限查看此页面" in response.get_data(as_text=True)

    response = visitor_client.post("/api/rollcall")
    assert response.status_code == 400

    response = post_api(visitor_client, "/api/rollcall")
    assert response.status_code == 403
    assert response.get_json()["error"]["code"] == "FORBIDDEN"
