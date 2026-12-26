# 实现交接说明

本文只记录讨论过、但分散在其他文档或尚未写入文档的实现约定，供接手开发时对齐口径。功能、页面、权限、接口分别以 [features.md](./features.md)、[frontend-pages.md](./frontend-pages.md)、[permissions.md](./permissions.md)、[api.md](./api.md)、[design-language.md](./design-language.md) 为准；`demo/index.html` 仅作视觉参考，结构与路由以文档为准。

## 1. 技术约束与环境

- Python 按 3.10 语法写（本地环境可能是 3.14，学校机器是 3.10）：
  - 不用 `sqlite3.connect(autocommit=...)`、`datetime.UTC`、`except*`、嵌套同类引号 f-string 等 3.12+ 特性。
- Flask 只用老版本也有的 API：
  - 统一 `@app.route(..., methods=[...])`，不用 `@app.get` / `@app.post`（Flask 2.0 才有）；
  - 不用 `before_first_request`、`app.json_encoder`（Flask 3 已删除）。
- SQLite 不用旧版本不支持的语法：
  - 不用 `STRICT` 表、`RETURNING`、`ALTER TABLE DROP COLUMN`；
  - UPSERT（`ON CONFLICT ... DO UPDATE`）、窗口函数可以用。
- 运行依赖只有 Flask（`requirements.txt`：`Flask==3.1.3`），其余全部标准库（`sqlite3`、`csv`、`random`）：
  - 密码哈希用 Flask 自带依赖的 `werkzeug.security.generate_password_hash` / `check_password_hash`；
  - 开发检查依赖放在 `requirements-dev.txt`（`ruff`），不进入运行环境；
  - CSRF 与安全响应头由项目自行实现（`services/csrf.py` 与 `app.py` 的 `after_request`），不引入 Flask-WTF。
- 运行方式：开发环境 `python app.py` 使用 Flask 开发服务器；生产部署通过 `wsgi.py` 配合 waitress / gunicorn；局域网访问用 `python app.py --host 0.0.0.0`（或 `CLASSMATE_HOST`）。配置项见 README。
- 正式数据库 `data.db` 首次启动自动建表并进入 `/setup`；`seed.py --demo` 只生成独立的 `demo.db`，不触碰正式数据库。
- Windows 用 `py` 启动器或虚拟环境中的 `python`，避免 Microsoft Store 的 `python` 占位程序。
- 前端不使用框架、CSS 库、图表库、CDN；图表用纯 CSS 横条图。

## 2. 代码结构与文件职责

讨论过的大致分工：

| 文件 / 目录 | 职责 |
|---|---|
| `app.py` | Flask 入口；注册页面路由，调用 `api.init_app(app)`；`before_request` 区分已登录 / 未登录 / 首次配置 |
| `db.py` | 数据库连接：`get_db()` 按请求取连接，`teardown_appcontext` 关闭；`row_factory = sqlite3.Row`；每个连接 `PRAGMA foreign_keys = ON` |
| `schema.sql` | 全部建表语句，`CREATE TABLE IF NOT EXISTS` |
| `seed.py` | 提供 `init_system_data()` 初始化权限目录与系统角色；`--demo` 命令生成独立演示库，默认不修改正式 `data.db` |
| `api.py` | 注册 `/api/students`、`/api/accounts`、`/api/rollcall`，统一 JSON 错误格式 |
| `services/auth.py` | 登录、创建账号、首次配置、`before_request` 加载当前账号与有效权限 |
| `services/permissions.py` | 权限目录常量、从数据库读取隐含关系并展开、`has_perm`、`@require_perm`、`can` |
| `services/roles.py` | 角色、权限矩阵的增删改查，防提权与防锁死校验 |
| `services/paging.py` | 分页参数解析、`page_meta`、`LIKE` 通配符转义 |
| `services/students.py` | 学生筛选与分页查询，页面与 API 共用 |
| `services/rollcall.py` | 随机点名算法与点名记录 |
| `services/homework.py` | 作业统计、作业增删改、提交状态保存（含 `exempt` 无需提交）、连续未交预警（跳过无需提交）与多选筛选 |
| `services/stats.py` | 成绩项字段计算、有效分（分数 + 附加分）、缺考 / 未录入口径、计分公式（自动 / 原始加权 / 归一化、是否计入附加分）、排名、自定义等级统计与分布、多选筛选 |
| `services/permissions.py` | 启动时清理不在权限目录中的旧权限键及其 `role_permissions` / `permission_implications` 引用 |
| `templates/` | Jinja2 模板；新增 `homework_edit.html`、多选筛选片段、成绩项设置 / 等级配置模板；管理中心外壳与子模板、学生详情、账号详情、错误页、个性化页；`site_title` 默认标题与 `class_info` 由 `services/auth.py` 的 context processor 注入 |
| `static/css/app.css` | 全部样式，迁移 `demo/index.html` 的 CSS 变量与组件规则；新增选择对话框、筛选栏、成绩录入单元格（`.score-cell`）样式 |
| `static/js/` | 原生 JS：`pager.js`、`students.js`、`accounts.js`、`account-form.js`（账号类型 / 关联学生 / 角色联动）、`rollcall.js`、`roles.js`、`multiselect.js`（多选选择对话框：「全部」标签页 + 各科目 / 分组标签页、搜索、标签页徽标、全选当前页 / 清空、跨页选择、个性化分页）、`filters.js`（查询参数与多选筛选栏联动）、`grades.js`（成绩单元格缺考联动、成绩项行内编辑与配置）、`row-edit.js`（表格行下方整行展开编辑：切换 / 取消 / Esc 收起并重置、互斥展开）、`scroll-memory.js`（同路径筛选 / 分页与切换作业后恢复滚动位置），以及管理中心局部刷新脚本；`base.html` 统一引入 |

模板、脚本的具体对应关系见 [frontend-pages.md](./frontend-pages.md) 第 4 节。

## 3. 数据库与 SQL 约定

以下规则讨论过并要求遵守：

- 全部 SQL 使用 `?` 占位符，不拼接用户输入（防 SQL 注入）。
- 每个数据库连接执行 `PRAGMA foreign_keys = ON`（SQLite 默认关闭）。
- 设置 `conn.row_factory = sqlite3.Row`；写操作显式 `commit()` 或用 `with conn:`。
- `LEFT JOIN` 后计数用 `COUNT(右表.id)`，不用 `COUNT(*)`（否则没记录的行会算成 1）。
- 搜索使用 `LIKE ? ESCAPE '\'`，并对 `%`、`_`、`\` 转义。
- 日期时间以 TEXT 存 `YYYY-MM-DD HH:MM:SS`；SQLite 的 `'now'` 是 UTC，需要本地时间时用 `'localtime'`。
- 学生删除使用软删除（`active = 0`），保留点名与成绩历史。
- 登录会话改为服务端可撤销：`user_sessions` 表记录 token/账号/设备/浏览器/UA/IP/登录时间/最近活跃/到期时间；Flask session 只保存 `uid` + 随机 `sid`，`auth._before_request` 每次校验会话存在、账号匹配且未过期；服务器启动时 `create_app` 清空 `user_sessions`，所有设备强制重新登录。
- 账号新增 `display_name`（姓名/显示名），与登录账号名 `username` 分离；`shown_name` 优先级：`display_name` > 学生关联姓名 > 用户名。账号管理、添加/编辑资料、我的账号均支持设置；`/api/accounts` 返回 `display_name` 与 `shown_name`。
- 我的账号：`/account`（左下角用户卡片进入）、`/account/profile`、`/account/password`、`/account/sessions/<id>/logout`、`/account/sessions/logout-all`；设备列表显示当前设备标记、IP、时间、到期时间，支持逐设备退出与退出所有设备（含当前）。
- 登录页支持自动退出时间：默认「永久（直到手动退出或服务器重启）」，可选「自定义时长」（数值 + 分钟/小时/天），服务端固定时长到期失效；账号密码修改/管理员重置密码/停用账号均会撤销相关会话。
- 所有设置新密码的表单都要求确认密码：初始化管理员、添加账号（`confirm_password`）、管理员重置密码（`confirm_password`）、我的账号修改密码（当前密码 + 新密码 + 确认新密码）。
- 学生导入/导出（无新增依赖，标准库 `csv`）：`services/students.py` 新增 `prepare_student_import`（解析 CSV、表头别名、逐行校验、文件内重复与数据库重复识别）、`import_students`（按 `skip` / `replace` 处理重复，`replace` 更新并恢复已移出学生；按 `skip` / `cancel` 处理错误行）、`list_students_for_export`；路由 `/manage/class/students/import*`（`student.create`，替换需 `student.edit`）、`/students/export.csv`（公开列任意登录可导出，`weight_mult`/`status` 需 `can_access_class`；支持 `columns` 选择与 `s_group`/`group`/`s_status`/`q` 筛选；UTF-8 BOM 浏览器下载）。模板 `templates/manage/student_import.html` + `_student_import_content.html`，学生管理卡片新增导入/导出入口，公开学生名单页新增导出链接。
- 数据表清单与字段见 [features.md](./features.md) 第 10 节；权限相关表完整 SQL 见 [permissions.md](./permissions.md) 第 3 节。
- 不造教师表：教师是 `accounts` 中 `type = 'teacher'` 的账号；学生账号是 `type = 'student'` 且 `student_id` 关联在册学生（非空时唯一）。

## 4. 权限与无权限处理

- 权限键、角色、隐含关系、防提权规则全部按 [permissions.md](./permissions.md)；代码只查权限键，不写死 `role == "admin"`。
- `super_admin` 始终拥有全部权限，不写 `role_permissions`；系统始终保留至少一个启用的超级管理员。
- 权限键为 `homework.view / homework.manage / homework.record / homework.subject.other` 与 `grades.view / grades.manage / grades.record / grades.exam.manage / grades.subject.other`；导出权限已并入 `homework.view` / `grades.view`，旧键 `homework.create` / `homework.edit` / `homework.export` / `grades.exam.create` / `grades.edit` 在启动时自动从 `permissions`、`role_permissions`、`permission_implications` 中清理，不覆盖其他有效配置。系统 `admin` 默认角色为 12 项权限。
- `homework.subject.other` / `grades.subject.other` 对所有写操作生效：无该权限时只能写科目等于账号 `accounts.subject` 的条目；账号科目为空且无该权限时不能写入；有该权限时可操作任意科目。前端隐藏 / 禁用按钮，后端统一校验。
- 每次请求从数据库按 `session["uid"]` 加载账号和权限，不在 session 里缓存角色 / 权限。
- 菜单、按钮按 `can()` 显示只是交互层，后端每个路由必须用 `@require_perm(...)` 校验。
- 页面无权限**不整页跳 403**：保留侧边栏和可用标签栏，只在右侧内容区显示「你没有权限查看此页面」（HTTP 状态码仍为 403）；404 仍使用 `error.html`。
- `/api/*` 无权限返回 403 JSON；未登录返回 401 JSON，不返回登录页 HTML。

## 5. 分页约定

- 协议见 [api.md](./api.md) 第 4 节；每页条数统一由「个性化」设置（1–100，默认 10），服务端读取 cookie `classmate_page_size`，API 同时接受 `page_size` 查询参数。
- 两种承载方式：
  - **JS 局部刷新**：学生名单 `/students`（`/api/students`）、账号管理 `/manage/accounts`（`/api/accounts`）；
  - **服务端分页**：其余列表页，通过 URL 查询参数，整页刷新。
- 分组 chip 改变筛选时重置 `page = 1`；翻页保留当前筛选。
- 服务端分页的 POST 表单必须带隐藏字段：`page` 和当前筛选值，保存后重定向回同筛选同一页。
- JS 分页用递增请求序号丢弃过期响应；搜索输入 300ms 防抖。
- 筛选、分页与作业明细切换作业后保持当前滚动位置：`scroll-memory.js` 在导航前用 `sessionStorage` 记录滚动位置，加载后仅在目标为同一路径（或切换作业 `force`）时恢复并夹紧到最大可滚动距离；跨页面跳转不恢复（仍回到顶部）；当前页 / 相同 URL 的点击直接忽略不重载。管理中心内容区的筛选 chips 与分页链接由 `manage.js` 走 `X-Partial` 局部刷新并保持滚动位置。

## 6. 管理中心局部刷新（方案 B）

讨论确定的做法：

- 仍保留 `/manage/class`、`/manage/accounts`、`/manage/roles`、`/manage/settings` 独立路由；直接访问、刷新、禁用 JS 时走普通整页渲染。
- tab 链接保留正常 `href`，JS 拦截点击：
  1. 顶部显示细进度条（纯 CSS/JS 画的假进度条）；
  2. `fetch(url, { headers: { "X-Partial": "1" } })`；
  3. 后端检测到 `X-Partial` 只返回内容区 HTML 片段，否则返回完整页面；
  4. 替换 `#manage-content`，更新 tab 高亮；
  5. `history.pushState` 更新地址栏；
  6. 请求结束进度条走完消失。
- 监听 `popstate`，浏览器后退 / 前进时按当前 URL 重新 fetch 片段。
- 无权限 tab 的局部响应返回内联 403 片段（附带简要说明），外壳和 tab 栏不动。
- 连续点击用请求序号丢弃过期响应；`pushState` 只在点击时调用，避免和 `popstate` 互相触发。
- 登录失效 / 401 时不要将登录页 HTML 塞进内容区；跳转 `/login`（可实现为局部请求返回 401 由前端整页跳转）。
- 内容区里的筛选 chips（`#manage-content .chips a.chip[href]`）与分页链接（`#manage-content .pager a[href]`）也由 `manage.js` 拦截并走 `X-Partial` 局部加载，替换 `#manage-content` 后恢复滚动位置；当前已选筛选（URL 相同）直接忽略不重新请求。
- 学生管理 / 角色权限 / 成绩项设置的表格编辑改为「行下方整行展开」：操作列按钮带 `data-row-edit-toggle` 与 `data-row-edit-target` 指向隐藏的 `<tr class="row-edit-row" id="...">`（`td colspan` 包含带 `.form-row` 标签 + placeholder 的表单）；`row-edit.js` 负责互斥展开、按钮文案切换、取消 / Esc 收起并 `form.reset()`。手机上 `.row-edit-form` 使用 `position: sticky; left: 0; width: min(100%, calc(100vw - 76px))`，在横向滚动表格中保持可见。
- 表单 POST 仍然整页重定向（POST→Redirect→GET），局部刷新只优化 tab 切换与内容区筛选 / 分页。
- 请求失败在内容区显示「加载失败」和重试按钮，不整页跳转。

## 7. 已确认的业务规则

### 7.1 随机点名

- 公式：`d_i = 在册学生平均被点次数 − 该生被点次数`；`w_i = clamp(1 + 0.5 × d_i, 0.2, 5) × 必点系数`；`p_i = w_i / Σ w_i`。
- 最近 5 条在册学生点名记录中出现过的学生不参与本轮抽取；候选集为空时逐步缩短窗口，保证有人可抽；平均被点次数只统计在册学生。
- 抽取后先写入 `call_records`，再重新计算候选池、平均被点次数与抽中学生状态并返回，避免前端显示抽取前的旧数据。
- 每次成功点名写入一条 `call_records`；名单为空返回 400 `BAD_REQUEST`。
- 详细页面与接口见 [features.md](./features.md) 第 7 节、[api.md](./api.md) 5.3 节。

### 7.2 连续未交

- 提交状态包括 `submitted` / `late` / `missing` / `exempt`；`exempt`（无需提交）不计入未交人数，也不参与连续未交统计（跳过，不打断也不计数）。
- 按作业截止日期倒序（同日期按 `id` 倒序）排列一名学生的提交记录；
- 从最近一次作业开始向前数连续的 `missing`，遇到 `submitted` 或 `late` 停止，遇到 `exempt` 跳过继续向前；
- 没有提交记录视为 `missing`；
- 连续次数 ≥ 2 进入预警名单。

### 7.3 成绩统计（重构后）

- 数据模型：`subjects`（科目）、`exams`（大考，含 draft / published / locked 状态）、`exam_subjects`（大考科目范围与每科权重 / 分数范围）、`grade_items`（成绩任务与子项，普通任务 `exam_id NULL` + 自由 `tag`，大考任务关联 `exam_id`）、`grade_entries`（任务状态与得分，状态 normal / absent / not_applicable / unset）、`grade_subentries`（子项得分）、`grade_levels`（`subject_id NULL` 为全局默认，非空为按科覆盖）。
- 单科总评：先检查该科计入总评的任务权重合计是否为 100%；未满 100% 不生成正式总评/等级/排名。单任务得分 = 子项求和（若有子项）或原始分；有效分 = 得分 + 附加分（计入附加分时）；折算百分制 `有效分 / max_score × 100` 后按权重加权，权重分母按参与项重算（缺考按 0 分参与；未录入、不适用不参与）。
- 考试视图：大考任务分别归属各科；大考总分只在各科均可比较时给出，按各科百分制得分等权平均；缺考计 0，不适用跳过，未录入使总分不可用。
- 全科汇总：只有权重合计为 100% 的科目参与；各科单科总评（百分制）等权合成；某科缺总评时标记「缺 N 科」且不参与全科排名。
- 自定义等级：全局默认（默认 优秀 ≥ 90、良好 ≥ 80、及格 ≥ 60、不及格 < 60）+ 科目覆盖；按最高分降序匹配第一个 `总评 ≥ min_score` 的等级。
- 总评保留 1 位小数；排名用竞赛排名法（1, 2, 2, 4）；概览/分布按自定义等级动态生成。
- 详细页面规则见 [frontend-pages.md](./frontend-pages.md) 3.9~3.14 节；接口见 [api.md](./api.md) 9.1。

## 8. 前端细节

- 视觉与 CSS 变量以 [design-language.md](./design-language.md) 和 `demo/index.html` 为准；正式模板不写行内 `<style>`。
- 标签页为下划线样式，下划线与文字等宽、厚度 2px，不用胶囊。
- 窄屏（≤820px）侧边栏收起为左侧抽屉，顶栏显示三横线按钮（内联 SVG `M4 7h16M4 12h16M4 17h16`），点击遮罩 / 导航项 / Esc 关闭。
- 主题为自定义下拉组件（浅色 / 深色 / 跟随系统），默认模式为 `system`，持久化键 `classmate-theme`，使用 `matchMedia('(prefers-color-scheme: dark)')`；正式模板在 `<head>` 内先读 localStorage 并按系统偏好设置 `data-theme` 避免闪烁。
- 列表用 `textContent` / DOM API 渲染，禁止 `innerHTML` 拼接数据。
- 空状态、加载失败、无权限都必须有明确提示，不留白。
- 写操作 CSRF：模板表单使用 `{{ csrf_field() }}`；前端 `fetch` POST 从 `<meta name="csrf-token">` 读取并放入 `X-CSRF-Token` 请求头；`accounts.js` 动态生成的启停表单也带隐藏 `csrf_token`。
- 首屏主题初始化脚本位于 `static/js/theme-init.js`（由 `base.html` / `simple_base.html` 在 `<head>` 引入），配合 CSP 的 `script-src 'self'`。

## 9. 实现时确定的细节（已落地）

以下内容讨论时没有最终拍板，实现时按下列方式确定：

- 服务端分页查询参数：作业一览使用多选作业 / 学生参数与多选状态（进行中 / 已截止 / 有未交，对应 `in_progress` / `closed` / `missing`）；作业明细使用多选学生参数与多选状态（`submitted` / `late` / `missing` / `exempt`），并通过作业选择器切换 `/homework/<id>`；成绩统计 `/grades` 查询参数 `exams`、`students`、`mode`（`auto|raw|normalized`）、`bonus`（`1|0`）；成绩录入 `/grades/edit` 查询参数 `exams`、`students`；班级设置学生 `s_group`、`s_status`、`s_page`，教师 `t_filter`、`t_page`；角色 `filter`、`page`；其余列表使用 `page`。多选参数缺省表示默认全选，显式空值表示不选任何项；应用筛选重置到第 1 页。
- 新增 / 变更路由：`GET/POST /homework/<id>/edit`、`POST /homework/<id>/delete`（`homework.manage`，确认并级联删除提交记录）；`POST /grades/exams/<id>/edit`、`POST /grades/exams/<id>/delete`、`POST /grades/config`、`POST /grades/levels/add`、`POST /grades/levels/<id>/edit`、`POST /grades/levels/<id>/delete`（`grades.manage`）；录入成绩保存提交 `score_*`、`bonus_*`、`absent_*` 字段。
- 数据升级：`db.apply_schema()` 自动扩展 `submissions.status` 检查以包含 `exempt`，为 `exams` 补 `min_score`（默认 0）/ `max_score`（默认 100）/ `bonus_max`（默认 0），为 `scores` 补 `bonus`（默认 0）/ `absent`（默认 0），新建 `grade_levels` 表并写入默认等级；不提供生产迁移脚本，开发数据库启动自动升级。
- `/api/accounts` 增加可选筛选参数 `type`、`active`、`q`（按用户名搜索），响应返回 `is_self` 与 `counts` 供 chip 显示数量（已同步到 `api.md` 5.2）；账号不再存储显示姓名，学生账号展示关联学生姓名，教师账号展示用户名。
- 导出 CSV：列顺序为学号、姓名、分组、连续未交次数；文件名 `homework-warnings.csv`，带 UTF-8 BOM。
- 权限页「恢复默认」按钮放在角色权限页头部，仅超级管理员且有 `role.grant` 权限时显示。
- `seed.py`：随机种子固定为 `20261220`；40 名学生（`25001–25040` 固定假名单，与 `demo/csv/students-import.csv` 一致）、5 个分组、3 个成绩项、5 次作业、80 条点名记录；演示账号 `admin / admin123`（超级管理员）、`teacher / teacher123`（管理员）、`visitor / visitor123`（普通用户）。
- `demo/index.html` 仍包含旧导航文案，仅作视觉参考，不是最终结构。
- 额外拆分出的实现文件：`services/accounts.py`（账号与可见范围/防提权操作、学生账号关联校验）、`services/settings.py`（settings 键值与系统信息）、`services/common.py`（时间与 JSON 辅助）；页面片段模板位于 `templates/manage/_*.html`，由 `manage.js` 局部替换。
- 学生账号已开放登录：必须关联在册学生且只能分配 `user` 角色；首页走学生个人视图，`/students/<本人 id>` 自动显示本人点名 / 作业 / 成绩区块；后端默认站点标题常量为 `ClassMate 班级助手`，浏览器标签页标题与每页条数由前端 `localStorage`（`classmate-site-title` / `classmate-page-size`）通过 `static/js/personalize-init.js` 应用；班级信息四项通过 context processor 注入 `class_info`，用于首页副标题/备注、标题和作业预警 CSV 导出。
- 作业与成绩项增加 `subject` 字段；`db.apply_schema()` 通过 `_ensure_column()` 自动为旧数据库补列。新增 / 编辑作业与成绩项默认固定为当前账号 `accounts.subject`，分别由 `homework.subject.other` / `grades.subject.other` 允许操作其他科目；该限制覆盖所有写操作（含修改科目、删除、录入提交状态 / 成绩），账号未设置科目且无对应权限时不能写入。成绩项同科目下重名校验，并改为按科目分别提示权重合计。
- 成绩页筛选已改为多选成绩项 / 学生（`exams`、`students` 查询参数），不再使用 `subject` / `group` / `exam` 单选筛选；作业与成绩页面共用 `multiselect.js` + `filters.js`，对话框分页读取个性化每页条数，取消丢弃修改、跨页保留选择；选择对话框标签页最前为「全部」（列出全部项目并可搜索），筛选栏本身仍不提供「全部」按钮。
- 清理已移除的旧权限键（`homework.create` / `homework.edit` / `grades.exam.create` / `grades.edit`）在权限初始化流程中执行，同时删除其在 `role_permissions` 与 `permission_implications` 中的记录；之后仍按既有规则只补齐缺失项、不重写有效配置。

## 10. 成绩模块结构重构（已落地）

- 新增 `services/gradebook.py`（取代旧 `services/stats.py`）集中处理科目、大考、任务/子项、任务式录入、等级、单科/考试/全科统计。
- `db.apply_schema()` 自动迁移旧库：将旧 `exams` 重命名为 `exams_legacy`、`scores` 重命名为 `scores_legacy`，创建新表后把旧成绩项导入 `grade_items`（`exam_id NULL`）、旧成绩导入 `grade_entries`（`absent=1` → `absent`，其余有分数 → `normal`，空分数跳过/未录入），旧等级迁移为全局默认等级（`subject_id NULL`）；科目从旧成绩项与教师账号科目自动补齐。
- 大考任务由 `exams` + `exam_subjects` 管理，创建时为每科自动生成同名顶层 `grade_items`；发布后教师可见可录入，锁定只读，管理员可重开或删除（级联删除任务与成绩）。`grades.exam.manage` 为新增权限，默认授予系统 `admin` 角色并隐含 `grades.view`。
- 路由：`grades_routes.py` 注册 `/grades`（三种视图）、`/grades/edit`（任务列表）、`/grades/edit/<task_id>`（单任务录入）、`/grades/big-exams*`（大考管理）、`/grades/exams`（成绩项/子项/科目/等级/计分设置）；旧 `/grades/exams/<id>/edit|delete` 与平铺录入已下线。
- 多选筛选：`multiselect.js` 支持条目带 `tabs` 数组，`/grades?view=exam` 的大考筛选弹窗按科目分组时，跨科大考会出现在其覆盖的每个科目页签下（并保留「全部」页签与搜索）；成绩统计按科目视图使用任务多选（`tasks`），按考试视图使用大考多选（`exams`），全科汇总/各视图均支持学生多选（`students`）。
- 演示数据：`seed.py` 生成科目（信息技术 / 数学 / 语文）、已发布大考「期中考试」（信息技术 / 语文）以及配套普通任务（权重按科目合计 100%）；旧演示账号与作业、点名数据保留。
- 未提供生产迁移脚本；应用启动时自动迁移旧库。`demo.db` 未修改，验证使用临时数据库副本。

## 11. 作业与成绩导入导出（已落地）

- 公共辅助：新增 `services/csv_io.py`（`read_csv_upload` 编码自动识别、`csv_text` / `csv_response` 带 UTF-8 BOM，沿用标准库 `csv`，无新依赖）；`services/common.py` 新增 `url_with_params`，保留显式空筛选参数（如 `students=`）并兼容路径参数（`assignment_id` / `task_id`）。
- 权限：移除 `homework.export`；作业所有导出使用 `homework.view`，成绩所有导出使用 `grades.view`；导出范围严格跟随当前可见筛选（作业/学生/状态、成绩视图/任务/大考/学生/附加分），不跟随分页；当前筛选无可见数据时模板不显示导出入口，路由重定向并 flash 提示，不生成空文件。
- 学生本人导出：`GET /my/homework.csv`、`GET /my/grades.csv` 仅允许 `type='student'` 且关联在册学生的账号访问，只查 `g.account["student_id"]` 对应数据；非学生账号返回 403；无数据时重定向提示；首页快捷链接与学生详情顶栏仅在对应数据非空时显示入口。
- 作业服务：`services/homework.py` 新增 `list_assignment_export_rows`、`matrix_export_data`、`student_homework_export_rows`、`prepare_submission_import`、`import_submission_statuses`；状态支持中文/英文别名，留空保持原状态，未知学号/已移出/姓名不符/文件内重复/非法状态为错误行；预览统计变更/无变化/错误与 `existing_count`；确认支持 `overwrite` / `skip` / `cancel` 与错误行 `skip` / `cancel`。
- 作业路由：`/homework/<id>/export.csv`（单作业提交表，随 `students` / `statuses` 筛选）、`/homework/export-matrix.csv`（学生 × 当前筛选作业汇总）、`/homework/<id>/import`、`/import/preview`、`/import/confirm`（导入需 `homework.record`，非本人任教学科需 `homework.subject.other`；确认后重定向详情并保留筛选）；原 `/homework/export.csv` 预警导出保留，权限改为 `homework.view`。
- 成绩服务：`services/gradebook.py` 新增 `get_task_export_data`、`prepare_grade_import`、`import_grade_entries`、`student_grade_export_data`；单任务导出列为基础三列 + `分数` 或 `子项:<名称>` + `合计` + `附加分`（未录入行状态留空，便于填分）；导入支持状态别名/留空推断、子项完整性、附加分上限与数值范围校验；锁定大考禁止导入。
- 成绩路由：`/grades/edit/<task_id>/export.csv`（`grades.view`，锁定可导出、草稿 404）、`/grades/edit/<task_id>/import*`（`grades.record`，非本人任教学科需 `grades.subject.other`，锁定重定向并提示）、`/grades/export.csv`（`grades.view`，按当前 `view/subject/tasks/exams/students/bonus` 导出当前统计视图，按考试/全科为扁平汇总列）。
- 模板：新增 `templates/homework_import.html`、`templates/grades_import.html`（上传→预览→确认，摘要、明细、已有处理/错误行处理、筛选隐藏字段）；作业一览/详情、成绩统计/单任务录入、学生详情增加导出/导入入口。沿用 `student_import` 的表格与表单样式，不写行内样式表。
- 验证：临时数据库副本覆盖单作业/预警/汇总导出、作业导入预览与确认、错误行取消/忽略、已有跳过、成绩普通与子项导入、锁定大考阻止导入、三种统计视图导出、学生本人导出与无数据拒绝、权限清理；路由测试与浏览器验证均使用独立临时数据库副本。