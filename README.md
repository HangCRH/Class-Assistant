# ClassMate 班级助手

课程项目（4 人小组）。后端 Flask + SQLite，前端原生 HTML/CSS/JS，不使用前端框架。

## 功能

- **加权点名**：按“欠点度”加权抽取。被点次数少的学生权重更高，避免一学期抽不到；同时带记忆窗口，防止连着点同一个人。
- **作业统计**：未交 / 迟交 / 已交三态记录，连续多次未交的学生自动进入预警名单。
- **成绩分析**：各项成绩加权求总评（缺项自动剔除并重算分母），竞赛排名，分数段分布，及格率与优秀率。

## 运行

Windows 上请用 `py` 启动器，不要用 `python`——部分机器上的 `python` 是 Microsoft Store 的占位程序，运行会直接报错。

```powershell
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
py seed.py        # 生成演示数据
py app.py         # 启动后访问 http://127.0.0.1:5000
```

依赖只有 Flask 一个，其余全部使用标准库（`sqlite3`、`csv`、`random`）。

## 目录

```
app.py            Flask 入口与路由
db.py             数据库连接（sqlite3）
schema.sql        建表语句
seed.py           生成演示数据
services/
  rollcall.py     加权点名算法
  homework.py     作业统计与预警
  stats.py        成绩加权与统计
templates/        页面模板
static/css/       样式
static/js/        页面脚本
docs/             设计文档与开发记录
```

## 说明

- 演示数据为随机生成的假名单，不包含任何真实姓名、学号、班级。
- `*.db` 不入库，首次运行由 `seed.py` 生成，可随时删除重建。
- 本项目为课程作业，未附加开源许可证。

## 当前进度

骨架阶段：目录、`.gitignore`、本文件已就绪，业务代码尚未提交。
