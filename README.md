# ClassMate 班级助手

## 声明

本项目为仓库创建者的期末作业。

含有大量AI生成代码。

## 功能介绍

ClassMate 是一个面向教师的小型班级管理工具。

技术栈：后端 Flask + SQLite，前端原生 HTML/CSS/JS，不使用前端框架。全部数据保存在本地 `data.db` 文件中，不依赖网络。

### 角色与账号类型

系统把「账号类型」和「角色」分开设计，并采用数据驱动的自定义权限：

| 账号类型 | 说明 |
|---|---|
| 教师 `teacher` | 使用班级管理功能 |
| 学生 `student` | 关联一名在册学生，只能分配普通用户角色，登录后查看本人信息与作业、成绩、点名记录 |

| 角色 | 权限 |
|---|---|
| 超级管理员 `super_admin` | 全部权限（代码直接放行） |
| 管理员 `admin` | 点名、作业、成绩、班级设置等业务权限（不含学生管理、账号、角色、系统配置） |
| 普通用户 `user` | 无额外权限（仅学生名单只读等基线权限，学生账号固定使用该角色） |
| 自定义角色 | 由有权限的账号在角色权限页自行创建并勾选权限 |

- **首次运行**：数据库中没有任何账号时，访问任意页面会自动进入 `/setup`，创建第一个超级管理员账号。
- 账号管理、角色权限、系统设置合并到「管理中心」二级标签页；管理员可按权限委派，并有防提权规则（不能授予自己没有的权限、不能操作权限比自己高的账号）。
- 系统始终保留至少一个可用的超级管理员；登录状态保存在 Flask session 中，密码使用哈希存储。

### 功能模块

#### 首页
- 显示当前账号主体信息（姓名、老师 / 学生、科目、角色）
- 待办事项：连续未交预警、有未交学生的作业、待录入成绩等（按权限计算）
- 学生账号进入个人视图：显示本人学号 / 分组、「我的信息」入口、未交作业、连续未交提醒、加权总评、被点次数、班级排名与本人点名记录

#### 学生名单
- 所有已登录账号可查看的公开只读名单（姓名、学号、分组）
- 分组筛选 + 搜索 + 分页
- 管理入口跳转「管理中心 → 班级设置 → 学生管理」

#### 加权点名
- 按“欠点度”加权抽取：被点次数越少的学生权重越高，避免有人一学期抽不到
- 权重计算：`clamp(1 + 0.5 × (平均被点次数 − 该生被点次数), 0.2, 5) × 必点系数`
- 最近 5 次内点过的学生不参与抽取，防止连着点同一个人
- 页面实时显示候选池、每个人的权重与概率、点名历史

#### 作业统计
- 作业一览按日期 / 状态分组筛选、分页，并显示科目标签；添加作业为独立子页面
- 添加作业默认固定为教师账号的任教学科，拥有「添加其他科目作业」权限时可选择其他科目
- 按学生记录提交状态：已交 / 迟交 / 未交
- 自动统计连续未交次数，列出预警名单
- 预警名单可导出 CSV（带 BOM，Excel 直接打开不乱码）

#### 成绩分析
- 成绩统计一览按科目 / 分组筛选、分页；录入成绩、成绩项设置为独立子页面
- 成绩项显示科目标签；添加成绩项默认固定为教师账号的任教学科，拥有「添加其他科目成绩项」权限时可选择其他科目
- 自定义成绩项与权重（如平时 30% / 期中 30% / 期末 40%），按科目分别提示权重合计
- 未录入的项目自动剔除并重算分母，缺项单独标记
- 计算加权总评、班级排名（并列同名次）、平均分、及格率、优秀率与分数段分布
- 分数段用纯 CSS 横条图展示，不引入图表库

#### 管理中心
- **班级设置**：班级信息（班级名称、学年学期等）+ 学生管理 + 教师管理
- **账号管理**：账号列表、添加、启停、重置密码、调整角色；学生账号关联在册学生并限制为普通用户角色
- **角色权限**：角色列表、自定义角色、权限矩阵
- **系统设置**：系统级配置（站点标题会应用到页面标题）与系统信息
- 每个子页面独立权限；任何页面无权限时都不整页跳转，保留侧边栏与可用标签栏，仅在右侧内容区显示「你没有权限查看此页面」

### 账号与数据说明

- 正式运行使用 `data.db`，首次启动自动建表并初始化权限目录，不会预置任何账号或业务数据。
- 演示数据由可选的 `seed.py --demo` 生成到独立的 `demo.db`，全部为随机假名单，不涉及正式数据。
- 数据库文件不入库，可随时删除后重新初始化。

## 快速开始

### 环境要求

- Python 3.10 及以上（代码保持 Python 3.10 语法与 Flask 2.x / 3.x 通用 API 兼容）
- 运行依赖只有 Flask（见 `requirements.txt`），其余全部使用标准库（`sqlite3`、`csv`、`random` 等）

> Windows 上如果 `python` 是 Microsoft Store 的占位程序，请使用 `py` 或虚拟环境中的 `.venv\Scripts\python.exe`。

### 安装

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 启动

```powershell
python app.py
```

Windows 下也可以直接双击 `scripts\start.bat`。浏览器访问 <http://127.0.0.1:5000>。

首次启动且数据库中没有账号时，访问任意页面都会进入 `/setup` 创建第一个超级管理员账号；创建完成后进入「管理中心 → 班级设置」填写班级信息，再添加学生、教师账号即可正常使用。**正常运行不需要执行任何演示数据脚本。**

### 配置项

| 环境变量 | 说明 | 默认值 |
|---|---|---|
| `CLASSMATE_DB` | 数据库文件路径 | 项目目录下 `data.db` |
| `CLASSMATE_SECRET_KEY` | 会话签名密钥，生产环境必须显式设置 | 开发环境自动生成并写入 `.secret_key` |
| `CLASSMATE_HOST` / `CLASSMATE_PORT` | 监听地址 / 端口 | `127.0.0.1` / `5000` |
| `CLASSMATE_COOKIE_SECURE` | 设为 `1` 时会话 Cookie 仅通过 HTTPS 发送 | 关闭 |
| `CLASSMATE_LOG_LEVEL` | 日志级别 | `INFO` |

也可以直接使用命令行参数覆盖部分配置：

```powershell
python app.py --host 0.0.0.0 --port 8080 --database data.db
```

## 外部访问与部署

### 局域网访问

默认只监听 `127.0.0.1`，因此只有本机能打开。允许同一局域网内的其他设备访问需要两步：

1. 启动时绑定所有网卡：`python app.py --host 0.0.0.0 --port 5000`（或设置环境变量 `CLASSMATE_HOST=0.0.0.0`）；
2. 放行系统防火墙对应端口（Windows 首次监听时通常会弹出防火墙授权提示）；
3. 其他设备通过 `http://<本机局域网 IP>:5000` 访问。

这是入口监听配置与运行环境（防火墙 / 网络）共同决定的，不是代码功能缺失。只建议在可信局域网内直接暴露；对公网提供服务时请按下面的生产部署方式使用 HTTPS 与反向代理。

### 生产部署（WSGI）

项目提供 [wsgi.py](./wsgi.py)（`app = create_app()`），生产环境应使用 WSGI 服务器而不是 Flask 开发服务器，例如：

```powershell
pip install waitress
waitress-serve --listen=0.0.0.0:5000 wsgi:app
```

Linux 下可使用 gunicorn：

```bash
gunicorn -w 2 -b 0.0.0.0:5000 wsgi:app
```

生产环境建议：

- 显式设置 `CLASSMATE_SECRET_KEY`；
- 使用 Nginx / Caddy 等反向代理并启用 HTTPS，同时设置 `CLASSMATE_COOKIE_SECURE=1`；
- 初始化 `/setup` 时使用强密码；
- SQLite 单文件适合单实例、班级规模使用，多进程部署时注意并发写入。

## 演示数据（可选）

需要演示账号和示例数据时，可生成一份独立的演示数据库，不会触碰正式 `data.db`：

```powershell
python seed.py --demo               # 默认生成 demo.db
python app.py --database demo.db    # 使用演示数据库启动
```

Windows 下也可以直接双击 `scripts\start-demo.bat`，每次都会重新生成全新的 `demo.db` 后启动，不会修改 `data.db`。

## 快捷脚本

`scripts/` 下提供三个 Windows 批处理脚本：

| 脚本 | 作用 |
|---|---|
| `scripts\start.bat` | 正常启动，使用 `data.db` |
| `scripts\start-demo.bat` | 每次重新生成 `demo.db` 并启动演示数据 |
| `scripts\reset-data.bat` | 删除 `data.db` 和 `demo.db`（不删除代码、`.secret_key` 与 `backups/`） |

`reset-data.bat` 的防误操作流程：

1. 先将存在的 `data.db` / `demo.db` 复制到 `backups\data-时间戳.db` / `backups\demo-时间戳.db`；
2. 要求手动输入完整大写确认词 `DELETE-ALL-DATA`；
3. 直接回车或输入错误都会取消，不会删除任何数据库文件。

演示账号：

| 用户名 | 密码 | 角色 |
|---|---|---|
| `admin` | `admin123` | 超级管理员 |
| `teacher` | `teacher123` | 管理员 |
| `visitor` | `visitor123` | 普通用户 |

`seed.py` 默认拒绝覆盖已存在的目标数据库，需要覆盖时追加 `--force`；不使用 `--demo` 时不会生成任何数据。

## 开发与测试

```powershell
pip install -r requirements-dev.txt
pytest
ruff check .
```

- `tests/` 下为 pytest 自动化测试，使用临时数据库，不会改动 `data.db` 或 `demo.db`。
- `requirements-dev.txt` 仅额外包含 `pytest` 与 `ruff`，运行依赖仍只有 Flask。

## 安全说明

- 所有写请求（表单与 `/api/*`）都进行 CSRF 校验：模板表单自动携带 `csrf_token`，前端 JS 请求通过 `X-CSRF-Token` 请求头发送。
- 密码使用 werkzeug 哈希存储；session 只保存 `uid`，每次请求从数据库重新读取账号与权限。
- 响应附带 CSP、`X-Content-Type-Options`、`X-Frame-Options`、`Referrer-Policy`，动态响应使用 `Cache-Control: no-store`。
- 所有 SQL 使用参数化查询，`LIKE` 通配符已转义。
- 生产环境请设置独立的 `CLASSMATE_SECRET_KEY` 并启用 HTTPS。

## 重置数据

停止服务后删除 `data.db`，再次启动会自动重建空数据库并进入 `/setup`。

## 文档

- [用户手册](./docs/user-manual.md)
- [功能设计](./docs/features.md)
- [前端页面设计](./docs/frontend-pages.md)
- [设计语言](./docs/design-language.md)
- [权限设计](./docs/permissions.md)
- [API 设计](./docs/api.md)
- [实现交接说明](./docs/handoff.md)

