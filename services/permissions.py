import functools

from flask import g, has_request_context, render_template, request

from services.common import json_error

PERMISSION_CATALOG = [
    {"key": "student.create", "name": "添加学生", "group_name": "学生名单", "description": "新增学生"},
    {"key": "student.edit", "name": "编辑学生", "group_name": "学生名单", "description": "修改姓名、分组、必点系数"},
    {"key": "student.delete", "name": "移出学生", "group_name": "学生名单", "description": "软删除学生（active = 0）"},

    {"key": "rollcall.view", "name": "查看点名页", "group_name": "随机点名", "description": "进入点名页，看候选池、次数榜、点名历史"},
    {"key": "rollcall.use", "name": "执行点名", "group_name": "随机点名", "description": "点击抽取并写入点名记录，隐含 rollcall.view"},

    {"key": "homework.view", "name": "查看作业", "group_name": "作业统计", "description": "查看作业列表、作业详情、预警名单与提交情况"},
    {"key": "homework.manage", "name": "管理作业", "group_name": "作业统计", "description": "新增、修改、删除作业，隐含 homework.view"},
    {"key": "homework.record", "name": "录入提交状态", "group_name": "作业统计", "description": "录入、修改学生作业提交状态，隐含 homework.view"},
    {"key": "homework.subject.other", "name": "操作其他科目作业", "group_name": "作业统计", "description": "新增、修改、删除其他科目的作业，或录入其他科目作业的提交状态、修改其科目"},
    {"key": "homework.export", "name": "导出预警", "group_name": "作业统计", "description": "下载预警名单 CSV，隐含 homework.view"},

    {"key": "grades.view", "name": "查看成绩", "group_name": "成绩分析", "description": "查看成绩表、总评、排名、统计与等级分布"},
    {"key": "grades.manage", "name": "管理成绩项", "group_name": "成绩分析", "description": "管理本科目的成绩项、子项与等级，设置权重、分数范围与附加分上限，隐含 grades.view"},
    {"key": "grades.record", "name": "录入成绩", "group_name": "成绩分析", "description": "录入、修改分数、附加分、缺考与不适用状态，隐含 grades.view"},
    {"key": "grades.exam.manage", "name": "管理大考", "group_name": "成绩分析", "description": "新建、编辑、发布、锁定、重开与删除大考，设置大考科目范围与各科满分权重，隐含 grades.view"},
    {"key": "grades.subject.other", "name": "操作其他科目成绩项", "group_name": "成绩分析", "description": "管理其他科目的成绩项、大考任务，或录入其他科目成绩"},

    {"key": "class.view", "name": "查看班级设置", "group_name": "班级设置", "description": "查看班级信息、学生管理、教师管理入口"},
    {"key": "class.edit", "name": "修改班级信息", "group_name": "班级设置", "description": "保存班级名称、学年学期等，隐含 class.view"},

    {"key": "account.view", "name": "查看账号", "group_name": "账号管理", "description": "查看账号列表"},
    {"key": "account.create", "name": "添加账号", "group_name": "账号管理", "description": "创建账号，隐含 account.view"},
    {"key": "account.edit", "name": "编辑账号", "group_name": "账号管理", "description": "启用 / 停用账号、重置密码，隐含 account.view"},
    {"key": "account.assign_role", "name": "调整账号角色", "group_name": "账号管理", "description": "修改账号的角色，隐含 account.view"},

    {"key": "role.view", "name": "查看角色", "group_name": "角色权限", "description": "查看角色列表和权限配置"},
    {"key": "role.create", "name": "新建角色", "group_name": "角色权限", "description": "新建自定义角色，隐含 role.view"},
    {"key": "role.edit", "name": "编辑角色信息", "group_name": "角色权限", "description": "修改自定义角色的名称与说明，隐含 role.view"},
    {"key": "role.grant", "name": "分配角色权限", "group_name": "角色权限", "description": "修改角色拥有的权限矩阵，隐含 role.view"},
    {"key": "role.delete", "name": "删除角色", "group_name": "角色权限", "description": "删除未被使用的自定义角色，隐含 role.view"},

    {"key": "settings.view", "name": "查看系统信息", "group_name": "系统", "description": "查看只读系统信息"},
    {"key": "settings.edit", "name": "修改系统配置（预留）", "group_name": "系统", "description": "预留权限；当前系统信息页只读，无可用编辑项，隐含 settings.view"},
]

PERMISSION_KEYS = tuple(item["key"] for item in PERMISSION_CATALOG)
PERMISSION_KEY_SET = set(PERMISSION_KEYS)
PERMISSION_NAMES = {item["key"]: item["name"] for item in PERMISSION_CATALOG}
PERMISSION_GROUPS = ["学生名单", "随机点名", "作业统计", "成绩分析", "班级设置", "账号管理", "角色权限", "系统"]

SYSTEM_ROLE_DEFAULTS = {
    "super_admin": None,
    "admin": [
        "rollcall.view", "rollcall.use",
        "homework.view", "homework.manage", "homework.record",
        "homework.subject.other", "homework.export",
        "grades.view", "grades.manage", "grades.record", "grades.exam.manage",
        "grades.subject.other",
        "class.view", "class.edit",
    ],
    "user": [],
}

CLASS_MANAGE_PERMS = ("student.create", "student.edit", "student.delete")
MANAGE_ENTRY_PERMS = (
    ("class.view",)
    + CLASS_MANAGE_PERMS
    + ("account.view", "role.view", "settings.view")
)


def load_implications(conn):
    if has_request_context() and hasattr(g, "_permission_implications"):
        return g._permission_implications
    rows = conn.execute(
        "SELECT permission_key, implied_key FROM permission_implications "
        "ORDER BY permission_key ASC, implied_key ASC"
    ).fetchall()
    result = {}
    for row in rows:
        permission_key = row["permission_key"]
        implied_key = row["implied_key"]
        if permission_key not in PERMISSION_KEY_SET or implied_key not in PERMISSION_KEY_SET:
            continue
        result.setdefault(permission_key, []).append(implied_key)
    result = {key: tuple(values) for key, values in result.items()}
    if has_request_context():
        g._permission_implications = result
    return result


def implied_keys(key, implications):
    seen = {key}
    result = set()
    stack = [key]
    while stack:
        for implied in implications.get(stack.pop(), ()):
            if implied not in seen:
                seen.add(implied)
                result.add(implied)
                stack.append(implied)
    result.discard(key)
    return tuple(sorted(result))


def expand_perms(perms, implications):
    result = set(p for p in perms if p in PERMISSION_KEY_SET)
    changed = True
    while changed:
        changed = False
        for key in list(result):
            for implied in implications.get(key, ()):
                if implied not in result:
                    result.add(implied)
                    changed = True
    return result


def has_perm(key):
    if getattr(g, "is_super_admin", False):
        return True
    return key in getattr(g, "perms", set())


def can_manage_entry():
    return any(has_perm(key) for key in MANAGE_ENTRY_PERMS)


def can_access_class():
    return has_perm("class.view") or any(
        has_perm(key) for key in CLASS_MANAGE_PERMS
    )


def forbidden_response(perm_key=None):
    forbidden_name = PERMISSION_NAMES.get(perm_key, "") if perm_key else ""
    if request.path.startswith("/manage"):
        context = {"forbidden_perm": perm_key, "forbidden_name": forbidden_name}
        if request.headers.get("X-Partial") == "1":
            return render_template("manage/_forbidden.html", **context), 403
        return render_template("manage/base_manage.html", active_tab="", **context), 403
    module = ""
    if request.path.startswith("/homework"):
        module = "homework"
    elif request.path.startswith("/grades"):
        module = "grades"
    return render_template(
        "forbidden.html",
        module=module,
        forbidden_perm=perm_key,
        forbidden_name=forbidden_name,
    ), 403


def require_perm(key, api=False):
    def decorator(view):
        @functools.wraps(view)
        def wrapped(*args, **kwargs):
            if has_perm(key):
                return view(*args, **kwargs)
            if api or request.path.startswith("/api/"):
                return json_error(403, "FORBIDDEN", "没有权限访问该接口")
            return forbidden_response(key)

        return wrapped

    return decorator
