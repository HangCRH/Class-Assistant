import sqlite3

from services import accounts as accounts_service
from tests.conftest import login, post_form


def test_manage_index_and_partial_refresh(admin_client):
    response = admin_client.get("/manage")
    assert response.status_code == 302
    assert "/manage/class" in response.headers["Location"]

    response = admin_client.get("/manage/class")
    assert response.status_code == 200
    assert "学生管理" in response.get_data(as_text=True)

    response = admin_client.get("/manage/class", headers={"X-Partial": "1"})
    text = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "学生管理" in text
    assert "<!DOCTYPE html>" not in text


def test_class_info_and_teacher_profile(admin_client):
    response = post_form(
        admin_client,
        "/manage/class/info",
        {
            "class_name": "测试班级",
            "class_term": "2026",
            "class_school": "",
            "class_note": "",
        },
    )
    assert response.status_code == 302
    html = admin_client.get("/manage/class").get_data(as_text=True)
    assert "测试班级" in html

    response = post_form(
        admin_client,
        "/manage/class/teachers/2/edit",
        {"subject": "物理", "next": "/manage/accounts/2"},
    )
    assert response.status_code == 302
    detail = admin_client.get("/manage/accounts/2").get_data(as_text=True)
    assert "物理" in detail


def test_accounts_api_visibility_and_fields(admin_client):
    response = admin_client.get("/api/accounts?page=1&page_size=10")
    body = response.get_json()["data"]
    assert response.status_code == 200
    assert body["total"] == 3
    assert body["counts"]["all"] == 3
    assert all("password_hash" not in item for item in body["items"])
    assert all("display_name" not in item for item in body["items"])
    assert "username" in body["items"][0]

    response = admin_client.get("/api/accounts?type=teacher")
    assert response.get_json()["data"]["total"] == 3

    response = admin_client.get("/api/accounts?q=teacher")
    assert response.get_json()["data"]["total"] == 1

    response = admin_client.get("/api/accounts?active=0")
    assert response.get_json()["data"]["total"] == 0


def test_account_crud_and_detail(admin_client):
    response = admin_client.get("/manage/accounts/1")
    assert response.status_code == 200
    assert "账号操作" in response.get_data(as_text=True)

    response = post_form(
        admin_client,
        "/manage/accounts/add",
        {
            "username": "newteacher",
            "password": "pass123",
            "subject": "物理",
            "type": "teacher",
            "role_id": "2",
        },
    )
    assert response.status_code == 302

    response = post_form(
        admin_client, "/manage/accounts/4/toggle", {"next": "/manage/accounts"}
    )
    assert response.status_code == 302

    response = post_form(
        admin_client, "/manage/accounts/4/reset", {"password": "newpass1"}
    )
    assert response.status_code == 302

    response = post_form(
        admin_client, "/manage/accounts/4/role", {"role_id": "3"}
    )
    assert response.status_code == 302

    response = admin_client.get("/api/accounts?q=newteacher")
    assert response.get_json()["data"]["total"] == 1


def test_roles_permissions_and_defaults(admin_client, app):
    response = admin_client.get("/manage/roles")
    assert response.status_code == 200
    assert "角色权限" in response.get_data(as_text=True)

    response = post_form(
        admin_client,
        "/manage/roles/add",
        {"name": "学习委员", "description": "收作业"},
    )
    assert response.status_code == 302
    assert "学习委员" in admin_client.get("/manage/roles").get_data(as_text=True)

    with app.app_context():
        import db

        conn = db.get_db()
        custom_id = conn.execute(
            "SELECT id FROM roles WHERE name = '学习委员'"
        ).fetchone()["id"]

    response = post_form(
        admin_client,
        "/manage/roles/%d/permissions" % custom_id,
        {"perms": ["homework.edit", "rollcall.use", "grades.view"]},
    )
    assert response.status_code == 302

    with app.app_context():
        import db

        conn = db.get_db()
        saved = {
            row["permission_key"]
            for row in conn.execute(
                "SELECT permission_key FROM role_permissions WHERE role_id = ?",
                (custom_id,),
            ).fetchall()
        }
    assert saved == {
        "homework.edit",
        "homework.view",
        "rollcall.use",
        "rollcall.view",
        "grades.view",
    }

    response = post_form(admin_client, "/manage/roles/%d/delete" % custom_id)
    assert response.status_code == 302

    response = post_form(admin_client, "/manage/roles/reset-defaults")
    assert response.status_code == 302
    with app.app_context():
        import db

        conn = db.get_db()
        admin_role_id = conn.execute(
            "SELECT id FROM roles WHERE code = 'admin'"
        ).fetchone()["id"]
        admin_perms = {
            row["permission_key"]
            for row in conn.execute(
                "SELECT permission_key FROM role_permissions WHERE role_id = ?",
                (admin_role_id,),
            ).fetchall()
        }
    assert admin_perms.isdisjoint(
        {"student.create", "student.edit", "student.delete"}
    )
    assert {"homework.subject.other", "grades.subject.other"} <= admin_perms


def test_settings_and_system_info(admin_client):
    response = admin_client.get("/manage/settings")
    assert response.status_code == 200
    assert "系统信息" in response.get_data(as_text=True)

    response = post_form(
        admin_client,
        "/manage/settings",
        {"site_title": "ClassMate 测试", "page_size_default": "20"},
    )
    assert response.status_code == 302

    html = admin_client.get("/").get_data(as_text=True)
    assert "<title>首页 ClassMate 测试</title>" in html
    login_html = admin_client.application.test_client().get("/login").get_data(as_text=True)
    assert "<title>登录 ClassMate 测试</title>" in login_html

    response = admin_client.get("/api/students")
    assert len(response.get_json()["data"]["items"]) == 20


def test_account_integrity_error_message_mapping():
    assert (
        accounts_service._account_integrity_message(
            sqlite3.IntegrityError("UNIQUE constraint failed: accounts.username"),
            "账号数据无效",
        )
        == "用户名已存在"
    )
    assert (
        accounts_service._account_integrity_message(
            sqlite3.IntegrityError("UNIQUE constraint failed: accounts.student_id"),
            "账号数据无效",
        )
        == "该学生已关联其他学生账号"
    )
    assert (
        accounts_service._account_integrity_message(
            sqlite3.IntegrityError("some other constraint"),
            "账号数据无效",
        )
        == "账号数据无效"
    )


def test_student_account_link_and_login_view(admin_client, app):
    with app.app_context():
        import db

        conn = db.get_db()
        user_role_id = conn.execute(
            "SELECT id FROM roles WHERE code = 'user'"
        ).fetchone()["id"]
        admin_role_id = conn.execute(
            "SELECT id FROM roles WHERE code = 'admin'"
        ).fetchone()["id"]

    add_html = admin_client.get("/manage/accounts/add?type=student").get_data(
        as_text=True
    )
    assert "关联学生" in add_html
    assert 'data-role-code="user"' in add_html

    response = post_form(
        admin_client,
        "/manage/accounts/add",
        {
            "username": "stu001",
            "password": "pass123",
            "type": "student",
            "role_id": str(admin_role_id),
            "student_id": "1",
        },
        follow_redirects=True,
    )
    assert "学生账号只能分配普通用户角色" in response.get_data(as_text=True)

    response = post_form(
        admin_client,
        "/manage/accounts/add",
        {
            "username": "stu001",
            "password": "pass123",
            "type": "student",
            "role_id": str(user_role_id),
            "student_id": "",
        },
        follow_redirects=True,
    )
    assert "请选择要关联的学生" in response.get_data(as_text=True)

    response = post_form(
        admin_client,
        "/manage/accounts/add",
        {
            "username": "stu001",
            "password": "pass123",
            "type": "student",
            "role_id": str(user_role_id),
            "student_id": "1",
        },
    )
    assert response.status_code == 302

    response = post_form(
        admin_client,
        "/manage/accounts/add",
        {
            "username": "stu002",
            "password": "pass123",
            "type": "student",
            "role_id": str(user_role_id),
            "student_id": "1",
        },
        follow_redirects=True,
    )
    assert "该学生已关联其他学生账号" in response.get_data(as_text=True)

    with app.app_context():
        import db

        conn = db.get_db()
        account = conn.execute(
            "SELECT a.id, a.student_id, s.name "
            "FROM accounts a JOIN students s ON s.id = a.student_id "
            "WHERE a.username = 'stu001'"
        ).fetchone()
        assert account["student_id"] == 1
        account_id = account["id"]
        loaded = accounts_service.load_account(conn, account_id)
        assert loaded["shown_name"] == account["name"]

    detail = admin_client.get("/manage/accounts/%d" % account_id).get_data(
        as_text=True
    )
    assert "关联学生" in detail

    response = post_form(
        admin_client,
        "/manage/class/teachers/%d/edit" % account_id,
        {
            "student_id": "2",
            "next": "/manage/accounts/%d" % account_id,
        },
    )
    assert response.status_code == 302
    with app.app_context():
        import db

        conn = db.get_db()
        student_name = conn.execute(
            "SELECT name FROM students WHERE id = 2"
        ).fetchone()["name"]
        loaded = accounts_service.load_account(conn, account_id)
        assert loaded["shown_name"] == student_name

    student_client = app.test_client()
    login(student_client, "stu001", "pass123")
    html = student_client.get("/").get_data(as_text=True)
    assert "我的信息" in html
    assert "我的点名记录" in html
    assert "被点次数" in html
    assert "管理中心" not in html

    own_detail = student_client.get("/students/2").get_data(as_text=True)
    assert "点名情况" in own_detail
    assert "作业情况" in own_detail
    assert "成绩情况" in own_detail

    other_detail = student_client.get("/students/1").get_data(as_text=True)
    assert "基础信息" in other_detail
    assert "作业情况" not in other_detail
    assert "成绩情况" not in other_detail

    assert student_client.get("/homework").status_code == 403
    assert student_client.get("/grades").status_code == 403
    assert student_client.get("/rollcall").status_code == 403
    assert student_client.get("/manage").status_code == 403


def test_anti_escalation_and_last_super_admin(admin_client, app):
    with app.app_context():
        import db

        conn = db.get_db()
        conn.execute(
            "INSERT INTO roles (code, name, description, is_system, created_at) "
            "VALUES ('custom_mgr', '权限管理员', '', 0, '2026-01-01 00:00:00')"
        )
        manager_role_id = conn.execute(
            "SELECT id FROM roles WHERE code = 'custom_mgr'"
        ).fetchone()["id"]
        for key in [
            "role.view",
            "role.grant",
            "role.create",
            "account.view",
            "account.create",
            "account.assign_role",
            "grades.view",
        ]:
            conn.execute(
                "INSERT INTO role_permissions (role_id, permission_key) VALUES (?, ?)",
                (manager_role_id, key),
            )
        from werkzeug.security import generate_password_hash

        conn.execute(
            "INSERT INTO accounts "
            "(username, password_hash, type, role_id, subject, active, created_at) "
            "VALUES (?, ?, 'teacher', ?, '', 1, '2026-01-01 00:00:00')",
            ("manager", generate_password_hash("manager123"), manager_role_id),
        )
        conn.commit()
        admin_role_id = conn.execute(
            "SELECT id FROM roles WHERE code = 'admin'"
        ).fetchone()["id"]

    client = app.test_client()
    login(client, "manager", "manager123")

    html = client.get("/manage/roles").get_data(as_text=True)
    assert "权限管理员" in html
    assert "超级管理员" not in html

    assert client.get("/manage/roles/%d/permissions" % admin_role_id).status_code == 403

    response = client.get("/manage/roles/%d/permissions" % manager_role_id)
    assert response.status_code == 200
    assert "不能修改自己所属角色的权限" in response.get_data(as_text=True)

    response = post_form(
        client,
        "/manage/roles/%d/permissions" % manager_role_id,
        {"perms": ["grades.view"]},
    )
    assert response.status_code == 403

    names = {
        item["username"]
        for item in client.get("/api/accounts?page_size=50")
        .get_json()["data"]["items"]
    }
    assert "admin" not in names
    assert "teacher" not in names
    assert "manager" in names
    assert "visitor" in names

    assert client.get("/manage/accounts/1").status_code == 403
    assert client.get("/manage/accounts/2").status_code == 403

    response = post_form(
        client,
        "/manage/accounts/add",
        {
            "username": "badguy",
            "password": "pass123",
            "type": "teacher",
            "role_id": str(admin_role_id),
        },
        follow_redirects=True,
    )
    assert "不能分配权限高于自己的角色" in response.get_data(as_text=True)

    with app.app_context():
        import db

        conn = db.get_db()
        conn.row_factory = sqlite3.Row
        super_target = accounts_service.load_account(conn, 1)
        actor = {
            "id": 999,
            "role_id": manager_role_id,
            "perms": set(),
            "is_super_admin": True,
        }
        ok, message = accounts_service.toggle_account(conn, actor, super_target)
        assert ok is False and "超级管理员" in message
        ok, message = accounts_service.change_account_role(
            conn, actor, super_target, admin_role_id
        )
        assert ok is False and "超级管理员" in message


def test_visitor_inline_forbidden_and_api_errors(visitor_client):
    response = visitor_client.get("/homework")
    assert response.status_code == 403
    html = response.get_data(as_text=True)
    assert "你没有权限查看此页面" in html
    assert 'class="sidebar"' in html
    assert 'class="tabs"' not in html

    response = visitor_client.get("/manage")
    assert response.status_code == 403
    html = response.get_data(as_text=True)
    assert "你没有权限查看此页面" in html
    assert 'class="sidebar"' in html

    response = visitor_client.get("/api/accounts")
    assert response.status_code == 403
    assert response.get_json()["error"]["code"] == "FORBIDDEN"

    response = visitor_client.get("/api/not-exist")
    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "NOT_FOUND"

    response = visitor_client.get("/not-exist")
    assert response.status_code == 404
    assert "页面不存在" in response.get_data(as_text=True)
