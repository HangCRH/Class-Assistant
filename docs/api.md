# API 设计

ClassMate 班级助手的 JSON 接口约定。所有接口位于 `/api/` 下，仅用于页面局部刷新，不替代表单 POST 路由。

## 1. 通用约定

| 项 | 约定 |
|---|---|
| 协议 | HTTP，同源调用，不开放跨域（不配置 CORS） |
| 数据格式 | 请求与响应均为 JSON，UTF-8 |
| 认证方式 | Flask session Cookie（与页面登录共用同一套会话） |
| CSRF | 写请求需在请求头携带 `X-CSRF-Token`（值取自页面 `<meta name="csrf-token">`）；缺失或错误返回 400 `BAD_REQUEST` |
| 路径前缀 | `/api/` |
| 写操作 | 只有 `POST /api/rollcall` 一个；其余写操作走页面表单 POST |
| 缓存 | 响应带 `Cache-Control: no-store`，避免退出登录后浏览器缓存旧数据 |

## 2. 响应格式

### 成功

```json
{
  "ok": true,
  "data": { }
}
```

### 失败

```json
{
  "ok": false,
  "error": {
    "code": "FORBIDDEN",
    "message": "没有权限访问该接口"
  }
}
```

- `ok` 永远存在，前端先看 `ok`，再看 `data` 或 `error`。
- `error.code` 给程序判断，`error.message` 给用户看（中文）。
- HTTP 状态码必须与 `code` 对应，不能出现「返回 200 但 ok=false」。

### 状态码

| HTTP | code | 含义 |
|---|---|---|
| 200 | — | 成功 |
| 400 | `BAD_REQUEST` | 请求参数、CSRF 校验或业务前提不满足（如名单为空） |
| 401 | `UNAUTHORIZED` | 未登录或登录已失效 |
| 403 | `FORBIDDEN` | 已登录但缺少接口所需权限 |
| 404 | `NOT_FOUND` | 接口不存在 |
| 405 | `METHOD_NOT_ALLOWED` | 请求方法不对 |
| 500 | `INTERNAL_ERROR` | 服务器内部错误（不把堆栈返回给前端） |

### 与页面路由的差别

| 场景 | 页面路由（HTML） | API 路由（JSON） |
|---|---|---|
| 未登录 | 302 跳 `/login` | 401 + JSON |
| 权限不足 | 403 保留布局，在右侧内容区显示提示 | 403 + JSON |
| 校验失败 | flash 提示并重定向 | 400 + JSON |

> 如果 API 未登录时也返回 302，前端 `fetch` 拿到的是登录页 HTML，`res.json()` 会直接抛异常。

## 3. 认证与权限

- 复用 `before_request` 统一拦截：
  - 路径以 `/api/` 开头：未登录返回 401 JSON；`accounts` 表为空时返回 401 JSON（提示先初始化）。
  - 其他路径：维持原来的跳转 `/setup` / `/login`。
- 权限模型采用数据驱动的自定义角色与细粒度权限，详见 [permissions.md](./permissions.md)。
- 接口使用统一权限装饰器 `@require_perm(key, api=True)`，缺少权限时返回 403 JSON：

| 接口 | 所需权限 | 说明 |
|---|---|---|
| `GET /api/students` | 已登录（基线只读权限） | 学生名单公开只读 |
| `POST /api/rollcall` | `rollcall.use` | 执行点名并写入记录 |
| `GET /api/accounts` | `account.view` | 非超管只返回可管理范围（角色权限不超过自己）的账号，且不含超级管理员账号 |

- 权限来源：每次请求从数据库按 `session["uid"]` 查询当前账号及其角色，再加载 `role_permissions` 并展开隐含权限；不信任 session 里缓存的角色或权限。
- `super_admin` 角色代码直接拥有全部权限，不受 `role_permissions` 限制。
- 每个接口除权限键外，仍需执行防提权与防锁死校验，例如非超管不能分配自己不具备的角色、不能操作权限比自己高的账号。

## 4. 分页协议

### 请求参数

| 参数 | 类型 | 默认 | 规则 |
|---|---|---|---|
| `page` | 整数 | `1` | 非数字或 `< 1` 一律按 `1` 处理 |
| `page_size` | 整数 | `10` | 接受 1–100 的整数；缺省时依次使用 cookie `classmate_page_size`、默认值 10；越界或非数字回退默认值 |

**参数非法不返回 400，直接回退默认值**，保证用户手改 URL 时仍能看到正常页面。个人「个性化」设置的每页条数保存在浏览器 `localStorage`，并由 `static/js/personalize-init.js` 同步到 cookie `classmate_page_size`，服务端分页读取该 cookie。

### 响应元数据

```json
{
  "ok": true,
  "data": {
    "items": [],
    "page": 1,
    "page_size": 10,
    "total": 40,
    "pages": 4
  }
}
```

| 字段 | 说明 |
|---|---|
| `items` | 当前页数据 |
| `page` | **服务端修正后的实际页码** |
| `page_size` | 实际每页条数 |
| `total` | 满足筛选条件的总条数 |
| `pages` | 总页数，最小为 1（无数据时为 1） |

越界处理：请求页超过总页数时，返回最后一页的数据，且 `page` 返回最后一页页码，避免出现空白页。

### 后端计算规则

- `pages = max(1, ceil(total / page_size))`
- `page = min(max(page, 1), pages)`
- `offset = (page - 1) * page_size`
- `LIMIT ? OFFSET ?` 的排序必须带唯一键兜底（如 `ORDER BY student_no ASC, id ASC`），否则翻页可能出现重复或漏行。
- 计数查询与列表查询必须使用同一组 `WHERE` 条件和参数；计数只查主表，不 JOIN 明细表。

## 5. 接口明细

### 5.1 学生列表

```
GET /api/students
```

**权限**：已登录账号（学生名单为基线只读权限，不需要额外权限键）。其中 `weight_mult` 仅在当前账号拥有 `class.view` 或任一 `student.*` 权限时返回，其他账号响应不包含该字段。

**查询参数**

| 参数 | 类型 | 说明 |
|---|---|---|
| `page` | int | 页码，默认 1 |
| `page_size` | int | 每页条数，默认 10，允许 1–100 的整数 |
| `q` | string | 按学号或姓名模糊搜索，`strip()` 后最长 50 字符 |
| `group` | string | 按分组精确匹配，空串表示全部 |

**响应示例**

```json
{
  "ok": true,
  "data": {
    "items": [
      {
        "id": 1,
        "student_no": "24001",
        "name": "张三",
        "group_name": "第一组",
        "weight_mult": 1.0,
        "call_times": 3
      }
    ],
    "page": 1,
    "page_size": 10,
    "total": 40,
    "pages": 4
  }
}
```

**字段说明**

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | int | 学生主键 |
| `student_no` | string | 学号 |
| `name` | string | 姓名 |
| `group_name` | string | 分组，可能为空串 |
| `weight_mult` | float | 必点系数；仅拥有 `class.view` 或任一 `student.*` 权限时返回，否则不包含该字段 |
| `call_times` | int | 累计被点次数，没被点过为 0 |

**当前用途**

| 场景 | 用法 |
|---|---|
| 学生名单页搜索 | 输入关键字 `q` 按学号或姓名模糊查询，防抖后请求 |
| 学生名单页分组筛选 | `group=第一组` 精确筛选，切换后重置到第 1 页 |
| 学生名单页翻页 | `page` / `page_size` 控制每页条数（默认 10，可由个性化设置 1–100） |
| 空状态与错误处理 | 无结果返回 `items: []`，前端显示「没有找到匹配的学生」 |

**可能用途**

| 场景 | 说明 |
|---|---|
| 点名页候选池展示 | 用同一份名单数据渲染点名页候选学生 |
| 班牌 / 大屏只读展示 | 电子班牌场景下分页轮播显示名单，不需要操作权限 |
| 导入前查重 | 批量导入学生前按 `q` 逐个检查学号是否已存在 |
| 导出名单 | 导出 CSV 前按 `page_size=50` 逐页拉取全部数据 |
| 搜索联想 | 输入时用 `q` 返回匹配学生姓名 / 学号 |
| 分组人数统计 | 按分组筛选后读取 `total` 得到各组人数 |
| 测试与检查 | 调接口快速确认数据是否正确写入 |

**注意事项**

- 只返回 `active = 1` 的学生。
- `weight_mult` 属于管理字段：无 `class.view` 且无任一 `student.*` 权限的账号不会收到该字段。
- `call_times` 用 `COUNT(c.id)` 统计，不能用 `COUNT(*)`（LEFT JOIN 会把没点过的学生算成 1）。
- `q` 搜索使用 `LIKE ? ESCAPE '\'`，并转义 `%`、`_`、`\`。
- 每页条数限制在 1–100，服务端会校验并回退默认值，防止一次请求拉全表。

---

### 5.2 账号列表

```
GET /api/accounts
```

**权限**：`account.view`；非超管只返回可管理范围（目标角色有效权限是自己权限子集）的账号，不返回超级管理员账号；超级管理员返回全部账号。

**查询参数**：`page`、`page_size`（规则同上，每页默认 10）；可选筛选参数 `type`（`teacher` / `student`）、`active`（`1` / `0`）、`q`（按用户名模糊搜索）

**响应示例**

```json
{
  "ok": true,
  "data": {
    "items": [
      {
        "id": 2,
        "username": "admin",
        "type": "teacher",
        "role_id": 2,
        "role_name": "管理员",
        "role_code": "admin",
        "active": 1,
        "created_at": "2026-12-13 10:00:00",
        "is_self": false
      }
    ],
    "page": 1,
    "page_size": 10,
    "total": 3,
    "pages": 1,
    "counts": {
      "all": 3,
      "teacher": 3,
      "student": 0,
      "active": 3,
      "inactive": 0
    }
  }
}
```

`counts` 供账号管理页的筛选 chip 显示数量，按当前关键字和账号可见范围统计，不受 `type` / `active` 筛选影响。

**字段说明**

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | int | 账号主键 |
| `username` | string | 用户名（账号名） |
| `type` | string | 账号类型：`teacher` / `student` |
| `role_id` | int | 角色主键，关联 `roles.id` |
| `role_name` | string | 角色显示名称，自定义角色同样返回此字段 |
| `role_code` | string | 角色程序标识（`super_admin` / `admin` / `user` 或自动生成的 `custom_x`） |
| `active` | int | 1 启用，0 停用 |
| `created_at` | string | 创建时间 |
| `is_self` | bool | 是否是当前登录账号 |

**当前用途**

| 场景 | 用法 |
|---|---|
| 账号管理页翻页 | `page` / `page_size` 控制每页账号数（默认 10，可由个性化设置 1–100） |
| 展示角色名称 | 用 `role_name` 显示中文角色，而非 `role_code` |

**可能用途**

| 场景 | 说明 |
|---|---|
| 账号审计 | 查看所有可见账号的类型、角色、启用状态 |
| 分配角色前预览 | 修改账号角色时展示当前账号列表 |
| 账号统计 | 读取 `total` 得到当前可见账号总数 |
| 导出账号清单 | 导出用户名、类型、角色、状态（不含密码哈希） |
| 停用前确认 | 校验最后一个启用超管保护规则前检查账号列表 |

**安全要求**

- 显式列出返回字段，**绝对不能返回 `password_hash`**。
- 不返回 `student_id` 字段；账号列表目前不需要展示关联学生，需要时再扩展返回。
- 列表范围按第 6 节防提权规则过滤，不能把权限更高的账号暴露给非超管。
- 非超管看到的 `total` 是可见范围的数量，不是系统账号总数。

---

### 5.3 随机点名

```
POST /api/rollcall
```

**权限**：`rollcall.use`（该权限隐含 `rollcall.view`；超级管理员自动拥有）

**请求体**：无（空请求体即可，不需要 JSON）

**处理逻辑**

1. 调用随机点名算法，计算在册学生候选池、权重、概率并抽取一名学生
2. 把抽中结果写入 `call_records`
3. 写入后重新计算候选池、平均被点次数、抽中学生状态，并返回本次结果

平均被点次数只统计在册学生；最近 5 条记忆窗口只读取在册学生的点名记录。

**响应示例（成功）**

```json
{
  "ok": true,
  "data": {
    "chosen": {
      "id": 12,
      "student_no": "24012",
      "name": "张三",
      "called": 2,
      "gap": 0.6,
      "weight": 1.3,
      "prob": 0.0
    },
    "pool": [
      {
        "id": 13,
        "student_no": "24013",
        "name": "李四",
        "called": 1,
        "gap": 1.6,
        "weight": 1.8,
        "prob": 0.045
      }
    ],
    "average": 0.35,
    "total_calls": 14,
    "window": [3, 8, 15]
  }
}
```

**字段说明**

| 字段 | 说明 |
|---|---|
| `chosen` | 本次抽中的学生（抽取后状态：`called` 已包含本次，`gap` / `weight` 按最新平均计算；若已被记忆窗口排除，`prob` 为 0） |
| `pool` | 抽取后的候选学生（已按权重降序排列，刚抽中的学生通常不在其中） |
| `called` | 该生累计被点次数 |
| `gap` | 欠点度（在册学生平均被点次数 − 该生被点次数），保留 2 位小数 |
| `weight` | 权重，保留 3 位小数 |
| `prob` | 下次抽取概率（权重 ÷ 当前候选池权重总和），保留 4 位小数；不在候选池为 0 |
| `average` | 在册学生平均被点次数（不含已移出学生的历史记录） |
| `total_calls` | 累计点名总次数（含全部历史记录） |
| `window` | 抽取后的记忆窗口中被排除的最近在册学生 id 列表（最多 5 个） |
| `ranking` | 附加字段：点名后的被点次数榜（前 12 名），供页面局部刷新 |
| `history` | 附加字段：点名后的最近点名记录（15 条），供页面局部刷新 |

`chosen` 与 `pool` 中的学生对象额外包含 `group_name` 字段供结果卡和候选池表格显示。

**错误响应（名单为空）**

```json
{
  "ok": false,
  "error": {
    "code": "BAD_REQUEST",
    "message": "名单为空，请先添加学生"
  }
}
```

HTTP 状态码 `400`。

**当前用途**

| 场景 | 用法 |
|---|---|
| 点名页点击「开始点名」 | 调用接口抽取一名学生并写入点名记录 |
| 更新抽中结果卡片 | 用返回的 `chosen` 显示姓名、学号、分组 |
| 更新候选池与权重条 | 用 `pool` 重新渲染每人的权重、概率 |
| 刷新最近点名与次数榜 | 点名成功后重新加载局部数据或刷新页面 |

**可能用途**

| 场景 | 说明 |
|---|---|
| 课堂随机提问 | 连续点击多次抽取不同学生，记忆窗口自动避开最近点过的人 |
| 答题 / 抽奖选人 | 通用随机抽取的变体 |
| 分组点名 | 配合分组筛选扩展，只从某个分组抽取 |
| 自动演示脚本 | 演示或测试时循环调用，检查权重变化是否符合预期 |
| 统计公平性验证 | 多次调用后查看每人被点次数是否趋于均衡 |
| 迟到 / 早退抽查 | 每次抽查写入 `call_records`，形成记录 |

**注意事项**

- 一次请求只写一条 `call_records` 记录。
- 无候选时（班级人数很少，记忆窗口排除了所有人）算法会逐步缩短窗口，保证最终有人可抽；只有名单为空才返回 400。
- 前端点击「开始点名」后应禁用按钮，直到响应返回，防止连点产生多条记录。
- 该接口是唯一的写操作 API，依赖同源 Cookie；不提供跨站调用场景。

### 5.4 班级信息

```
GET /api/class/info
```

**权限**：`class.view`（响应 403 JSON 表示无权限）

**响应示例**

```json
{
  "ok": true,
  "data": {
    "class_name": "示例班级 1 班",
    "class_term": "2026-2027 学年第一学期",
    "class_school": "示例中学",
    "class_note": "演示数据，仅供功能展示"
  }
}
```

| 字段 | 说明 |
|---|---|
| `class_name` | 班级名称（首页副标题、浏览器标题、CSV 导出） |
| `class_term` | 学年学期（首页副标题、浏览器标题、CSV 导出） |
| `class_school` | 学校（首页副标题、CSV 导出） |
| `class_note` | 备注（首页账号卡片、CSV 导出） |

## 6. 后端实现对应

| 文件 | 职责 |
|---|---|
| `api.py` | 注册 `/api/students`、`/api/accounts`、`/api/rollcall`；统一 JSON 错误格式 |
| `services/permissions.py` | 权限目录、隐含关系展开、`has_perm()`、`@require_perm(key, api=True)` |
| `services/auth.py` | 登录、`before_request` 加载当前账号与有效权限 |
| `services/paging.py` | `parse_page_args()`、`page_meta()`、`like_pattern()` |
| `services/students.py` | 学生筛选与分页查询，页面路由与 API 共用 |
| `services/rollcall.py` | 随机点名算法与历史记录 |
| `app.py` | 调用 `api.init_app(app)`；`before_request` 区分 API 与页面路由 |

### 统一辅助函数

```python
PAGE_SIZE_MIN = 1
PAGE_SIZE_MAX = 100
DEFAULT_PAGE_SIZE = 10

def normalize_page_size(value, default=DEFAULT_PAGE_SIZE):
    ...

def request_page_size(args=None, default=DEFAULT_PAGE_SIZE):
    # 查询参数 page_size > cookie classmate_page_size > default
    ...

def parse_page_args(args, default_size=DEFAULT_PAGE_SIZE):
    ...

def page_meta(total, page, page_size):
    pages = max(1, (total + page_size - 1) // page_size)
    page = min(max(1, page), pages)
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": pages,
        "offset": (page - 1) * page_size,
    }

def like_pattern(text):
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
```

## 7. 前端调用约定

| 项 | 约定 |
|---|---|
| 请求 | 使用 `fetch`，同源相对路径 |
| CSRF | POST 请求携带 `X-CSRF-Token` 请求头，值来自页面 `<meta name="csrf-token">` |
| 参数 | `URLSearchParams` 拼接 |
| 成功判断 | 同时检查 `res.ok` 和 `body.ok` |
| 401 处理 | 页面跳转 `/login` |
| 403 / 400 | 显示 `error.message` |
| 竞态处理 | 递增请求序号，丢弃过期响应 |
| 防抖 | 搜索输入延迟 300ms 发起请求 |
| 渲染 | 用 `textContent` / DOM API，禁止用 `innerHTML` 拼接数据 |
| 空状态 | `items` 为空时显示「没有找到匹配的学生」 |
| 错误状态 | 显示「加载失败」并提供重试按钮 |

## 8. 安全与健壮性清单

| # | 检查项 |
|---|---|
| 1 | 全部 SQL 使用 `?` 占位符，不拼接用户输入 |
| 2 | LIKE 通配符已转义，并显式写 `ESCAPE '\'` |
| 3 | 账号接口不返回 `password_hash` |
| 4 | API 未登录返回 401 JSON，不返回登录页 HTML |
| 5 | 权限键在后端用 `@require_perm(...)` 校验，不依赖前端隐藏按钮；每次请求从数据库加载权限 |
| 5.1 | 所有写请求（表单与 API）进行 CSRF 校验；API 使用 `X-CSRF-Token`，页面表单使用隐藏 `csrf_token` |
| 6 | 响应加 `Cache-Control: no-store` |
| 7 | 分页 `page` 越界由服务端修正并返回实际页码 |
| 8 | 列表排序含唯一键，避免翻页重复或漏行 |
| 9 | 500 错误不返回 Python 堆栈 |
| 10 | 每页条数限制在 1–100，超范围回退 cookie/默认值，防止一次请求拉全表 |

## 9. 其他接口与可能扩展

### 9.1 页面表单接口（非 JSON）

页面写操作主要走表单 POST（提交后重定向），在功能上同样承担接口角色：

| 路由 | 用途 | 所需权限 |
|---|---|---|
| `POST /manage/class/students/add` | 添加学生 | `student.create` |
| `POST /manage/class/students/<id>/delete` | 移出学生（软删除） | `student.delete` |
| `POST /manage/class/students/<id>/edit` | 编辑学生 / 必点系数 | `student.edit` |
| `GET /manage/class/students/import` | 学生导入上传页（CSV 文件） | `student.create` |
| `POST /manage/class/students/import/preview` | 上传 CSV 并生成导入预览（不写库；列出可新增/重复/错误行） | `student.create` |
| `POST /manage/class/students/import/confirm` | 确认导入；`duplicate_action` 取 `skip` / `replace` / `cancel`，`error_action` 取 `skip` / `cancel`；`replace` 还需 `student.edit` 且会恢复已移出学生 | `student.create`（替换还需 `student.edit`） |
| `GET /manage/class/students/import/template.csv` | 下载导入模板 CSV（UTF-8 BOM） | `student.create` |
| `GET /students/export.csv` | 导出学生名单 CSV（浏览器下载）；`columns` 可选 `student_no`、`name`、`group_name`、`weight_mult`、`status`；`weight_mult`/`status` 需 `can_access_class`，否则公开列可用；支持 `group`/`s_group`、`q`、`s_status`（无权限时强制只在册） | 已登录（受保护列需班级/学生管理权限） |
| `POST /manage/class/info` | 保存班级信息 | `class.edit` |
| `POST /manage/class/teachers/<id>/edit` | 编辑教师资料（姓名 / 科目） | `account.edit` |
| `GET/POST /homework/add` | 添加作业（非本人任教学科还需 `homework.subject.other`） | `homework.manage` |
| `GET/POST /homework/<id>/edit` | 编辑作业 / 修改科目（非本人任教学科还需 `homework.subject.other`） | `homework.manage` |
| `POST /homework/<id>/delete` | 删除作业并级联删除提交记录（需确认，非本人任教学科还需 `homework.subject.other`） | `homework.manage` |
| `POST /homework/<id>/save` | 保存提交情况（支持 `submitted` / `late` / `missing` / `exempt`；非本人任教学科还需 `homework.subject.other`） | `homework.record` |
| `GET /homework/export.csv` | 导出未交预警 CSV，URL 携带当前选中的作业与学生；无可见数据时重定向提示 | `homework.view` |
| `GET /homework/export-matrix.csv` | 导出当前筛选的学生 × 作业提交汇总（参数 `assignments`、`students`、`statuses`） | `homework.view` |
| `GET /homework/<id>/export.csv` | 导出单作业提交表（学号、姓名、分组、提交状态；参数 `students`、`statuses`，可作为导入模板） | `homework.view` |
| `GET /homework/<id>/import` | 作业提交情况导入上传页 | `homework.record`；非本人任教学科还需 `homework.subject.other` |
| `POST /homework/<id>/import/preview` | 上传 CSV 并生成提交情况导入预览（不写库；字段 `csv_file`） | `homework.record`；非本人任教学科还需 `homework.subject.other` |
| `POST /homework/<id>/import/confirm` | 确认导入提交情况（`csv_text`、`existing_action` 取 `overwrite`/`skip`/`cancel`、`error_action` 取 `skip`/`cancel`） | `homework.record`；非本人任教学科还需 `homework.subject.other` |
| `GET /my/homework.csv` | 学生本人作业记录导出（仅关联学生本人；无数据时重定向提示） | 学生账号且已关联在册学生 |
| `GET /grades/export.csv` | 按当前成绩统计视图导出 CSV（参数 `view`、`subject`、`tasks`、`exams`、`students`、`bonus`；不跟随分页） | `grades.view` |
| `GET /grades/edit/<task_id>/export.csv` | 导出单任务成绩表（参数 `students`；子项列带 `子项:` 前缀，有附加分时带附加分列） | `grades.view` |
| `GET /grades/edit/<task_id>/import` | 单任务成绩导入上传页 | `grades.record`；非本人任教学科还需 `grades.subject.other`；锁定大考禁止 |
| `POST /grades/edit/<task_id>/import/preview` | 上传 CSV 并生成成绩导入预览（不写库；字段 `csv_file`） | `grades.record`；非本人任教学科还需 `grades.subject.other`；锁定大考禁止 |
| `POST /grades/edit/<task_id>/import/confirm` | 确认导入成绩（`csv_text`、`existing_action` 取 `overwrite`/`skip`/`cancel`、`error_action` 取 `skip`/`cancel`） | `grades.record`；非本人任教学科还需 `grades.subject.other`；锁定大考禁止 |
| `GET /my/grades.csv` | 学生本人成绩汇总导出（仅关联学生本人；无数据时重定向提示） | 学生账号且已关联在册学生 |
| `GET/POST /grades/exams` | 成绩项设置页 / 新增普通成绩任务（按当前科目；非本人任教学科还需 `grades.subject.other`） | `grades.manage` |
| `POST /grades/items/<id>/edit` | 编辑普通成绩任务（名称 / 分类标签 / 权重 / 分数范围 / 附加分；大考任务不可用） | `grades.manage` |
| `POST /grades/items/<id>/delete` | 删除普通成绩任务并级联删除成绩（大考任务不可用） | `grades.manage` |
| `POST /grades/items/<id>/subitems/add` | 为任务添加子项（已有成绩不可拆分；大考发布/锁定后不可改） | `grades.manage` |
| `POST /grades/subitems/<id>/edit` | 编辑子项名称 / 最低分 / 满分（自动同步任务满分与最低分为子项合计） | `grades.manage` |
| `POST /grades/subitems/<id>/delete` | 删除子项（已有成绩不可删除） | `grades.manage` |
| `POST /grades/subjects/add` / `<id>/edit` / `<id>/delete` | 添加 / 重命名 / 删除科目（有成绩项或在大考范围内不可删除） | `grades.manage` + `grades.subject.other` 或 `grades.exam.manage` |
| `GET /grades/big-exams` | 大考管理页（列表、新建表单、草稿编辑、发布 / 锁定 / 重开 / 删除） | `grades.exam.manage` |
| `POST /grades/big-exams/add` / `<id>/edit` | 新建 / 编辑草稿大考（名称、日期、说明、科目范围与各科权重 / 分数范围 / 附加分，自动生成各科同名任务） | `grades.exam.manage` |
| `POST /grades/big-exams/<id>/publish` / `lock` / `reopen` / `delete` | 发布 / 锁定 / 重开 / 删除大考（删除会级联清除各科任务与成绩） | `grades.exam.manage` |
| `POST /grades/config` | 保存计分设置（`include_bonus`；保留 `formula_mode` 兼容字段，现统一按百分制折算加权） | `grades.manage` |
| `POST /grades/levels/add` | 新增等级（`scope_subject_id` 为空=全局默认，非空=科目覆盖） | `grades.manage` |
| `POST /grades/levels/<id>/edit` | 修改等级名称 / 最低分（范围保持不变） | `grades.manage` |
| `POST /grades/levels/<id>/delete` | 删除等级（全局至少保留一个；科目覆盖删空后继承全局） | `grades.manage` |
| `GET /grades/edit` | 任务列表（当前科目；大考任务按大考分组、普通任务按分类标签分组，大考需已发布） | `grades.record` |
| `GET/POST /grades/edit/<task_id>` | 单任务录入 / 保存（查询参数 `students`、`page`；保存提交 `status_<student_id>`、`score_*`、`bonus_*`、`sub_<student_id>_<subitem_id>`；大考锁定只读） | `grades.record`；非本人任教学科还需 `grades.subject.other` |
| `GET/POST /login` | 登录（POST 字段 `username`、`password`、`session_duration`（`permanent` / `custom`）、`duration_value`、`duration_unit`（`minute` / `hour` / `day`））；服务端创建 `user_sessions` 会话记录 | 公开（已登录且会话有效时跳转首页） |
| `POST /logout` | 退出当前设备并删除当前会话 | 已登录 |
| `GET /account` | 「我的账号」页：账号信息、显示姓名、修改密码、登录设备列表 | 已登录 |
| `POST /account/profile` | 修改本人显示姓名（`display_name`） | 已登录 |
| `POST /account/password` | 修改本人密码（`current_password`、`new_password`、`confirm_password`；成功后撤销本人全部会话，含当前设备） | 已登录 |
| `POST /account/sessions/<id>/logout` | 退出本人某个指定设备会话（当前设备会回到登录页） | 已登录（仅本人会话） |
| `POST /account/sessions/logout-all` | 一键退出本人所有设备（含当前），回到登录页 | 已登录 |
| `GET/POST /manage/accounts/add` | 添加账号（字段含 `username`、`display_name`、`password`、`confirm_password`、类型/角色/科目或关联学生） | `account.create` |
| `POST /manage/accounts/<id>/reset` | 重置密码（`password`、`confirm_password`，必须一致；重置后该账号全部登录设备退出） | `account.edit` |
| `POST /manage/accounts/<id>/toggle` | 启用 / 停用账号 | `account.edit` |
| `POST /manage/accounts/<id>/role` | 调整账号角色 | `account.assign_role` |
| `GET/POST /manage/roles/add` | 新建自定义角色 | `role.create` |
| `POST /manage/roles/<id>/edit` | 修改角色名称 / 说明 | `role.edit` |
| `GET/POST /manage/roles/<id>/permissions` | 保存权限矩阵 | `role.grant` |
| `POST /manage/roles/<id>/delete` | 删除自定义角色 | `role.delete` |
| `GET /manage/settings` | 查看只读系统信息 | `settings.view` |
| `GET /personalize` | 个性化设置页（浏览器 localStorage） | 已登录 |

> 页面结构、路由与权限的完整定义以 [features.md](./features.md) 为准。

### 9.2 未来可扩展的 JSON 接口

当前未实现，供后续迭代参考。设计新接口时沿用本文的响应格式、状态码、分页协议与 `@require_perm(key, api=True)` 权限声明：

| 建议接口 | 可能用途 | 对应权限 |
|---|---|---|
| `GET /api/rollcall/history?page=` | 点名页历史分页、导出点名记录 | `rollcall.view` |
| `GET /api/homework/warnings` | 首页预警卡片局部刷新、导出前预览 | `homework.view` |
| `GET /api/grades/summary` | 首页平均分卡片、成绩分布局部刷新 | `grades.view` |
| `GET /api/roles` | 角色管理页、账号表单角色下拉动态加载 | `role.view` |
| `GET /api/me` | 获取当前登录账号信息（展示名称、类型、科目、角色）与权限集合，供首页和按钮控制 | 已登录 |
| `GET /api/settings` | 读取系统设置（当前系统信息页只读，暂无此接口） | `settings.view` |

页面查询参数补充（服务端页面路由，不是 JSON 接口）：

| 路由 | 查询参数 | 说明 |
|---|---|---|
| `GET /grades` | `view`、`subject`、`tasks`、`exams`、`students`、`bonus`、`page` | `view` 取 `subject`（按科目，默认本人学科）/ `exam`（按考试）/ `all`（全科汇总）；`subject` 为科目 id；`tasks` 为当前科目任务 id 列表；`exams` 为大考 id 列表（多选弹窗按科目页签展示，跨科大考会出现在其覆盖的每个科目页签）；`students` 为学生 id 列表；`bonus` 取 `1` / `0`；缺省全选，显式空值表示不选；应用筛选重置到第 1 页 |
| `GET /grades/edit` | `subject` | 当前科目 id；教师默认本人任教学科，有 `grades.subject.other` 可切换 |
| `GET /grades/edit/<task_id>` | `students`、`page` | 多选学生分页；缺省全选，显式空值表示不选 |
| `GET /homework` | 多选作业 / 学生、状态多选、`page` | 查询参数携带当前多选范围与状态，用于刷新与后退保持 |
| `GET /homework/<id>` | 多选学生、状态多选、`page` | 作业详情绑定单个作业，通过作业选择器切换到其他 `/homework/<id>` |
| `GET /homework/export.csv` | `assignments`、`students` | 导出预警名单；URL 携带当前选中范围，CSV 内容与文件名仍包含班级信息 |
| `GET /homework/export-matrix.csv` | `assignments`、`students`、`statuses` | 导出当前筛选的作业提交汇总；无数据时重定向并提示 |
| `GET /homework/<id>/export.csv` | `students`、`statuses` | 导出单作业提交表；可作为导入模板，无可见行时不生成文件 |
| `GET /homework/<id>/import` | `students`、`statuses` | 导入页返回链接保留筛选；确认后重定向回详情并保留筛选 |
| `GET /grades/export.csv` | `view`、`subject`、`tasks`、`exams`、`students`、`bonus` | 按当前统计视图导出；忽略 `page`，导出当前筛选下全部匹配记录 |
| `GET /grades/edit/<task_id>/export.csv` | `students` | 导出单任务成绩表；无可见学生时不生成文件 |
| `GET /my/homework.csv` / `GET /my/grades.csv` | — | 学生本人导出，仅包含关联学生本人数据 |
| `GET /students/export.csv` | `columns`、`q`、`group`/`s_group`、`s_status`、`export_submit` | 导出当前筛选学生；公开列（学号/姓名/分组）任意登录账号可用，必点系数/状态需学生管理权限；`columns` 为空且带 `export_submit=1` 时提示至少选择一列 |

作业列表仍按文本 `subject` 返回科目标签（历史空值显示「未分科」）；成绩模块已改为科目实体 + 成绩任务（`grade_items`）+ 大考（`exams` / `exam_subjects`）+ 成绩条目（`grade_entries` / `grade_subentries`），单科总评按任务百分制折算后加权，全科汇总按学科等权合成。

写操作如果走 JSON 接口，需要考虑 CSRF 防护与更明确的请求校验。

### 9.3 调用方与使用方式

| 调用方 | 说明 |
|---|---|
| 页面脚本（`static/js/*.js`） | 当前主要调用方，使用 `fetch` 同源请求，带 session Cookie |
| 手工调试 | 浏览器开发者工具、curl、Python `urllib` 等，需登录后携带 Cookie |
| 未来的移动端 / 小程序 | 需要独立鉴权方式，目前未设计 |
| 自动化测试 / 演示脚本 | 登录后复用 Cookie 调用，注意 `POST /api/rollcall` 会写库 |
