# 权限设计

ClassMate 采用**数据驱动的自定义权限**：权限键、角色、角色拥有的权限全部存在数据库里，代码只检查权限键，不写死角色名。

- 账号类型 `type` 回答「这个账号是谁」：`teacher` 教师、`student` 学生（需关联在册学生，只能分配普通用户角色，可登录查看本人信息）。
- 角色 `role` 回答「这个账号是什么身份」：系统角色或超管自定义的角色。
- 权限 `permission` 回答「能做什么」：细粒度权限键，决定菜单、按钮和路由访问。

## 1. 权限粒度

采用**细粒度**：每个模块拆开 view / create / edit / delete / export 等动作。

- 基线权限（所有已登录账号固定拥有，不可配置）：
  - 查看学生名单只读信息（姓名、学号、分组、被点次数）
  - 进入首页概览（各区块仍按对应权限显示）
  - 退出登录
- 可配置权限共 26 个，按模块分组。

### 1.1 可配置权限目录

| 分组 | 权限键 | 名称 | 说明 |
|---|---|---|---|
| 学生名单 | `student.create` | 添加学生 | 新增学生 |
| 学生名单 | `student.edit` | 编辑学生 | 修改姓名、分组、必点系数 |
| 学生名单 | `student.delete` | 移出学生 | 软删除学生（`active = 0`） |
| 随机点名 | `rollcall.view` | 查看点名页 | 进入点名页，看候选池、次数榜、点名历史 |
| 随机点名 | `rollcall.use` | 执行点名 | 点击抽取并写入点名记录，隐含 `rollcall.view` |
| 作业统计 | `homework.view` | 查看作业 | 查看作业列表、作业详情、预警名单与提交情况，并导出当前可见作业数据 |
| 作业统计 | `homework.manage` | 管理作业 | 新增 / 修改 / 删除作业，隐含 `homework.view` |
| 作业统计 | `homework.record` | 录入提交状态 | 录入、导入已交 / 迟交 / 未交 / 无需提交，隐含 `homework.view` |
| 作业统计 | `homework.subject.other` | 操作其他科目作业 | 新增 / 修改 / 删除其他科目作业、修改科目、录入或导入其他科目提交状态 |
| 成绩分析 | `grades.view` | 查看成绩 | 查看按科目 / 按考试 / 全科汇总成绩、总评、排名、统计与分布，并导出当前可见成绩数据 |
| 成绩分析 | `grades.manage` | 管理成绩项 | 管理本科目成绩任务、子项、分类标签、权重 / 分数范围 / 附加分、等级与计分设置，隐含 `grades.view` |
| 成绩分析 | `grades.record` | 录入成绩 | 按任务录入分数 / 子项 / 附加分与正常 / 缺考 / 不适用 / 未录入状态，隐含 `grades.view` |
| 成绩分析 | `grades.exam.manage` | 管理大考 | 新建 / 编辑 / 发布 / 锁定 / 重开 / 删除大考与科目范围，隐含 `grades.view` |
| 成绩分析 | `grades.subject.other` | 操作其他科目成绩项 | 管理其他科目的成绩任务、大考任务，录入其他科目成绩 |
| 班级设置 | `class.view` | 查看班级设置 | 查看班级信息、学生管理、教师管理入口；拥有任一 `student.*` 权限时也可进入学生管理 |
| 班级设置 | `class.edit` | 修改班级信息 | 保存班级名称、学年学期、学校、备注，隐含 `class.view` |
| 账号管理 | `account.view` | 查看账号 | 查看账号列表 |
| 账号管理 | `account.create` | 添加账号 | 创建账号，隐含 `account.view` |
| 账号管理 | `account.edit` | 编辑账号 | 启用 / 停用账号、重置密码，隐含 `account.view` |
| 账号管理 | `account.assign_role` | 调整账号角色 | 修改账号的角色，隐含 `account.view` |
| 角色权限 | `role.view` | 查看角色 | 查看角色列表和权限配置 |
| 角色权限 | `role.create` | 新建角色 | 新建自定义角色，隐含 `role.view` |
| 角色权限 | `role.edit` | 编辑角色信息 | 修改角色的名称与说明，隐含 `role.view` |
| 角色权限 | `role.grant` | 分配角色权限 | 修改角色拥有的权限矩阵，隐含 `role.view` |
| 角色权限 | `role.delete` | 删除角色 | 删除未被使用的自定义角色，隐含 `role.view` |
| 系统 | `settings.view` | 查看系统信息 | 查看只读系统信息 |
| 系统 | `settings.edit` | 修改系统配置（预留） | 预留权限；当前系统信息页只读，无可用编辑项，隐含 `settings.view` |

### 1.2 权限隐含关系

隐含关系保存在数据库 `permission_implications` 表中（`permission_key -> implied_key`），默认数据由 `seed.py` 初始化；运行时从数据库读取，不在代码里写死。默认只包含动作 → 对应 `view` 的关系，不包含 `create → edit` 之类的跨动作包含。

保存角色权限时按以下规则自动补齐；判断 `has_perm()` 时也会展开一次，避免数据存得不完整导致误判。

| 拥有 | 自动隐含 |
|---|---|
| `rollcall.use` | `rollcall.view` |
| `homework.manage` / `homework.record` | `homework.view` |
| `grades.manage` / `grades.record` / `grades.exam.manage` | `grades.view` |
| `class.edit` | `class.view` |
| `account.create` / `account.edit` / `account.assign_role` | `account.view` |
| `role.create` / `role.edit` / `role.grant` / `role.delete` | `role.view` |
| `settings.edit` | `settings.view` |

配置页的复选框联动：

- 勾选高级权限时自动勾选对应的 `view`。
- 取消 `view` 时自动取消所有依赖它的权限。
- 后端保存权限时使用 `expand_perms` 从数据库中的隐含关系补齐（兜底）；前端勾选基于同一张表生成 `data-requires` 并自动勾选子项。

## 2. 角色

### 2.1 系统角色

| code | 名称 | 可删除 | 可改名称 / 说明 | 可改权限 | 默认权限 |
|---|---|---|---|---|---|
| `super_admin` | 超级管理员 | 否 | 是（仅超级管理员且拥有 `role.edit`） | 否 | 全部权限，代码直接放行 |
| `admin` | 管理员 | 否 | 是（需 `role.edit` 且可管理） | 仅超级管理员可改 | 业务权限（见下） |
| `user` | 普通用户 | 否 | 是（需 `role.edit` 且可管理） | 仅超级管理员可改 | 无（仅基线权限） |

`admin` 默认权限（共 12 项）：

```
rollcall.view, rollcall.use
homework.view, homework.manage, homework.record, homework.subject.other
grades.view, grades.manage, grades.record, grades.subject.other
class.view, class.edit
```

不包含学生管理（`student.create` / `student.edit` / `student.delete`，默认仅超级管理员拥有，可按需授予）、账号、角色、系统信息相关权限。授予任一 `student.*` 后即可进入学生管理区块，无需额外 `class.view`。

`super_admin` 不依赖 `role_permissions` 表，始终拥有全部权限：

- 不可删除、权限只读；名称与说明可由超级管理员通过 `role.edit` 修改；
- 至少保留一个启用状态的超级管理员账号，否则禁止停用、降级、删除最后一个超级管理员。

### 2.2 自定义角色

- 系统角色与自定义角色在同一个角色列表中合并显示，不再按「系统 / 自定义」拆分筛选。
- 系统角色不可删除，但名称与说明可编辑（需 `role.edit` 且目标在可管理范围内）。
- 拥有 `role.create` 的账号可以新建自定义角色，填写名称（必填、唯一）、说明。
- `code` 由系统自动生成（如 `custom_3`），只在程序内部使用，界面显示 `name`。
- 自定义角色权限保存在 `role_permissions`。
- 删除自定义角色前必须满足：
  - 不是系统角色；
  - 没有任何账号引用该角色（有则阻止并提示「仍有 N 个账号使用该角色」）；
  - 操作者满足第 6 节的防提权规则。

### 2.3 账号类型与角色约束

- `type = 'teacher'`：可分配任意有权限分配的角色（受第 6 节限制）。
- `type = 'student'`：只能分配内置 `user` 角色，且必须关联一名在册且未被其他账号关联的学生；登录后首页展示个人数据，`/students/<本人 id>` 可查看本人点名、作业、成绩区块，查看其他学生仅显示基础信息；可导出本人作业与本人成绩汇总（仅本人数据，无数据时不显示入口）。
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

CREATE TABLE IF NOT EXISTS permission_implications (
    permission_key TEXT NOT NULL REFERENCES permissions(key) ON DELETE CASCADE,
    implied_key    TEXT NOT NULL REFERENCES permissions(key) ON DELETE CASCADE,
    PRIMARY KEY (permission_key, implied_key),
    CHECK (permission_key != implied_key)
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
- 启动时清理已经不在权限目录中的旧权限键（例如已移除的 `homework.create` / `homework.edit` / `grades.exam.create` / `grades.edit`），同时清理它们在 `role_permissions` 与 `permission_implications` 中的引用；不重写仍有效的权限配置。
- `permission_implications` 表为空时写入默认隐含关系（动作 → view）；已有数据不覆盖，之后以数据库内容为准。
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

@require_perm("grades.record")   # 无权限时保留页面布局，在右侧内容区渲染 403 提示，不整页跳转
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
| `/manage` 管理中心入口 | 任意一个管理中心权限（`class.view` / 任一 `student.*` / `account.view` / `role.view` / `settings.view`） |
| `/students` 查看名单 | 已登录（基线权限，只读公开） |
| `/students/<id>` 学生详情 | 已登录（基础信息）；本人为学生账号时自动可见点名 / 作业 / 成绩区块；查看其他学生时分别需 `rollcall.view` / `homework.view` / `grades.view`；必点系数与编辑入口 `student.edit` / `student.create` |
| 班级设置 → 学生管理：添加学生 | `student.create` |
| 班级设置 → 学生管理：导入学生（上传/预览/确认/下载模板） | `student.create`；预览中选择「替换已有」还需 `student.edit` |
| 导出学生名单公开列（学号/姓名/分组） | 已登录账号均可 |
| 导出学生名单必点系数/状态列 | `can_access_class()`（班级设置/任一 student.* 权限） |
| 班级设置 → 学生管理：调整必点系数 / 编辑 | `student.edit` |
| 班级设置 → 学生管理：移出 | `student.delete` |
| `/rollcall` 查看页面 | `rollcall.view` |
| `POST /api/rollcall` 执行点名 | `rollcall.use` |
| `/homework` `/homework/<id>` 查看 | `homework.view` |
| `/homework/add` 添加作业、`/homework/<id>/edit` 编辑作业、`/homework/<id>/delete` 删除作业 | `homework.manage`；非本人任教学科还需 `homework.subject.other` |
| 保存提交状态 | `homework.record`；非本人任教学科还需 `homework.subject.other` |
| 作业导出（预警、单作业提交表、多作业提交汇总） | `homework.view`；导出范围跟随当前可见筛选，学生本人导出走 `/my/homework.csv` |
| 作业导入提交情况 | `homework.record`；非本人任教学科还需 `homework.subject.other`；预览/确认沿用相同校验 |
| `/grades` 查看（按科目 / 按考试 / 全科汇总） | `grades.view` |
| 成绩导出（统计表、单任务成绩表） | `grades.view`；导出范围跟随当前可见筛选；锁定大考可导出、草稿不可见 |
| 成绩导入（单任务） | `grades.record`；非本人任教学科还需 `grades.subject.other`；锁定大考禁止导入 |
| 学生本人导出 `/my/homework.csv`、`/my/grades.csv` | 学生账号且已关联在册学生（仅导出本人数据） |
| `/grades/edit` 任务列表与 `/grades/edit/<task_id>` 单任务录入 | `grades.record`；非本人任教学科还需 `grades.subject.other` |
| `/grades/big-exams` 大考管理（新建 / 编辑 / 发布 / 锁定 / 重开 / 删除） | `grades.exam.manage` |
| `/grades/exams` 成绩项设置（普通任务、子项、科目、等级、计分设置） | `grades.manage`；非本人任教学科还需 `grades.subject.other`；科目增删改还需 `grades.subject.other` 或 `grades.exam.manage` |
| `/manage/class` 查看班级设置 / 学生管理 | `class.view` 或任一 `student.*`；`class.view` 显示班级信息与教师管理，学生管理操作按对应 `student.*` 权限 |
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
| `/manage/settings` 查看系统信息 | `settings.view`（页面只读） |
| `/personalize` 个性化 | 已登录（浏览器本地设置，不需要权限） |
| `/account` 我的账号（账号信息、显示姓名、修改密码、登录设备管理） | 已登录（只能操作本人账号与本人会话） |
| `GET /api/class/info` 读取班级信息 | `class.view` |

> 任何页面权限不足都**不整页跳 403**：保留侧边栏，能进入模块时保留模块标签栏，仅在右侧内容区显示「你没有权限查看此页面」（HTTP 状态码仍为 403）。包括没有模块入口权限（如无 `homework.view` 访问 `/homework`、无任何管理中心权限访问 `/manage`）和缺少标签页 / 子页权限（如 `/homework/add` 缺 `homework.manage`、`/grades/edit` 缺 `grades.record`、`/grades/exams` 缺 `grades.manage`）。

作业与成绩页面的标签显示规则：

| 标签 | 显示条件 |
|---|---|
| 作业一览 | `can("homework.view")` |
| 添加作业 | `can("homework.manage")` |
| 成绩统计 | `can("grades.view")` |
| 录入成绩 | `can("grades.record")` |
| 大考管理 | `can("grades.exam.manage")` |
| 成绩项设置 | `can("grades.manage")` |

`homework.subject.other` / `grades.subject.other` 约束**所有写操作**，不只是新增：没有该权限时，新增 / 修改 / 删除、修改科目、录入提交状态或成绩都只能作用于科目等于账号本人任教学科的条目；账号未设置任教学科（科目为空）时不能写入任何科目；有该权限时可操作任意科目。

导出统一遵循「有可见数据才能导出、导出范围等于当前可见筛选范围」：没有任何可见数据的账号不显示导出入口，直接访问导出路由也会被拒绝而不是生成空文件；筛选参数（作业/学生/状态、成绩视图/任务/大考/学生/附加分）会随导出链接传递，导入完成后重定向回原页面并保留筛选。

菜单项显示规则：

| 菜单 | 显示条件 |
|---|---|
| 首页 | 已登录 |
| 学生名单 | 已登录 |
| 随机点名 | `can("rollcall.view")` |
| 作业统计 | `can("homework.view")` |
| 成绩分析 | `can("grades.view")` |
| 设置 → 个性化 | 已登录（所有账号可见） |
| 设置 → 管理中心 | `can_access_class() or can("account.view") or can("role.view") or can("settings.view")` |

管理中心内部 tab 显示规则：

| 子页面 | 显示条件 |
|---|---|
| 班级设置 | `can_access_class()`（`class.view` 或任一 `student.*`） |
| 账号管理 | `can("account.view")` |
| 角色权限 | `can("role.view")` |
| 系统信息 | `can("settings.view")` |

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
| `role.edit` | 修改角色名称 / 说明；系统角色与自定义角色均可，受可管理范围与 `role.edit` 权限限制 |
| `role.delete` | 只能删自定义角色；有账号引用时阻止；目标角色权限需 ⊆ 操作者权限 |
| 系统角色保护 | `admin` / `user` 的权限修改仅超级管理员可操作；名称 / 说明可编辑；不可删除 |
| `super_admin` | 任何非超管不可见、不可改、不可删；权限不可修改（始终全部）；名称 / 说明可由超级管理员修改 |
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
  - 不能给自己或其他角色加上 `grades.record`、`grades.manage`、`account.assign_role`；
  - 看不到、也不能修改管理员角色和超级管理员角色；
  - 列表里只能看到权限不超过它的自定义角色。
- 某个自定义角色有 `account.view` + `account.assign_role` + `homework.view` + `homework.record`：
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
- 角色列表：系统角色与自定义角色合并显示在同一列表，不再按类型筛选；显示角色名称、系统 / 自定义标签、权限数量、账号数量、操作。操作按钮同时按动作权限（`role.edit` / `role.grant` / `role.delete`）与可管理范围显示。
- 新建角色独立子页 `/manage/roles/add`：名称、说明，创建后默认无权限。
- 权限矩阵独立子页 `/manage/roles/<id>/permissions`：按分组展示复选框；勾选依赖自动补齐；取消 view 自动取消依赖它的权限。
- 安全约束在前端隐藏不可操作项，后端再次校验第 6 节规则。
- `/manage/roles`、`/manage/roles/add`、`/manage/roles/<id>/permissions` 都属于管理中心外壳：缺少对应权限时保留侧边栏与可用的 tab 栏，右侧内容区显示「你没有权限查看此页面」；没有任何管理中心权限访问 `/manage` 时同样保留布局，只显示右侧提示，不整页跳 403。

## 8. 实现文件对应

| 文件 | 职责 |
|---|---|
| `schema.sql` | `roles` / `permissions` / `role_permissions` 表 |
| `services/permissions.py` | 权限目录、从数据库读取隐含关系、展开函数、`has_perm`、`require_perm`、`can` |
| `services/auth.py` | 登录、创建账号、角色分配、`before_request` 加载权限 |
| `services/roles.py` | 角色与权限矩阵的增删改查、防提权与防锁死校验 |
| `app.py` | 页面与 API 路由上的 `@require_perm(...)` |
| `schema.sql` | `permission_implications` 隐含关系表 |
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
| `templates/manage/settings.html` | 系统信息（只读） |
| `seed.py` | 首次初始化权限目录、默认隐含关系与默认角色权限 |

## 9. 不能做的事

- 不能把角色判断重新写死成 `if role == "admin"`。
- 不能只在模板隐藏按钮而路由不校验权限。
- 不能允许非超管授予自己没有的权限，或分配比自己权限更高的角色。
- 不能允许删除最后一个启用的超级管理员。
- 不能让每次启动覆盖已经保存的权限配置。
