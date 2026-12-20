import pytest

import db
import seed
from app import create_app


def init_demo_db(db_path):
    conn = db.connect(db_path)
    try:
        db.apply_schema(conn)
        seed.init_system_data(conn)
        seed.seed_demo(conn)
    finally:
        conn.close()


@pytest.fixture()
def app(tmp_path):
    db_path = str(tmp_path / "test.db")
    init_demo_db(db_path)
    return create_app(
        {
            "DATABASE": db_path,
            "TESTING": True,
            "SECRET_KEY": "test-secret",
        }
    )


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def admin_client(app):
    test_client = app.test_client()
    login(test_client, "admin", "admin123")
    return test_client


@pytest.fixture()
def visitor_client(app):
    test_client = app.test_client()
    login(test_client, "visitor", "visitor123")
    return test_client


def csrf_token(client):
    with client.session_transaction() as sess:
        token = sess.get("_csrf_token")
    if token:
        return token
    client.get("/login", follow_redirects=True)
    with client.session_transaction() as sess:
        return sess["_csrf_token"]


def post_form(client, url, data=None, **kwargs):
    payload = dict(data or {})
    payload.setdefault("csrf_token", csrf_token(client))
    return client.post(url, data=payload, **kwargs)


def post_api(client, url, **kwargs):
    headers = dict(kwargs.pop("headers", {}))
    headers.setdefault("X-CSRF-Token", csrf_token(client))
    return client.post(url, headers=headers, **kwargs)


def login(client, username, password):
    response = post_form(
        client, "/login", {"username": username, "password": password}
    )
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/")
    return response
