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
  - 开发依赖放在 `requirements-dev.txt`（`pytest`、`ruff`），不进入运行环境；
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
| `services/permissions.py` | 权限目录常量、隐含关系展开、`has_perm`、`@require_perm`、`can` |
| `services/roles.py` | 角色、权限矩阵的增删改查，防提权与防锁死校验 |
| `services/paging.py` | 分页参数解析、`page_meta`、`LIKE` 通配符转义 |
| `services/students.py` | 学生筛选与分页查询，页面与 API 共用 |
| `services/rollcall.py` | 加权点名算法与点名记录 |
| `services/homework.py` | 作业统计、提交状态保存、连续未交预警 |
| `services/stats.py` | 成绩加权总评、排名、统计与分数段分布 |
| `templates/` | Jinja2 模板；管理中心外壳与子模板、学生详情、账号详情、错误页；`site_title` 由 `services/auth.py` 的 context processor 注入 |
| `static/css/app.css` | 全部样式，迁移 `demo/index.html` 的 CSS 变量与组件规则 |
| `static/js/` | 原生 JS：`pager.js`、`students.js`、`accounts.js`、`account-form.js`（账号类型 / 关联学生 / 角色联动）、`rollcall.js`、`roles.js`，以及管理中心局部刷新脚本 |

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
- 数据表清单与字段见 [features.md](./features.md) 第 10 节；权限相关表完整 SQL 见 [permissions.md](./permissions.md) 第 3 节。
- 不造教师表：教师是 `accounts` 中 `type = 'teacher'` 的账号；学生账号是 `type = 'student'` 且 `student_id` 关联在册学生（非空时唯一）。

## 4. 权限与无权限处理

- 权限键、角色、隐含关系、防提权规则全部按 [permissions.md](./permissions.md)；代码只查权限键，不写死 `role == "admin"`。
- `super_admin` 始终拥有全部权限，不写 `role_permissions`；系统始终保留至少一个启用的超级管理员。
- 每次请求从数据库按 `session["uid"]` 加载账号和权限，不在 session 里缓存角色 / 权限。
- 菜单、按钮按 `can()` 显示只是交互层，后端每个路由必须用 `@require_perm(...)` 校验。
- 页面无权限**不整页跳 403**：保留侧边栏和可用标签栏，只在右侧内容区显示「你没有权限查看此页面」（HTTP 状态码仍为 403）；404 仍使用 `error.html`。
- `/api/*` 无权限返回 403 JSON；未登录返回 401 JSON，不返回登录页 HTML。

## 5. 分页约定

- 协议见 [api.md](./api.md) 第 4 节；页面每页条数与筛选维度见 [features.md](./features.md) 第 9 节。
- 两种承载方式：
  - **JS 局部刷新**：学生名单 `/students`（`/api/students`）、账号管理 `/manage/accounts`（`/api/accounts`）；
  - **服务端分页**：其余列表页，通过 URL 查询参数，整页刷新。
- 分组 chip 改变筛选时重置 `page = 1`；翻页保留当前筛选。
- 服务端分页的 POST 表单必须带隐藏字段：`page` 和当前筛选值，保存后重定向回同筛选同一页。
- JS 分页用递增请求序号丢弃过期响应；搜索输入 300ms 防抖。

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
- 表单 POST 仍然整页重定向（POST→Redirect→GET），局部刷新只优化 tab 切换。
- 请求失败在内容区显示「加载失败」和重试按钮，不整页跳转。

## 7. 已确认的业务规则

### 7.1 加权点名

- 公式：`d_i = 平均被点次数 − 该生被点次数`；`w_i = clamp(1 + 0.5 × d_i, 0.2, 5) × 必点系数`；`p_i = w_i / Σ w_i`。
- 最近 5 次内被点过的学生不参与本轮抽取；候选集为空时逐步缩短窗口，保证有人可抽。
- 每次成功点名写入一条 `call_records`；名单为空返回 400 `BAD_REQUEST`。
- 详细页面与接口见 [features.md](./features.md) 第 7 节、[api.md](./api.md) 5.3 节。

### 7.2 连续未交

- 按作业截止日期倒序（同日期按 `id` 倒序）排列一名学生的提交记录；
- 从最近一次作业开始向前数连续的 `missing`，遇到 `submitted` 或 `late` 停止；
- 没有提交记录视为 `missing`；
- 连续次数 ≥ 2 进入预警名单。

### 7.3 成绩统计

- 加权总评：缺项剔除并重算分母；缺项显示 `—`；总评保留 1 位小数；排名用竞赛排名法（1, 2, 2, 4）。
- 及格率阈值 ≥ 60，优秀率阈值 ≥ 90；分数段 `<60 / 60-69 / 70-79 / 80-89 / 90+`。
- 详细页面规则见 [frontend-pages.md](./frontend-pages.md) 3.9 节。

## 8. 前端细节

- 视觉与 CSS 变量以 [design-language.md](./design-language.md) 和 `demo/index.html` 为准；正式模板不写行内 `<style>`。
- 标签页为下划线样式，下划线与文字等宽、厚度 2px，不用胶囊。
- 窄屏（≤820px）侧边栏收起为左侧抽屉，顶栏显示三横线按钮（内联 SVG `M4 7h16M4 12h16M4 17h16`），点击遮罩 / 导航项 / Esc 关闭。
- 主题为自定义下拉组件（浅色 / 深色 / 跟随系统），持久化键 `classmate-theme`，使用 `matchMedia('(prefers-color-scheme: dark)')`；正式模板在 `<head>` 内先读 localStorage 设置 `data-theme` 避免闪烁。
- 列表用 `textContent` / DOM API 渲染，禁止 `innerHTML` 拼接数据。
- 空状态、加载失败、无权限都必须有明确提示，不留白。
- 写操作 CSRF：模板表单使用 `{{ csrf_field() }}`；前端 `fetch` POST 从 `<meta name="csrf-token">` 读取并放入 `X-CSRF-Token` 请求头；`accounts.js` 动态生成的启停表单也带隐藏 `csrf_token`。
- 首屏主题初始化脚本位于 `static/js/theme-init.js`（由 `base.html` / `simple_base.html` 在 `<head>` 引入），配合 CSP 的 `script-src 'self'`。

## 9. 实现时确定的细节（已落地）

以下内容讨论时没有最终拍板，实现时按下列方式确定：

- 服务端分页查询参数：作业一览 `filter=all|in_progress|closed|missing`；作业明细 `status=submitted|late|missing`；成绩统计 `group`；成绩录入 `exam`；班级设置学生 `s_group`、`s_status`、`s_page`，教师 `t_filter`、`t_page`；角色 `filter`、`page`；其余列表使用 `page`。
- `/api/accounts` 增加可选筛选参数 `type`、`active`、`q`（按用户名搜索），响应返回 `is_self` 与 `counts` 供 chip 显示数量（已同步到 `api.md` 5.2）；账号不再存储显示姓名，学生账号展示关联学生姓名，教师账号展示用户名。
- 导出 CSV：列顺序为学号、姓名、分组、连续未交次数；文件名 `homework-warnings.csv`，带 UTF-8 BOM。
- 权限页「恢复默认」按钮放在角色权限页头部，仅超级管理员且有 `role.grant` 权限时显示。
- `seed.py`：随机种子固定为 `20261220`；40 名学生、5 个分组、3 个成绩项、5 次作业、80 条点名记录；演示账号 `admin / admin123`（超级管理员）、`teacher / teacher123`（管理员）、`visitor / visitor123`（普通用户）。
- `demo/index.html` 仍包含旧导航文案，仅作视觉参考，不是最终结构。
- 额外拆分出的实现文件：`services/accounts.py`（账号与可见范围/防提权操作、学生账号关联校验）、`services/settings.py`（settings 键值与系统信息）、`services/common.py`（时间与 JSON 辅助）；页面片段模板位于 `templates/manage/_*.html`，由 `manage.js` 局部替换。
- 学生账号已开放登录：必须关联在册学生且只能分配 `user` 角色；首页走学生个人视图，`/students/<本人 id>` 自动显示本人点名 / 作业 / 成绩区块；站点标题 `site_title` 通过 context processor 注入全部模板 `<title>`（以及登录 / 初始化 / 错误页品牌文字）。
- 作业与成绩项增加 `subject` 字段；`db.apply_schema()` 通过 `_ensure_column()` 自动为旧数据库补列。添加作业 / 成绩项默认固定为当前账号 `accounts.subject`，分别由 `homework.subject.other` / `grades.subject.other` 允许选择其他科目；账号未设置科目且无对应权限时阻止添加。`/grades` 与 `/grades/edit` 支持 `subject` 筛选，成绩项同科目下重名校验，并改为按科目分别提示权重合计。
