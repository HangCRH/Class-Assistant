import functools

from flask import g, render_template, request

from services.common import json_error

PERMISSION_CATALOG = [
    {"key": "student.create", "name": "添加学生", "group_name": "学生名单", "description": "新增学生"},
    {"key": "student.edit", "name": "编辑学生", "group_name": "学生名单", "description": "修改姓名、分组、必点系数"},
    {"key": "student.delete", "name": "移出学生", "group_name": "学生名单", "description": "软删除学生（active = 0）"},

    {"key": "rollcall.view", "name": "查看点名页", "group_name": "加权点名", "description": "进入点名页，看候选池、次数榜、点名历史"},
    {"key": "rollcall.use", "name": "执行点名", "group_name": "加权点名", "description": "点击抽取并写入点名记录，隐含 rollcall.view"},

    {"key": "homework.view", "name": "查看作业", "group_name": "作业统计", "description": "查看作业列表、预警名单、提交情况"},
    {"key": "homework.create", "name": "添加作业", "group_name": "作业统计", "description": "新建作业，隐含 homework.view"},
    {"key": "homework.subject.other", "name": "添加其他科目作业", "group_name": "作业统计", "description": "添加作业时可选择非本人任教学科"},
    {"key": "homework.edit", "name": "录入提交状态", "group_name": "作业统计", "description": "保存学生的提交状态，隐含 homework.view"},
    {"key": "homework.export", "name": "导出预警", "group_name": "作业统计", "description": "下载预警名单 CSV，隐含 homework.view"},

    {"key": "grades.view", "name": "查看成绩", "group_name": "成绩分析", "description": "查看成绩表、总评、排名、统计与分布"},
    {"key": "grades.exam.create", "name": "添加成绩项", "group_name": "成绩分析", "description": "新建平时 / 期中 / 期末等成绩项，隐含 grades.view"},
    {"key": "grades.subject.other", "name": "添加其他科目成绩项", "group_name": "成绩分析", "description": "添加成绩项时可选择非本人任教学科"},
    {"key": "grades.edit", "name": "录入成绩", "group_name": "成绩分析", "description": "录入、修改分数，隐含 grades.view"},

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

    {"key": "settings.view", "name": "查看系统配置", "group_name": "系统", "description": "查看系统配置和系统信息"},
    {"key": "settings.edit", "name": "修改系统配置", "group_name": "系统", "description": "保存站点配置，隐含 settings.view"},
]

PERMISSION_KEYS = tuple(item["key"] for item in PERMISSION_CATALOG)
PERMISSION_KEY_SET = set(PERMISSION_KEYS)
PERMISSION_NAMES = {item["key"]: item["name"] for item in PERMISSION_CATALOG}
PERMISSION_GROUPS = ["学生名单", "加权点名", "作业统计", "成绩分析", "班级设置", "账号管理", "角色权限", "系统"]

IMPLICATIONS = {
    "rollcall.use": ("rollcall.view",),
    "homework.create": ("homework.view",),
    "homework.edit": ("homework.view",),
    "homework.export": ("homework.view",),
    "grades.exam.create": ("grades.view",),
    "grades.edit": ("grades.view",),
    "class.edit": ("class.view",),
    "account.create": ("account.view",),
    "account.edit": ("account.view",),
    "account.assign_role": ("account.view",),
    "role.create": ("role.view",),
    "role.edit": ("role.view",),
    "role.grant": ("role.view",),
    "role.delete": ("role.view",),
    "settings.edit": ("settings.view",),
}

SYSTEM_ROLE_DEFAULTS = {
    "super_admin": None,
    "admin": [
        "student.create", "student.edit", "student.delete",
        "rollcall.view", "rollcall.use",
        "homework.view", "homework.create", "homework.subject.other",
        "homework.edit", "homework.export",
        "grades.view", "grades.exam.create", "grades.subject.other", "grades.edit",
        "class.view", "class.edit",
    ],
    "user": [],
}

MANAGE_ENTRY_PERMS = ("class.view", "account.view", "role.view", "settings.view")


def expand_perms(perms):
    result = set(p for p in perms if p in PERMISSION_KEY_SET)
    changed = True
    while changed:
        changed = False
        for key in list(result):
            for implied in IMPLICATIONS.get(key, ()):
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
