# 权限设计

ClassMate 采用**数据驱动的自定义权限**：权限键、角色、角色拥有的权限全部存在数据库里，代码只检查权限键，不写死角色名。

- 账号类型 `type` 回答「这个账号是谁」：`teacher` 教师、`student` 学生（需关联在册学生，只能分配普通用户角色，可登录查看本人信息）。
- 角色 `role` 回答「这个账号是什么身份」：系统角色或超管自定义的角色。
- 权限 `permission` 回答「能做什么」：细粒度权限键，决定菜单、按钮和路由访问。

## 1. 权限粒度

采用**细粒度**：每个模块拆开 view / create / edit / delete / export 等动作。

- 基线权限（所有已登录账号固定拥有，不可配置）：
  - 查看学生名单只读信息（姓名、学号、分组）
  - 进入首页概览（各区块仍按对应权限显示）
  - 退出登录
- 可配置权限共 27 个，按模块分组。

### 1.1 可配置权限目录

| 分组 | 权限键 | 名称 | 说明 |
|---|---|---|---|
| 学生名单 | `student.create` | 添加学生 | 新增学生 |
| 学生名单 | `student.edit` | 编辑学生 | 修改姓名、分组、必点系数 |
| 学生名单 | `student.delete` | 移出学生 | 软删除学生（`active = 0`） |
| 加权点名 | `rollcall.view` | 查看点名页 | 进入点名页，看候选池、次数榜、点名历史 |
| 加权点名 | `rollcall.use` | 执行点名 | 点击抽取并写入点名记录，隐含 `rollcall.view` |
| 作业统计 | `homework.view` | 查看作业 | 查看作业列表、预警名单、提交情况 |
| 作业统计 | `homework.create` | 添加作业 | 新建作业，隐含 `homework.view` |
| 作业统计 | `homework.subject.other` | 添加其他科目作业 | 添加作业时可选择非本人任教学科；需配合 `homework.create` 使用 |
| 作业统计 | `homework.edit` | 录入提交状态 | 保存学生的提交状态，隐含 `homework.view` |
| 作业统计 | `homework.export` | 导出预警 | 下载预警名单 CSV，隐含 `homework.view` |
| 成绩分析 | `grades.view` | 查看成绩 | 查看成绩表、总评、排名、统计与分布 |
| 成绩分析 | `grades.exam.create` | 添加成绩项 | 新建平时 / 期中 / 期末等成绩项，隐含 `grades.view` |
| 成绩分析 | `grades.subject.other` | 添加其他科目成绩项 | 添加成绩项时可选择非本人任教学科；需配合 `grades.exam.create` 使用 |
| 成绩分析 | `grades.edit` | 录入成绩 | 录入、修改分数，隐含 `grades.view` |
| 班级设置 | `class.view` | 查看班级设置 | 查看班级信息、学生管理、教师管理入口 |
| 班级设置 | `class.edit` | 修改班级信息 | 保存班级名称、学年学期等，隐含 `class.view` |
| 账号管理 | `account.view` | 查看账号 | 查看账号列表 |
| 账号管理 | `account.create` | 添加账号 | 创建账号，隐含 `account.view` |
| 账号管理 | `account.edit` | 编辑账号 | 启用 / 停用账号、重置密码，隐含 `account.view` |
| 账号管理 | `account.assign_role` | 调整账号角色 | 修改账号的角色，隐含 `account.view` |
| 角色权限 | `role.view` | 查看角色 | 查看角色列表和权限配置 |
| 角色权限 | `role.create` | 新建角色 | 新建自定义角色，隐含 `role.view` |
| 角色权限 | `role.edit` | 编辑角色信息 | 修改自定义角色的名称与说明，隐含 `role.view` |
| 角色权限 | `role.grant` | 分配角色权限 | 修改角色拥有的权限矩阵，隐含 `role.view` |
| 角色权限 | `role.delete` | 删除角色 | 删除未被使用的自定义角色，隐含 `role.view` |
| 系统 | `settings.view` | 查看系统配置 | 查看系统配置和系统信息 |
| 系统 | `settings.edit` | 修改系统配置 | 保存班级名称、学期等配置，隐含 `settings.view` |

### 1.2 权限隐含关系

保存角色权限时按以下规则自动补齐；判断 `has_perm()` 时也会展开一次，避免数据存得不完整导致误判。

| 拥有 | 自动隐含 |
|---|---|
| `rollcall.use` | `rollcall.view` |
| `homework.create` / `homework.edit` / `homework.export` | `homework.view` |
| `grades.exam.create` / `grades.edit` | `grades.view` |
| `class.edit` | `class.view` |
| `account.create` / `account.edit` / `account.assign_role` | `account.view` |
| `role.create` / `role.edit` / `role.grant` / `role.delete` | `role.view` |
| `settings.edit` | `settings.view` |

配置页的复选框联动：

- 勾选高级权限时自动勾选对应的 `view`。
- 取消 `view` 时自动取消所有依赖它的权限。

## 2. 角色

### 2.1 系统角色

| code | 名称 | 可删除 | 可改权限 | 默认权限 |
|---|---|---|---|---|
| `super_admin` | 超级管理员 | 否 | 否 | 全部权限，代码直接放行 |
| `admin` | 管理员 | 否 | 仅超级管理员可改 | 业务权限（见下） |
| `user` | 普通用户 | 否 | 仅超级管理员可改 | 无（仅基线权限） |

`admin` 默认权限（共 13 项）：

```
rollcall.view, rollcall.use
homework.view, homework.create, homework.subject.other, homework.edit, homework.export
grades.view, grades.exam.create, grades.subject.other, grades.edit
class.view, class.edit
```

不包含学生管理（`student.create` / `student.edit` / `student.delete`，默认仅超级管理员拥有，可按需授予）、账号、角色、系统配置相关权限。

`super_admin` 不依赖 `role_permissions` 表，始终拥有全部权限：

- 不可删除、不可改名、权限只读；
- 至少保留一个启用状态的超级管理员账号，否则禁止停用、降级、删除最后一个超级管理员。

### 2.2 自定义角色

- 拥有 `role.create` 的账号可以新建自定义角色，填写名称（必填、唯一）、说明。
- `code` 由系统自动生成（如 `custom_3`），只在程序内部使用，界面显示 `name`。
- 自定义角色权限保存在 `role_permissions`。
- 删除自定义角色前必须满足：
  - 不是系统角色；
  - 没有任何账号引用该角色（有则阻止并提示「仍有 N 个账号使用该角色」）；
  - 操作者满足第 6 节的防提权规则。

### 2.3 账号类型与角色约束

- `type = 'teacher'`：可分配任意有权限分配的角色（受第 6 节限制）。
- `type = 'student'`：只能分配内置 `user` 角色，且必须关联一名在册且未被其他账号关联的学生；登录后首页展示个人数据，`/students/<本人 id>` 可查看本人点名、作业、成绩区块，查看其他学生仅显示基础信息。
- 非超级管理员不能创建或分配 `super_admin` 角色的账号，也不能修改、停用、重置超级管理员账号。

## 3. 数据表结构

```sql
CREATE TABLE IF NOT EXISTS roles (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    code        TEXT    NOT NULL UNIQUE,
    name        TEXT    NOT NULL UNIQUE,
    description TEXT    NOT NULL DEFAULT '',
    is_system   INTEGER NOT NULL DEFAULT 0 CHECK (is_system IN (0, 1)),
    created_at  TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS permissions (
    key         TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    group_name  TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS role_permissions (
    role_id        INTEGER NOT NULL REFERENCES roles(id) ON DELETE CASCADE,
    permission_key TEXT    NOT NULL REFERENCES permissions(key) ON DELETE CASCADE,
    PRIMARY KEY (role_id, permission_key)
);
```

`accounts` 表调整：

```sql
CREATE TABLE IF NOT EXISTS accounts (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT    NOT NULL UNIQUE,
    password_hash TEXT    NOT NULL,
    type          TEXT    NOT NULL CHECK (type IN ('teacher', 'student')),
    role_id       INTEGER NOT NULL REFERENCES roles(id),
    subject       TEXT    NOT NULL DEFAULT '',   -- 任教学科（教师）
    student_id    INTEGER REFERENCES students(id) ON DELETE CASCADE,
    active        INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    created_at    TEXT    NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_accounts_student_id ON accounts(student_id)
    WHERE student_id IS NOT NULL;
```

- 原来的 `accounts.role` 文本列去掉，统一用 `role_id`。
- `type` 与角色分开存储，不混在一起。
- 账号不再存独立的显示姓名字段：界面展示时，学生账号取关联学生的 `students.name`（未关联或学生不存在时回退 `username`），教师账号显示 `username`；`subject` 仅教师使用；`student_id` 仅学生账号使用，非空时部分唯一索引保证一名学生最多关联一个账号。
- `super_admin` 角色可以在 `roles` 表存在，但它的权限不写进 `role_permissions`，由代码直接放行。

### 3.1 初始化规则

- 权限目录和系统角色在 `permissions` / `roles` 为空时写入一次。
- **每次启动不能重写默认权限**，否则会覆盖超管改过的配置。
- 系统角色缺失时补建，但已有角色不重置权限。
- 提供「恢复默认」操作：只重置系统角色的默认权限，自定义角色不动。

## 4. 权限判断与执行

### 4.1 请求上下文

```
before_request:
  1. 按 session["uid"] 查当前账号
  2. 账号停用或不存在 → 401 / 跳登录
  3. 查账号的 role
  4. 若角色 code == "super_admin":
       g.is_super_admin = True
       g.perms = 全部权限键集合
     否则:
       g.perms = 该 role_id 在 role_permissions 中的权限键，再展开隐含权限
```

- 每次请求重新查库，权限修改后下一个请求立即生效。
- 不在 session 里缓存角色或权限。
- 账号或角色异常找不到时默认拒绝（空权限集合），不能默认放行。

### 4.2 代码接口

```python
has_perm(key)          # g.is_super_admin or key in g.perms

@require_perm("grades.edit")     # 无权限时保留页面布局，在右侧内容区渲染 403 提示，不整页跳转
@require_perm("rollcall.use", api=True)  # API 路由：不满足返回 403 JSON
```

模板全局函数：

```jinja2
{% if can("student.create") %} ... {% endif %}
```

- 侧边栏菜单项、页面按钮、表单操作都按 `can()` 显示。
- **页面隐藏只是交互层，所有路由仍然必须有 `@require_perm(...)`**。
- 权限键集中在 `services/permissions.py`，seed、装饰器、模板共用同一份常量，不散落硬编码。

## 5. 页面与权限映射

| 页面 / 动作 | 所需权限 |
|---|---|
| `/` 首页 | 已登录（各区块按对应权限显示） |
| `/manage` 管理中心入口 | 任意一个管理中心权限（`class.view` / `account.view` / `role.view` / `settings.view`） |
| `/students` 查看名单 | 已登录（基线权限，只读公开） |
| `/students/<id>` 学生详情 | 已登录（基础信息）；本人为学生账号时自动可见点名 / 作业 / 成绩区块；查看其他学生时分别需 `rollcall.view` / `homework.view` / `grades.view`；必点系数与编辑入口 `student.edit` / `student.create` |
| 班级设置 → 学生管理：添加学生 | `student.create` |
| 班级设置 → 学生管理：调整必点系数 / 编辑 | `student.edit` |
| 班级设置 → 学生管理：移出 | `student.delete` |
| `/rollcall` 查看页面 | `rollcall.view` |
| `POST /api/rollcall` 执行点名 | `rollcall.use` |
| `/homework` `/homework/<id>` 查看 | `homework.view` |
| `/homework/add` 添加作业 | `homework.create`；非本人任教学科还需 `homework.subject.other` |
| 保存提交状态 | `homework.edit` |
| 导出预警 CSV | `homework.export` |
| `/grades` 查看 | `grades.view` |
| `/grades/edit` 录入成绩 | `grades.edit` |
| `/grades/exams` 成绩项设置 | `grades.exam.create`；非本人任教学科还需 `grades.subject.other` |
| `/manage/class` 查看班级设置 | `class.view` |
| 保存班级信息 | `class.edit` |
| `/manage/accounts` 查看 | `account.view`（按第 6 节可见范围过滤） |
| `/manage/accounts/add` 添加账号 | `account.create` |
| `/manage/accounts/<id>` 账号 / 教师详情 | `account.view`（目标须在可管理范围内）；编辑资料 / 启停 / 重置密码 `account.edit`；调整角色 `account.assign_role` |
| 启停账号、重置密码 | `account.edit` |
| 修改账号角色 | `account.assign_role` |
| `/manage/roles` 查看 | `role.view` |
| `/manage/roles/add` 新建角色 | `role.create` |
| 修改角色名称 / 说明 | `role.edit` |
| `/manage/roles/<id>/permissions` 权限矩阵 | `role.grant` |
| 删除自定义角色 | `role.delete` |
| `/manage/settings` 查看 | `settings.view` |
| 保存系统设置 | `settings.edit` |

> 任何页面权限不足都**不整页跳 403**：保留侧边栏，能进入模块时保留模块标签栏，仅在右侧内容区显示「你没有权限查看此页面」（HTTP 状态码仍为 403）。包括没有模块入口权限（如无 `homework.view` 访问 `/homework`、无任何管理中心权限访问 `/manage`）和缺少标签页 / 子页权限（如 `/homework/add` 缺 `homework.create`、`/grades/edit` 缺 `grades.edit`）。

菜单项显示规则：

| 菜单 | 显示条件 |
|---|---|
| 首页 | 已登录 |
| 学生名单 | 已登录 |
| 加权点名 | `can("rollcall.view")` |
| 作业统计 | `can("homework.view")` |
| 成绩分析 | `can("grades.view")` |
| 管理中心 | `can("class.view") or can("account.view") or can("role.view") or can("settings.view")` |

管理中心内部 tab 显示规则：

| 子页面 | 显示条件 |
|---|---|
| 班级设置 | `can("class.view")` |
| 账号管理 | `can("account.view")` |
| 角色权限 | `can("role.view")` |
| 系统设置 | `can("settings.view")` |

## 6. 委派管理与防提权规则

由于账号管理、角色管理都可以通过权限矩阵委派给非超级管理员，必须遵守以下护栏。

### 6.1 基本定义

- **有效权限集合**：某个角色在展开隐含关系后的全部权限键。
- **子集关系**：`P(角色 A) ⊆ P(操作者)`，表示操作者覆盖该角色的全部权限。
- **可管理对象**：非超级管理员只能管理有效权限是自己子集的角色和账号；超级管理员不受此限制。

### 6.2 角色相关规则

| 操作 | 规则 |
|---|---|
| `role.view` 列表范围 | 超级管理员看全部；非超管只看有效权限 ⊆ 自己权限的角色 |
| `role.create` | 可建自定义角色；初始权限必须是操作者有效权限的子集 |
| `role.grant` | 保存的新权限集合必须是操作者有效权限的子集；不能授予自己没有的权限 |
| `role.edit` | 只能改自定义角色的名称 / 说明；系统角色只有超管能改 |
| `role.delete` | 只能删自定义角色；有账号引用时阻止；目标角色权限需 ⊆ 操作者权限 |
| 系统角色保护 | `admin` / `user` 的权限修改仅超级管理员可操作 |
| `super_admin` | 任何非超管不可见、不可改、不可删；超级管理员也不可修改其权限（始终全部） |
| 修改自己所属角色 | 非超管不能修改自己所属角色的权限（防止自我提权或误操作把自己锁死）；超管除外 |

### 6.3 账号相关规则

| 操作 | 规则 |
|---|---|
| `account.view` 列表范围 | 超管看全部账号；非超管只看「目标角色有效权限 ⊆ 自己权限」的账号，看不到超管账号，也看不到比自己权限更大的角色账号 |
| `account.create` | 只能创建角色权限 ⊆ 自己权限的账号；`student` 类型只能分配 `user` 角色且必须关联在册且未关联其他账号的学生；非超管不能创建 `super_admin` |
| `account.edit` | 只能启停、重置密码「可管理账号」；不能停用自己；删除 / 停用最后一个可用超级管理员永远禁止 |
| `account.assign_role` | 只能把账号分配到权限 ⊆ 自己权限的角色；不能修改自己的角色；非超管不能分配 `super_admin`；目标账号也必须是自己可管理的账号 |
| 超管账号 | 只有超级管理员可以操作其他超级管理员账号；不能停用、降级或删除最后一个启用的超级管理员 |

### 6.4 示例

- 某个自定义角色只有 `role.view` + `role.grant` + `grades.view`：
  - 它只能把「成绩查看」这类权限授给其他自定义角色；
  - 不能给自己或其他角色加上 `grades.edit`、`account.assign_role`；
  - 看不到、也不能修改管理员角色和超级管理员角色；
  - 列表里只能看到权限不超过它的自定义角色。
- 某个自定义角色有 `account.view` + `account.assign_role` + `homework.view` + `homework.edit`：
  - 可以把一个账号改为「只含作业权限」的自定义角色；
  - 不能把别人提升为管理员或超管，也不能动自己的角色；
  - 账号列表里看不到管理员和超管账号。
- 超级管理员：
  - 可以管理所有角色和账号；
  - 仍然受「至少保留一个启用超管」和「不能修改 super_admin 权限」约束。

### 6.5 校验顺序

保存任何账号 / 角色变更前，后端按顺序检查：

1. 当前账号是否登录、是否启用；
2. 是否拥有对应权限键；
3. 目标对象是否存在；
4. 目标角色 / 账号是否在操作者的可管理范围内；
5. 业务约束（最后一个超管、自操作、角色是否被引用、学号 / 用户名唯一等）；
6. 数据库事务提交。

任一不通过：页面路由保留布局并在右侧内容区显示 403 提示，或 flash 报错；API 路由返回 403 / 400 JSON。

## 7. 角色管理页面 `/manage/roles`

- 访问权限：`role.view`；按按钮分别判断 `role.create` / `role.edit` / `role.grant` / `role.delete`。
- 角色列表：显示角色名称、系统 / 自定义标签、权限数量、账号数量、操作。
- 新建角色独立子页 `/manage/roles/add`：名称、说明，创建后默认无权限。
- 权限矩阵独立子页 `/manage/roles/<id>/permissions`：按分组展示复选框；勾选依赖自动补齐；取消 view 自动取消依赖它的权限。
- 安全约束在前端隐藏不可操作项，后端再次校验第 6 节规则。
- `/manage/roles`、`/manage/roles/add`、`/manage/roles/<id>/permissions` 都属于管理中心外壳：缺少对应权限时保留侧边栏与可用的 tab 栏，右侧内容区显示「你没有权限查看此页面」；没有任何管理中心权限访问 `/manage` 时同样保留布局，只显示右侧提示，不整页跳 403。

## 8. 实现文件对应

| 文件 | 职责 |
|---|---|
| `schema.sql` | `roles` / `permissions` / `role_permissions` 表 |
| `services/permissions.py` | 权限目录、隐含关系、展开函数、`has_perm`、`require_perm`、`can` |
| `services/auth.py` | 登录、创建账号、角色分配、`before_request` 加载权限 |
| `services/roles.py` | 角色与权限矩阵的增删改查、防提权与防锁死校验 |
| `app.py` | 页面与 API 路由上的 `@require_perm(...)` |
| `templates/base.html` | 侧边栏按 `can()` 显示菜单 |
| `templates/manage/base_manage.html` | 管理中心外壳与二级 tab |
| `templates/manage/class.html` | 班级设置（班级信息 / 学生管理 / 教师管理） |
| `templates/manage/roles.html` | 角色列表 |
| `templates/manage/role_add.html` | 新建自定义角色 |
| `templates/manage/role_permissions.html` | 权限矩阵配置页 |
| `templates/manage/accounts.html` | 账号列表，角色下拉动态读取 `roles` 表 |
| `templates/manage/account_add.html` | 添加账号 |
| `templates/manage/account_detail.html` | 教师 / 账号详情 |
| `templates/student_detail.html` | 学生详情 |
| `templates/manage/settings.html` | 系统设置 |
| `seed.py` | 首次初始化权限目录与默认角色权限 |

## 9. 不能做的事

- 不能把角色判断重新写死成 `if role == "admin"`。
- 不能只在模板隐藏按钮而路由不校验权限。
- 不能允许非超管授予自己没有的权限，或分配比自己权限更高的角色。
- 不能允许删除最后一个启用的超级管理员。
- 不能让每次启动覆盖已经保存的权限配置。
