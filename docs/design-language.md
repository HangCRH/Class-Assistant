# 设计语言

ClassMate 的视觉风格约定。参考 [demo/index.html](../demo/index.html) 的最终效果，后续正式模板与 `static/css/app.css` 沿用这里的变量和规则。

## 1. 整体风格

关键词：**蓝辅白主、简约、克制、中性灰阶、无阴影**。

- 页面以白色为底，信息卡片为浅灰色，蓝色只作为唯一强调色。
- 不使用渐变、彩色大标题、装饰性图形。
- 层次靠留白、字号层级和极浅边框区分，不靠阴影和粗分割线。
- 页面文案使用中文，不使用 `·` 作为分隔符（统一用 `/` 或逗号，但通常不采用这种排版）。

### 硬性规则

| 规则 | 说明 |
|---|---|
| 背景白、卡片灰 | 页面背景为纯白，卡片为中性浅灰，不要写成“灰底白卡” |
| 灰色必须中性 | 灰阶的三通道相等，不能带蓝调或紫调 |
| 强调色只用一种浅蓝 | 主色不偏紫；只用于选中态、链接、主按钮、进度条 |
| 卡片与控件无阴影 | 卡片、按钮、输入框、分页不使用 `box-shadow`；仅下拉浮层允许柔和阴影 |
| 不用胶囊 | 控件圆角使用 6 ~ 8px，卡片 10 ~ 14px，不使用 999px 全圆角胶囊 |
| 不显示头像 | 不使用头像、圆形首字母、“管”字圆标等 |
| 图标只留在左侧导航 | 除侧边栏菜单图标外，页面内容不使用 icon；箭头、对勾用纯 CSS 绘制 |
| 状态标签用文字颜色 | 成功 / 警告 / 危险只改文字颜色，不加胶囊底色 |
| 不用符号拼接信息 | 不使用 `·`、`/` 或逗号串联字段；学号与分组分开放置，统计信息用留白分隔 |
| 跟随系统为默认 | 浅色与深色作为可选模式，默认跟随操作系统偏好 |
| CSS 变量写注释 | 每个 `--变量` 定义处用行内注释写明用途 |

## 2. 颜色变量

浅色主题写在 `:root`，深色主题写在 `html[data-theme="dark"]`，切换时只改 `html` 的 `data-theme` 属性。

**要求**：CSS 变量定义处必须写行内注释说明用途，正式 `app.css` 与 `demo/index.html` 保持一致。注释写法如下：

```css
/* ========== 浅色主题 ========== */
:root {
  color-scheme: light;               /* 原生滚动条等系统控件使用浅色 */

  --bg: #ffffff;                     /* 页面背景（白） */
  --sidebar-bg: #ffffff;             /* 侧边栏背景（与页面一致） */
  --surface: #f7f7f7;                /* 卡片、统计卡片、搜索框、主题触发器的浅灰底 */
  --surface-2: #ededed;              /* 悬停底色、进度条轨道、次级灰色 */
  --surface-elev: #ffffff;           /* 嵌在灰色卡片里的白色小卡片、聚焦输入框、下拉面板 */
  --option-hover: #f5f5f5;           /* 下拉选项悬停底色 */
  --border: #ebebeb;                 /* 卡片内小边框、列表分割线 */
  --border-strong: #dbdbdb;          /* 控件悬停时的描边色 */

  --text: #171717;                   /* 主文字 */
  --text-2: #5f5f5f;                 /* 次级文字、导航默认色、标签 */
  --text-3: #8c8c8c;                 /* 辅助说明、时间、占位符、空状态 */

  --accent: #3b9cff;                 /* 主强调色（浅蓝）：链接、选中态、主按钮、进度条 */
  --accent-hover: #1f8bf2;           /* 主按钮悬停时的蓝色 */
  --accent-soft: #eaf5ff;            /* 浅蓝底：导航选中项、卡片悬停 */
  --accent-soft-2: #d8edff;          /* 更深一层的浅蓝底 */

  --success: #16a36a;                /* 成功文字（如已交） */
  --warning: #d97706;                /* 警告文字（如迟交、连续未交次数） */
  --danger: #dc4b4b;                 /* 危险文字（如未交、错误） */

  --shadow: none;                    /* 卡片不使用阴影（保留变量方便统一调整） */
  --shadow-soft: none;               /* 同上，弱阴影位置统一置空 */
}

/* ========== 深色主题 ========== */
html[data-theme="dark"] {
  color-scheme: dark;                /* 原生滚动条等系统控件使用深色 */

  --bg: #111112;                     /* 页面背景（中性深灰，不偏蓝） */
  --sidebar-bg: #111112;             /* 侧边栏背景 */
  --surface: #1a1a1c;                /* 卡片浅一层的中性深灰 */
  --surface-2: #262628;              /* 悬停底色、进度条轨道 */
  --surface-elev: #202022;           /* 浮层、内嵌卡片、聚焦输入框 */
  --option-hover: #2a2a2d;           /* 下拉选项悬停底色 */
  --border: #2d2d2f;                 /* 边框、分割线 */
  --border-strong: #3b3b3d;          /* 控件悬停描边 */

  --text: #ebebec;                   /* 主文字 */
  --text-2: #a8a8aa;                 /* 次级文字 */
  --text-3: #7b7b7d;                 /* 辅助说明、时间、占位符 */

  --accent: #62b5ff;                 /* 深色下提亮的浅蓝主色 */
  --accent-hover: #8ac9ff;           /* 主按钮悬停 */
  --accent-soft: rgba(98, 181, 255, .14);  /* 半透明浅蓝底：导航选中项、卡片悬停 */
  --accent-soft-2: rgba(98, 181, 255, .24); /* 更深一层的半透明浅蓝底 */

  --success: #35c98b;                /* 成功文字 */
  --warning: #f0a43c;                /* 警告文字 */
  --danger: #ef6b6b;                 /* 危险文字 */

  --shadow: none;                    /* 卡片不使用阴影 */
  --shadow-soft: none;
}
```

### 浅色

| 变量 | 取值 | 用途 |
|---|---|---|
| `--bg` | `#ffffff` | 页面背景 |
| `--sidebar-bg` | `#ffffff` | 侧边栏背景 |
| `--surface` | `#f7f7f7` | 卡片、统计卡片、搜索框、下拉触发器 |
| `--surface-2` | `#ededed` | 悬停底色、进度条轨道 |
| `--surface-elev` | `#ffffff` | 内嵌白色小卡片、输入框聚焦底、下拉面板 |
| `--option-hover` | `#f5f5f5` | 下拉选项悬停底色 |
| `--border` | `#ebebeb` | 卡片内小边框、分割线 |
| `--border-strong` | `#dbdbdb` | 悬停描边 |
| `--text` | `#171717` | 主文字 |
| `--text-2` | `#5f5f5f` | 次级文字、导航默认色 |
| `--text-3` | `#8c8c8c` | 辅助说明、时间、占位符 |
| `--accent` | `#3b9cff` | 浅蓝强调色 |
| `--accent-hover` | `#1f8bf2` | 主按钮悬停 |
| `--accent-soft` | `#eaf5ff` | 导航选中底、悬停浅蓝底 |
| `--accent-soft-2` | `#d8edff` | 更深一层的浅蓝底 |
| `--success` | `#16a36a` | 成功文字 |
| `--warning` | `#d97706` | 警告文字 |
| `--danger` | `#dc4b4b` | 危险文字 |
| `--shadow` | `none` | 卡片阴影位，统一置空 |
| `--shadow-soft` | `none` | 弱阴影位，统一置空 |

### 深色

| 变量 | 取值 |
|---|---|
| `--bg` | `#111112` |
| `--sidebar-bg` | `#111112` |
| `--surface` | `#1a1a1c` |
| `--surface-2` | `#262628` |
| `--surface-elev` | `#202022` |
| `--option-hover` | `#2a2a2d` |
| `--border` | `#2d2d2f` |
| `--border-strong` | `#3b3b3d` |
| `--text` | `#ebebec` |
| `--text-2` | `#a8a8aa` |
| `--text-3` | `#7b7b7d` |
| `--accent` | `#62b5ff` |
| `--accent-hover` | `#8ac9ff` |
| `--accent-soft` | `rgba(98, 181, 255, .14)` |
| `--accent-soft-2` | `rgba(98, 181, 255, .24)` |
| `--success` | `#35c98b` |
| `--warning` | `#f0a43c` |
| `--danger` | `#ef6b6b` |
| `--shadow` | `none` |
| `--shadow-soft` | `none` |

- 深色模式同样使用中性灰，卡片比背景略亮一层。
- 同时设置 `color-scheme: light` / `color-scheme: dark`，保证原生滚动条等系统控件配色一致。
- 卡片不使用阴影；`--shadow` / `--shadow-soft` 保留变量并统一为 `none`，方便以后统一调整。

## 3. 字体与排版

```css
font-family: -apple-system, BlinkMacSystemFont, "Segoe UI",
             "Microsoft YaHei", "PingFang SC", sans-serif;
```

| 元素 | 字号 | 字重 | 颜色 |
|---|---|---|---|
| 页面标题 h1 | 23px | 700 | `--text` |
| 卡片标题 h2 | 15px | 650 | `--text` |
| 正文 / 列表主文字 | 13.5px | 500~600 | `--text` |
| 卡片标题下说明 | 12px | 400 | `--text-3` |
| 辅助文字 / 时间 / 占位符 | 11.5~12.5px | 400 | `--text-3` |
| 统计数字 | 28px | 700 | `--text` |
| 品牌名 | 16px | 700 | `--text` |

- 行高约 `1.55`，正文 `line-height: 1.55`。
- 字间距不要加大；页面标题可用 `letter-spacing: -.4px`。
- 正文颜色不使用纯黑，主色为 `#171717`。

## 4. 圆角与间距

| 元素 | 圆角 |
|---|---|
| 统计卡片 / 主卡片 | 12px / 14px |
| 内嵌学生卡片 | 10px |
| 按钮、输入框、下拉触发器 | 8px |
| 分组筛选 chip | 6px |
| 下拉面板 | 12px |
| 下拉选项、导航项 | 8px |
| 分页按钮 | 6px |
| 进度条 | 4px |

- 禁止使用 `border-radius: 999px`。
- 常用间距：页面卡片内边距 20px；卡片间距 16 ~ 18px；工具栏间距 10 ~ 12px；列表行内边距 8px 6px。
- 内容区最大宽度约 1240px，居中。

## 5. 布局

### 主布局

```css
.app    { display: flex; min-height: 100dvh; }
.sidebar{ flex: 0 0 224px; display: flex; flex-direction: column;
          background: var(--sidebar-bg); border-right: 1px solid var(--border); }
.main   { flex: 1 1 auto; min-width: 0; overflow-y: auto; padding: 26px 32px 44px; }
```

- 侧边栏为**白色**，不要深色侧边栏。
- 侧边栏顶部是文字 `ClassMate` + 小字 `班级助手`，**不放 logo 图标**。
- 导航项：左侧保留线性图标（唯一允许的图标位置），文字在右。
- 选中项：`background: var(--accent-soft)`，文字和图标为 `--accent`，圆角 8px。
- 侧边栏底部：用户名 + 角色 + 文字按钮「退出」，没有头像。
- 滚动条交给 `.main`，侧边栏固定。
- `.main` 必须写 `min-width: 0`，避免表格撑破布局。

### 响应式断点

| 宽度 | 变化 |
|---|---|
| ≤1060px | 统计卡片 2 列；主内容与右侧栏改为单列；侧栏卡片两列排布 |
| ≤820px | 侧边栏收起为抽屉，顶栏出现三横线菜单按钮；点击展开侧边栏抽屉与遮罩；搜索框与主题下拉可换行；学生网格 2 列；下拉面板改为相对卡片头部左对齐并限制最大高度；整行展开编辑表单 sticky 在可视区域；等级配置两列字段 + 按钮行 |
| ≤520px | 统计卡片单列（成绩分析 `.stats-auto` 保持自适应两列）；学生网格单列 |

**窄屏导航（三横线抽屉）**

- 窄屏不要把侧边栏改成横向滚动的菜单条；改为：侧边栏默认隐藏（`transform: translateX(-100%)`），顶栏显示三横线按钮。
- 三横线按钮用简单内联 SVG：

```html
<button class="menu-toggle" aria-label="打开菜单" aria-expanded="false">
  <svg class="icon" viewBox="0 0 24 24">
    <path d="M4 7h16M4 12h16M4 17h16"/>
  </svg>
</button>
```

- 点击按钮给 `.app` 加 `.menu-open`：侧边栏从左侧滑出（固定定位、宽 224px、高 `100dvh`，保持竖向导航），同时显示半透明遮罩（`rgba(17, 24, 39, .32)`）。
- 关闭方式：点击遮罩、点击任意导航项、按 `Esc`；按钮 `aria-expanded` 同步更新。
- 抽屉里的侧边栏保持桌面样式（品牌文字、竖向导航、底部账号信息），不隐藏这些内容。
- 菜单按钮只在 ≤820px 显示，样式与主题触发器一致（36px 高、8px 圆角、`--surface` 底，不显示描边）。

## 6. 组件规范

### 卡片

- 主卡片 / 统计卡片：`background: var(--surface)`，无边框或 `1px solid transparent`，无阴影，圆角 12 ~ 14px，内边距 18 ~ 20px。
- 统计卡片结构：小号说明文字 → 大号数字 → 小号辅助说明；**不放图标**。
- 灰色卡片里的可点击小卡片（如学生卡片）用 `var(--surface-elev)` 白色底，10px 圆角、1px 边框，悬停时边框变 `--accent`、底色变 `--accent-soft`。

### 按钮

| 类型 | 样式 |
|---|---|
| 主按钮 | `background: var(--accent); color: #fff;` 圆角 8px，高度 34px，无 icon |
| 次按钮 | 白底、细边框、灰字，悬停浅灰底 |
| 文字操作 | 蓝色文字链接，无底色（如「查看全部」） |
| 分页按钮 | 透明底文字按钮，圆角 6px；当前页用 `--accent-soft` 底 + 蓝字 |

- 按钮文字不换行（`white-space: nowrap; flex-shrink: 0`），窄容器中不会被压成竖排。

### 输入框

- 搜索框：高 36px，圆角 8px，背景 `--surface`，无边框；聚焦时背景变白、边框变 `--accent`。
- 搜索框内不放放大镜 icon。
- 占位文字用 `--text-3`。

### 分组筛选 chip

- 透明底 + 灰色文字，圆角 6px，高度 30px，不用胶囊。
- 悬停：`--surface-2` 底色 + 主文字色。
- 选中：`--surface-elev` 白底 + `--border` 边框 + 蓝色文字。

### 列表

- 行悬停：`--surface-2` 底色，圆角 10px。
- 最近点名等列表不显示圆点、头像或 icon，只显示姓名、辅助信息和时间。
- 状态（连续未交等）：只用文字颜色表达，不加胶囊背景。

### 进度条 / 横条图

- 轨道：`--surface-2`，高 8px，圆角 4px。
- 填充：`--accent`，圆角 4px。
- 标签和数字用小号 `--text-2` / `--text-3`。

### 标签页导航（分页 tab）

用于模块内子页面切换（如「数据概览 / 账号诊断 / 稿件分析」式下划线标签）：

```css
.tabs {
  display: flex;
  align-items: center;
  gap: 28px;
  border-bottom: 1px solid var(--border);
  margin-bottom: 20px;
}
.tab {
  position: relative;
  padding: 10px 0 12px;
  color: var(--text-2);
  font-size: 14px;
  text-decoration: none;
  white-space: nowrap;
}
.tab:hover { color: var(--text); }
.tab.active { color: var(--accent); font-weight: 600; }
.tab.active::after {
  content: "";
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  height: 2px;
  border-radius: 2px;
  background: var(--accent);
}
```

- 当前项：蓝色文字 + 底部蓝色下划线；**下划线宽度与标签文字等宽**（`left: 0; right: 0`，不是固定小短线），厚度 2px。
- 其他项：灰色文字，悬停变主文字色。
- 不用胶囊底色、不用背景块。
- 标签项为真实链接（`<a href>`），当前路由高亮；标签栏窄屏时允许横向滚动。

### 自定义下拉菜单（主题选择等）

不能依赖原生 `<select>` 的弹出面板样式，统一使用自定义组件：

```html
<div class="theme-select" id="themeSelect">
  <button type="button" class="theme-trigger" aria-haspopup="listbox" aria-expanded="false">
    <span id="themeValue">浅色</span>
    <span class="theme-chevron"></span>
  </button>
  <ul class="theme-menu" role="listbox">
    <li class="theme-option" role="option" data-value="light">浅色</li>
    <li class="theme-option" role="option" data-value="dark">深色</li>
    <li class="theme-option" role="option" data-value="system">跟随系统</li>
  </ul>
</div>
```

- 触发器：背景 `--surface`，高 36px，圆角 8px；箭头用两条边框旋转 45° 的纯 CSS 折线。
- 面板：绝对定位在触发器下方 6px，`background: var(--surface-elev)`，`1px solid var(--border)`，圆角 12px，柔和阴影（只有浮层允许阴影）。
- 选项：内边距 8px 10px，圆角 8px，悬停浅灰（`--option-hover`）。
- 选中项：右侧显示纯 CSS 对勾，不使用原生蓝色高亮。
- 交互：点击外部关闭、`Esc` 关闭、`↑/↓` 切换焦点、`Enter/Space` 确认。
- 动效：面板 140ms 淡入 + 轻微上移。

## 7. 主题切换

- 三个模式：`light`（浅色）、`dark`（深色）、`system`（跟随系统）。
- 只通过 `html[data-theme="light" | "dark"]` 切换变量。
- 持久化键：`localStorage["classmate-theme"]`，只存 `light` / `dark` / `system`。
- `system` 使用 `matchMedia("(prefers-color-scheme: dark)")` 解析，并监听系统主题变化。
- 默认模式为 `system`（跟随系统）；首次访问未保存偏好时按系统深浅色解析。
- 正式模板中把读取 localStorage 和设置 `data-theme` 的初始化脚本放在 `<head>` 内的小段脚本里，避免首屏闪烁。

## 8. 交互与动效

- 颜色/背景过渡 140~200ms，`ease`。
- 悬停变化要克制：只改浅灰底、文字色或边框色，不做放大、位移、发光。
- 卡片悬停不做 `translateY` 位移。
- 对话框、下拉面板之外的区域不加动画。
- 键盘聚焦使用 `:focus-visible`，不要用默认粗黑 outline；输入控件聚焦用蓝色边框。

## 9. 实现位置

| 位置 | 内容 |
|---|---|
| `demo/index.html` | 当前设计语言的参考实现，颜色变量、组件样式以此为准 |
| `static/css/app.css` | 正式页面样式，直接迁移 `demo/index.html` 中的变量和组件规则 |
| `docs/frontend-pages.md` | 页面结构与功能设计（其中旧的深色侧栏、胶囊等描述以本文为准） |

### 与旧设计的差异

`docs/frontend-pages.md` 中早期写的以下内容已作废：

- 深色侧边栏 `#1f2937` → 改为白色侧边栏
- 药丸按钮 / 药丸 chip / 头像 / 图标卡片 → 按本文规则替换
- 卡片阴影 → 去掉
- 统一灰底白卡 → 改为白底灰卡（背景白、卡片灰）
