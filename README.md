# 新豆瓣：基于 PostgreSQL 的影音书评分与兴趣社区系统

当代数据管理系统第二次大作业（2026 autumn）

- 姓名：李雨霏
- 学号：10245501454
- GitHub 仓库：https://github.com/lyf-666666/ecnu-db-pj2-douban

这是一个简化版的“新豆瓣”系统：用户可以浏览和检索作品，注册登录后给作品标记状态、打 1~5 星、写短评、给短评点赞、创建片单、关注其他用户并查看关注动态。所有业务数据都存放在 PostgreSQL 中，没有使用 MySQL、SQLite、MongoDB 等其他数据库，也没有套用现成的社区/影视站源码。

示例数据来自豆瓣 Top250 公开页面和豆瓣移动端公开 JSON 接口，只爬取了 12 部电影、每部 6 条公开短评，清洗后全部导入 PostgreSQL。爬虫和清洗脚本都在仓库里。

---

## 1. 技术栈

- 数据库：PostgreSQL 14（本地安装或 Docker 均可）
- 后端：Python 3.10+、Flask 3、psycopg2（直接写 SQL，没有使用 ORM）
- 前端：原生 HTML / CSS / JavaScript，单页极简界面
- 测试：pytest，通过 Flask test client 直接调用接口并验证真实 PostgreSQL 数据
- 数据采集：requests，豆瓣公开页面 / 公开 JSON 接口

## 2. 目录结构

```
ecnu-db-pj2-douban/
├── app/
│   ├── __init__.py             Flask 应用工厂、错误处理
│   ├── config.py               配置（读取 .env）
│   ├── db.py                   psycopg2 连接与游标封装
│   ├── auth.py                 登录态、装饰器、序列化辅助
│   ├── routes/
│   │   ├── auth.py             注册、登录、退出
│   │   ├── works.py            作品浏览/检索/榜单/详情、状态标记、评分
│   │   ├── reviews.py          短评 CRUD、短评点赞
│   │   ├── lists.py            片单及片单条目
│   │   └── social.py           关注/粉丝、关注动态、个人记录
│   ├── templates/index.html    极简前端页面
│   └── static/                 前端样式与脚本
├── crawler/
│   ├── crawl_douban.py         豆瓣公开数据爬虫
│   └── clean_data.py           清洗、去重、生成 data/works_clean.json
├── data/
│   ├── raw/douban_raw.json     爬取的原始数据
│   └── works_clean.json        清洗后的示例数据（导入数据库用）
├── database/
│   └── schema.sql              建表、约束、索引、触发器、视图
├── scripts/
│   ├── init_db.py              执行 schema.sql + 导入示例数据
│   └── import_data.py          清洗数据导入 PostgreSQL
├── tests/
│   ├── conftest.py             测试数据库初始化与夹具
│   └── test_api.py             14 组接口与数据库约束测试
├── docs/
│   ├── 01-数据库设计.md        数据库设计文档（含 ER 图与表结构说明）
│   ├── 02-测试用例.md          测试步骤、输入、预期与实际结果
│   ├── 03-AI使用日志.md        AI 使用日志与总结
│   └── 04-项目报告.md          项目完成报告（正文与提交 PDF 对应）
├── docker-compose.yml          可选：用 Docker 启动 PostgreSQL
├── requirements.txt
├── .env.example
├── run.py
└── README.md
```

## 3. 本地运行步骤

### 3.1 准备 PostgreSQL

**方式 A：本机已安装 PostgreSQL（推荐）**

1. 启动 PostgreSQL 服务。
2. 创建数据库：

```powershell
psql -U postgres -c "CREATE DATABASE douban_db ENCODING 'UTF8';"
```

**方式 B：使用 Docker**

```powershell
docker compose up -d
```

`docker-compose.yml` 会启动一个 `postgres:14` 容器，数据库名 `douban_db`，用户名和密码都是 `postgres`，端口 5432。

### 3.2 安装 Python 依赖

```powershell
python -m pip install -r requirements.txt
```

### 3.3 配置环境变量

复制 `.env.example` 为 `.env`，按本机情况修改：

```powershell
copy .env.example .env
```

`.env` 示例：

```dotenv
DATABASE_URL=postgresql://postgres:postgres@127.0.0.1:5432/douban_db
SECRET_KEY=replace-with-your-own-secret
PORT=5000
FLASK_DEBUG=0
```

如果本机 postgres 用户的密码不是 `postgres`，把 `DATABASE_URL` 里的密码改掉即可。

### 3.4 初始化表结构并导入示例数据

```powershell
python scripts/init_db.py
```

这一步会：

1. 执行 `database/schema.sql`，重建 11 张表、2 个视图、统计触发器、`updated_at` 触发器和所有索引；
2. 读取 `data/works_clean.json`，导入 12 部作品、14 个标签、62 个种子用户、72 条初始评分与 72 条初始短评，以及 2 个演示账号、1 个演示片单和 1 条关注关系；
3. 输出评分统计一致性检查结果（应为“通过”）。

> 注意：`init_db.py` 会重建表，重复执行会清空已有业务数据，这是为了方便课程演示和重置环境。

### 3.5 启动服务

```powershell
python run.py
```

打开 <http://127.0.0.1:5000> 即可使用。

演示账号（`init_db.py` 创建）：

| 用户名 | 密码 | 说明 |
|---|---|---|
| `demo1` | `demo123456` | 已创建演示片单，并关注了 demo2 |
| `demo2` | `demo123456` | 可用于被 demo1 关注、演示粉丝列表 |

爬取短评的原始作者以 `douban_<source_user_id>` 形式保存为种子用户，只用于展示初始短评，未设置可登录口令。也可以在页面上直接注册新账号体验全部功能。

## 4. 主要功能

- **作品浏览与检索**：作品列表、按名称关键词搜索、按标签筛选、作品详情（基本信息、标签、平均分、评分人数、1~5 星分布、全部短评）
- **账号**：注册、登录、退出、查看个人记录
- **状态标记**：想看 / 在看 / 看过，同一用户对同一作品只保留一个状态
- **评分**：1~5 星整数，同一用户对同一作品只能有一条评分；支持修改、删除；`works.rating_avg` 与 `works.rating_count` 由 PostgreSQL 触发器在同一事务中同步更新
- **短评**：发表、修改、删除自己的短评，作品详情展示所有用户短评；同一用户对同一作品一条短评
- **短评点赞**：点赞 / 取消点赞，不能重复点赞，显示点赞总数
- **榜单**：按站内平均分排序的高分榜单
- **片单**：创建片单、填写名称和简介、加入作品并填写推荐语、移除作品、删除片单，可查看所有用户的片单
- **关注与动态**：关注 / 取消关注、关注列表与粉丝列表、关注用户最近发表的评分和短评动态
- **权限**：只能修改/删除自己的评分、短评、片单，未登录只能浏览公开内容

## 5. 数据爬取与清洗

爬虫只访问豆瓣公开页面和公开接口：

```powershell
python crawler/crawl_douban.py --limit 12 --comments 12 --delay 0.5
python crawler/clean_data.py
```

- `crawl_douban.py`：从豆瓣电影 Top250 列表页取 subject id，再调用移动端公开 JSON 接口获取电影详情和热门短评；请求之间有随机延时，不登录、不绕过验证码。
- `clean_data.py`：清洗标题/简介/短评中的空白和换行，过滤非法年份、空短评和非法评分，按用户去重，每部作品最多保留 6 条初始短评，输出 `data/works_clean.json`。
- 当前仓库中的 `data/raw/douban_raw.json` 和 `data/works_clean.json` 就是按上述脚本生成的 12 部电影示例数据。

## 6. 运行测试

测试会自动创建并重建 `douban_test` 数据库，不会动 `douban_db` 的演示数据。默认连接：

```text
postgresql://postgres:postgres@127.0.0.1:5432/douban_test
```

如果与你的本机配置不同，设置环境变量 `TEST_DATABASE_URL`：

```powershell
$env:TEST_DATABASE_URL="postgresql://postgres:你的密码@127.0.0.1:5432/douban_test"
pytest -v
```

当前测试结果：**14 passed**（覆盖示例数据查询、注册登录、搜索与标签筛选、评分 CRUD 与统计触发、短评 CRUD、短评点赞、数据库约束、状态标记、个人记录、片单、关注与动态、权限和错误处理）。

## 7. 文档

- [数据库设计文档](docs/01-数据库设计.md)：业务实体、ER 图、11 张表的完整字段说明、拆表理由、约束与索引说明、平均分/评分人数的同步方案
- [测试用例](docs/02-测试用例.md)：测试环境、14 组自动测试的步骤、输入、预期输出与实际结果
- [AI 使用日志](docs/03-AI使用日志.md)：工具、提示词、AI 结果、我的修改以及 AI 使用总结
- [项目报告](docs/04-项目报告.md)：项目目标、系统设计、核心 API、PostgreSQL 设计要点、测试结果与问题解决

## 8. 已知限制

- 前端只做功能演示，界面比较简洁，没有做分页、图片上传和响应式精修。
- 初始数据只有 12 部电影，每部 6 条种子短评，评分统计的样本量较小；重复执行爬虫可以自行扩充数据。
- 种子用户（`douban_*`）不可登录，仅用于保留公开短评的作者信息。
- 登录态使用 Flask 签名 Cookie 保存，重启服务不影响登录；没有做 CSRF token、找回密码、邮箱验证等生产能力。
- 片单名称在同一用户下允许重名，未加唯一约束。
- 爬虫不抓取登录后才能看到的长评、完整评论列表和图片，只保留课程演示需要的公开字段。
