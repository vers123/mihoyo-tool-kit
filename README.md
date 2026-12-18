# 米游社工具箱 / miHoYo ToolKit

> 米游社 / 微博 / 米哈游四站点新闻数据抓取与提取工具 · CLI 与 GUI 双模式

[![Python](https://img.shields.io/badge/Python-3.11%2B-blue?logo=python&logoColor=white)](https://www.python.org/)
[![Playwright](https://img.shields.io/badge/Playwright-1.40%2B-45ba4b?logo=playwright&logoColor=white)](https://playwright.dev/)
[![PySide6](https://img.shields.io/badge/PySide6-6.5%2B-41CD52?logo=qt&logoColor=white)](https://www.qt.io/)
[![License](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Version](https://img.shields.io/badge/version-3.3.1-green)](CHANGELOG.md)

**[快速开始](#快速开始)** ·
**[功能列表](#功能列表)** ·
**[CLI 参数](#cli-非交互参数)** ·
**[GUI 界面](#gui-界面)** ·
**[配置说明](#配置说明)** ·
**[目录结构](#数据与目录结构)** ·
**[公开 API](#公开-api-与版本策略)** ·
**[构建打包](#构建与打包)**

[中文](#中文文档) / [English](#english-docs)

> **免责声明**：本项目仅用于学习与技术研究，不包含、不分发任何游戏资源或数据；与米哈游（miHoYo / HoYoverse）及其关联公司无任何关系。

---

## ✨ 核心特性

- **API 优先 + 浏览器回退** — 新闻走 httpx 直连 `content_v2_user` API，失败自动回退
  Playwright 拦截，再回退 HAR 文件，三重保障数据完整性
- **统一 SQLite 存储** — 所有抓取结果（新闻 / 发帖 / 微博 / 教程 / 图鉴）统一落库
  `data/toolkit.db`，唯一索引幂等去重，WAL 并发读写
- **pydantic-settings 配置** — `config.toml` 强类型配置，支持环境变量覆盖
  （`MIHOYO_` 前缀 + `__` 嵌套分隔符）
- **装饰器命令注册器** — `@registry.register(...)` 声明式注册，交互菜单与 GUI 共享命令清单
- **Qt MVC 图形界面** — PySide6 Model/View/Controller + QThread Worker，左导航 +
  内容区 + 底部全局日志，自动跟随系统深浅色主题，游戏字体主题化
- **分层架构** — core / scrapers / extractors / exporters / cli / gui / utils 职责清晰，易于扩展
- **工程质量** — ruff（lint + format）、mypy 渐进式类型检查、pytest 三层测试（覆盖率 ≥80%）
- **构建打包** — PyInstaller EXE / Docker 双模式 / GitHub Actions CI
- **增量更新** — 数据库唯一索引天然去重，`stop_on_existing` 命中即提前终止
- **Firefox 免登录 & HAR 回退** — 读取 Firefox Cookie 自动注入；接口失效时指引/加载，
  浏览器回退时自动录制 HAR；启动时按日期自动清理旧 HAR（`--har` / GUI 页面可手动更新）

---

## 中文文档

### 快速开始

```bash
# 1. 克隆项目
git clone https://github.com/vers123/mihoyo-tool-kit.git
cd mihoyo-tool-kit

# 2. 创建并激活虚拟环境
python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # macOS / Linux

# 3. 安装（可编辑安装 + 全部可选依赖）
pip install -e ".[dev,pinyin,excel,icon]"

# 4. 安装 Playwright 浏览器
playwright install chromium

# 5. 运行（三选一）
mihoyo-toolkit                # CLI 交互菜单（已安装的入口脚本）
python -m mihoyo_toolkit      # 等价的模块方式
mihoyo-toolkit --gui          # GUI 图形界面（或 python -m mihoyo_toolkit --gui）
```

> 源码运行也可直接用根级入口：`python run.py --gui`。

### 功能列表

CLI 模式启动后输入对应序号执行功能，输入 `0` 退出；GUI 模式通过左侧导航栏选择功能组。
共 **10 个分组、50 项功能**。

#### 米游社用户（4 项）

| 序号 | 功能 | 说明 |
| :---: | ------ | ------ |
| 1 | 抓取用户发帖主页 | 抓取米游社用户发帖主页并落库 |
| 2 | 增量抓取用户发帖 | 仅抓取新发帖，遇到已存在记录提前终止 |
| 3 | 提取用户发帖时间 | 从数据库导出用户发帖时间到 TXT |
| 4 | 增量提取用户发帖 | 增量导出用户发帖时间到 TXT |

#### 原神新闻（4 项）

| 序号 | 功能 | 说明 |
| :---: | ------ | ------ |
| 5 | 抓取新闻页面 | 抓取原神新闻页面并落库（约 4637 条） |
| 6 | 增量抓取新闻 | 增量抓取原神新闻并落库 |
| 7 | 提取新闻数据 | 导出原神新闻数据为 TXT |
| 8 | 增量提取新闻 | 增量导出原神新闻数据为 TXT |

#### 原神英文版新闻（4 项）

| 序号 | 功能 | 说明 |
| :---: | ------ | ------ |
| 9 | 抓取新闻页面 | 从 genshin.hoyoverse.com 抓取英文版新闻（约 2163 条） |
| 10 | 增量抓取新闻 | 增量抓取原神英文版新闻并落库 |
| 11 | 提取新闻数据 | 导出原神英文版新闻数据为 TXT |
| 12 | 增量提取新闻 | 增量导出原神英文版新闻数据为 TXT |

#### 绝区零新闻（4 项）

| 序号 | 功能 | 说明 |
| :---: | ------ | ------ |
| 13 | 抓取新闻页面 | 抓取绝区零新闻页面并落库（约 1554 条） |
| 14 | 增量抓取新闻 | 增量抓取绝区零新闻并落库 |
| 15 | 提取新闻数据 | 导出绝区零新闻数据为 TXT |
| 16 | 增量提取新闻 | 增量导出绝区零新闻数据为 TXT |

#### 星穹铁道新闻（4 项）

| 序号 | 功能 | 说明 |
| :---: | ------ | ------ |
| 17 | 抓取新闻页面 | 抓取星穹铁道新闻页面并落库（约 792 条） |
| 18 | 增量抓取新闻 | 增量抓取星穹铁道新闻并落库 |
| 19 | 提取新闻数据 | 导出星穹铁道新闻数据为 TXT |
| 20 | 增量提取新闻 | 增量导出星穹铁道新闻数据为 TXT |

#### 其他抓取（7 项）

| 序号 | 功能 | 说明 |
| :---: | ------ | ------ |
| 21 | 抓取角色图鉴页面 | 抓取米游社角色图鉴页面并落库 |
| 22 | 抓取单个教程页面 | 抓取指定教程详情页并落库角色数据（需输入教程 ID） |
| 23 | 批量抓取教程目录 | 从教程目录页提取链接并批量抓取 |
| 24 | 提取教程数据 | 解析教程 HTML 并导出角色数据 |
| 25 | 提取图鉴图片链接 | 从图鉴 HTML 提取图片链接并落库 |
| 26 | 抓取自定义网站 | 抓取任意 URL 并保存 HTML |
| 27 | 模型下载 | 下载角色模型资源 |

#### 微博（4 项）

| 序号 | 功能 | 说明 |
| :---: | ------ | ------ |
| 28 | 抓取微博用户主页 | 抓取微博用户主页并落库 |
| 29 | 增量抓取微博 | 仅抓取新微博，遇到已存在记录提前终止 |
| 30 | 提取微博数据 | 从数据库导出微博数据到 TXT |
| 31 | 增量提取微博数据 | 增量导出微博数据到 TXT |

#### 系统工具（9 项）

| 序号 | 功能 | 说明 |
| :---: | ------ | ------ |
| 32 | 查看备份文件 | 列出各数据源的备份文件 |
| 33 | 恢复备份数据 | 从备份文件恢复数据 |
| 34 | 查看当前配置 | 打印关键配置项 |
| 35 | 修改配置 | 交互修改 `config.toml` 中的常用字段 |
| 36 | 重新加载配置 | 清除缓存并重新读取 `config.toml` |
| 37 | 系统信息 | 打印运行环境与数据库统计 |
| 38 | 数据迁移工具 | 检查并按需迁移旧版 (v1) 数据目录 |
| 39 | 清理缓存 | 删除 `__pycache__` / `*.pyc` / 日志 / 构建与质量工具缓存（需 YES 确认） |
| 40 | 更新 HAR 文件 | 清理 `har/` 中日期较旧的 HAR，列出各站点当前生效文件 |

#### 数据导出（4 项）

| 序号 | 功能 | 说明 |
| :---: | ------ | ------ |
| 41 | 导出新闻到 Excel | 从 SQLite 导出四站点新闻到 `output/news.xlsx`（每站点一 sheet） |
| 42 | 导出 RSS Feed | 从 SQLite 生成 RSS 2.0 到 `output/news_feed.xml` |
| 43 | 导出 JSON Feed | 从 SQLite 生成 JSON Feed v1.2 到 `output/news_feed.json` |
| 44 | TXT 过滤 | 按关键词匹配提取行，支持精准/模糊匹配与时间排序 |

#### 活动页（6 项）

| 序号 | 功能 | 说明 |
| :---: | ------ | ------ |
| 45 | 抓取活动页 | 实时抓取配置中启用的活动页（Playwright 拦截接口） |
| 46 | 抓取指定活动页 | 输入一个或多个活动 ID 实时抓取，并逐活动汇总 |
| 47 | 重新导出活动页 | 从 SQLite 重新生成活动的 TXT / HTML（离线，不联网） |
| 48 | 查看活动清单 | 列出配置、数据来源、抓取时间与章节/资源统计 |
| 49 | 从 HAR 离线导入活动页 | 显式选择 HAR 文件，严格按活动 ID/域名匹配后解析落库 |
| 50 | 修复活动资源元数据 | 先备份数据库，再按本地资源文件重算路径/哈希/字节数 |

### CLI 非交互参数

除交互菜单外，`mihoyo-toolkit` 支持非交互执行（适合脚本 / Docker / CI）：

| 参数 | 取值 / 类型 | 说明 |
| ------ | ------ | ------ |
| `--fetch {genshin,genshin_en,zzz,starrail,all}` | 抓取 | 非交互抓取新闻（API 直连，不启动浏览器），`all` 逐站点增量抓取 |
| `--export-excel` | 开关 | 导出新闻到 Excel |
| `--export-feed {rss,json}` | 导出 | 导出 RSS / JSON Feed |
| `--count` | 开关 | 显示 SQLite 中各游戏新闻条数 |
| `--filter` | 开关 | 运行 TXT 过滤（交互式选择文件与关键词） |
| `--migrate` | 开关 | 运行旧版数据迁移检查 |
| `--clean` | 开关 | 清理缓存（`__pycache__` / 构建产物 / `logs/*.log` / dev 缓存） |
| `--yes` | 开关 | 配合 `--clean` 跳过确认（构建脚本使用） |
| `--har` | 开关 | 检查并更新 HAR：清理旧 HAR 并列出各站点当前生效文件 |
| `--event {ID[,ID...],all}` | 抓取 | 实时抓取活动页（`[[sources.events]]` 中的活动 ID，可逗号分隔多个），有失败时退出码为 1 |
| `--http` | 开关 | 配合 `--event`：不启动浏览器，仅用 `MIHOYO_EVENT_TOKEN` 直连接口 |
| `--event-har ID HAR` | 离线导入 | 显式把 HAR 中匹配当前活动的接口响应解析并落库（不联网，来源标记为 `har`） |
| `--event-repair` | 修复 | 先备份数据库，再用本地资源文件修复活动资源元数据（显式执行） |
| `--gui` | 开关 | 启动图形界面 |
| `--version` | 开关 | 打印版本号（纯查询，不创建目录） |

```bash
# 示例
mihoyo-toolkit --fetch all --export-excel --count
mihoyo-toolkit --export-feed rss
mihoyo-toolkit --clean --yes
mihoyo-toolkit --har
mihoyo-toolkit --event e20261204album
mihoyo-toolkit --event e20261204album --http
mihoyo-toolkit --event-har e20261204album event.har
mihoyo-toolkit --event-repair
mihoyo-toolkit --version
```

> `build.ps1 clean` / `build.sh clean` 已委托给 `python run.py --clean --yes`，
> 清理规则只在 CLI 维护一份。

### GUI 界面

GUI 采用 **PySide6** 框架，遵循 **MVC** 分层：

- **View** — `gui/pages/` 各功能页面（`BasePage` 提供统一的任务调度、进度条与结果表格）
- **Model** — `gui/models.py`（`GenericTableModel` / `NewsTableModel` / `MatchResultModel`）
- **Controller** — `gui/controllers.py`（`TaskController` 后台任务调度、`SystemController` 系统服务门面）
- **Worker** — `gui/workers.py`（`TaskWorker`，QThread + 信号，重定向 stdout/stderr 并按行转发）

**布局与特性：**

- **官网风视觉**：配色与控件样式参考 [mihoyo.com](https://www.mihoyo.com/)（主色 `#3778e5`、
  页面底 `#f8f9fb`、分割线 `#e6e7eb`、圆角与留白规范）；顶部品牌栏 + 左侧导航 +
  右侧内容区 + 底部全局日志面板（`QSplitter` 可拖拽）
- **首页卡片入口**：启动落在「首页」，以卡片网格展示各功能分组的说明与动作数，
  点击卡片直达对应页面
- **三态主题**：顶栏右侧分段控件切换「跟随系统 / 浅色 / 深色」，选择持久化到
  `data/ui_state.json`（工作区内，不写注册表）；浅色/深色均使用官网令牌
- **12 个导航项**（不含首页）：米游社用户、原神新闻、原神英文版新闻、绝区零新闻、
  星穹铁道新闻、其他抓取、微博、系统工具、更新 HAR 文件、数据导出、TXT 过滤、活动页
- **思源黑体主字体**：全局界面字体使用思源黑体 CN（Source Han Sans CN），中文字形统一
- **游戏字体主题化**：导航项使用各游戏专属字体（原神 Teyvat-Black、绝区零 ZZZ-System、
  星穹铁道 Star-Rail-Neue）
- **异步任务执行**：抓取 / 提取 / 导出 / 过滤在后台线程运行，界面不卡顿
- **进度条 + 停止按钮**：支持协作式取消（下次输出即中断）
- **全局日志**：页面输出统一汇总到底部面板，并同步写入 `logs/gui.log`
- **HAR 文件管理页**：表格展示各站点 HAR 目录、当前生效文件、保存时间、大小与
  **页面网址**，支持一键清理旧文件（「更新 HAR」）、打开 HAR 目录与
  「打开站点页面」（双击行同样可打开）
- **配置编辑**：系统工具页支持文本编辑 `config.toml`

```bash
mihoyo-toolkit --gui      # 或 Python: python -m mihoyo_toolkit --gui
```

#### 界面预览

| 首页（浅色） | 首页（深色） |
| --- | --- |
| ![首页浅色](docs/screenshots/after/gui-home-light.png) | ![首页深色](docs/screenshots/after/gui-home-dark.png) |

| 功能页（浅色） |
| --- |
| ![新闻页浅色](docs/screenshots/after/gui-news-light.png) |

> 截图由 `python scripts/render_gui_screenshots.py --out docs/screenshots/after`
> 在 offscreen 平台生成，可用于视觉回归对比（`docs/screenshots/before/` 为改版前基线）。

#### 字体资源

全局界面字体为思源黑体 CN（Source Han Sans CN，Regular / Bold），位于
`resources/font/SourceHanSansCN/`，启动时注册并应用为 `QApplication` 字体；
文件缺失时自动回退到系统字体。

`resources/font/` 另包含三款游戏的专属字体（每款提供 ttf / otf / woff2）：

| 游戏 | 字体 | GUI 用途 |
| ------ | ------ | ------ |
| 原神 | Teyvat-Black | 原神导航项标题字体 |
| 原神 | Deshret-Inscription / Font-Ainee / Inazuma-Brush / Khaenriah-Sun / Sumeru-Scribe | 装饰文字 |
| 绝区零 | ZZZ-System | 绝区零导航项标题字体 |
| 绝区零 | ZZZ-A | 绝区零正文字体 |
| 星穹铁道 | Star-Rail-Neue | 星穹铁道导航项标题字体 |
| 星穹铁道 | Xianzhou-Seal | 装饰文字 |

> 游戏字体来源：[HoYo-Glyphs](https://github.com/SpeedyOrc-C/HoYo-Glyphs) · 仅供非商业用途，字体文件未做修改。完整许可见 `resources/font/LICENSE`。
> 思源黑体采用 SIL Open Font License 1.1，许可见 `resources/font/SourceHanSansCN/LICENSE.txt`。

### 配置说明

配置文件：`config.toml`（由 **pydantic-settings** 加载为强类型对象）。

```toml
[app]
mode = "cli"          # cli | gui
# 版本号不在此配置：唯一来源是 pyproject.toml

[fetch]
headless = true       # 浏览器后台运行
wait_seconds = 3      # 页面额外等待秒数
timeout = 120000      # 超时（毫秒；API 直连与浏览器共用）
max_scroll_attempts = 500   # 滚动加载硬上限，防页面无限增长死循环

[retry]
max_attempts = 3
delay = 2.0

[incremental]
enabled = true
stop_on_existing = true   # 命中已存在数据即终止
merge_data = true

[backup]
enabled = true
max_backups = 10

[cookies]
use_firefox = true    # 读取 Firefox cookie 免登录

[har]
auto_update = true          # 浏览器回退时自动录制 HAR
max_files = 3               # 每个抓取器保留的自动 HAR 数量
cleanup_on_startup = true   # 启动时自动清理旧 HAR（保留日期最新的）
keep_files = 1              # 每个 HAR 目录保留的自动 HAR 数量（最新优先；另保留最新手动 HAR）

[logging]
level = "INFO"              # DEBUG / INFO / WARNING / ERROR / CRITICAL
max_bytes = 5242880         # 单个日志文件上限（字节），0 表示不轮转
backup_count = 3            # 保留历史日志份数

[sources.user]
# 米游社用户 UID，默认为原神官方账号；也可用环境变量 MIHOYO_SOURCES__USER__URL 覆盖
url = "https://www.miyoushe.com/ys/accountCenter/postList?id=75276539"

[sources.weibo]
url = "https://weibo.com/u/6593199887"

# [sources.baike] / [sources.news.genshin|genshin_en|zzz|starrail] ... 详见 config.toml
```

> 旧配置里残留的 `[app].version` 会被静默忽略（pydantic `extra="ignore"`），无需手工删除。

#### 环境变量覆盖

所有设置均可用环境变量覆盖，前缀 `MIHOYO_`，嵌套字段用双下划线 `__`：

```bash
MIHOYO_FETCH__HEADLESS=false          # 等价 [fetch].headless = false
MIHOYO_RETRY__MAX_ATTEMPTS=5          # 等价 [retry].max_attempts = 5
MIHOYO_SOURCES__USER__URL="..."       # 覆盖嵌套来源 URL
```

**加载优先级：** `init 参数 > 环境变量 > config.toml 文件`。

路径类环境变量：

| 变量 | 作用 |
|---|---|
| `MIHOYO_HOME` | 覆盖工作区根目录（显式设置但不可写时启动报错，不会静默搬家） |
| `MIHOYO_DATA_DIR` | 只覆盖数据目录（`data/`） |
| `MIHOYO_TEMP_DIR` | 覆盖临时根（默认系统 Temp；本项目临时文件都在其下的 `mihoyo-toolkit-*` 子目录） |

完整约定见 [`docs/standard-paths.md`](docs/standard-paths.md)：可写区域、只读区域、
外部文件「先复制再处理」流程与权限审计脚本。

### 数据与目录结构

```text
mihoyo-tool-kit/
├── pyproject.toml              # 可安装包声明 + ruff/mypy/pytest/coverage 配置
├── config.toml                 # 强类型配置文件（pydantic-settings）
├── run.py                      # PyInstaller 根级入口垫片（src/ layout 适配）
├── app.spec                    # PyInstaller spec
├── version_info.txt            # Windows 版本元数据
├── build.ps1 / build.bat / build.sh   # 构建脚本
├── Dockerfile                  # Docker（cli / full 双模式）
├── .github/                    # CI：build.yml（主流水线）/ e2e.yml（手动端到端）
├── docs/
│   ├── create-plan.md          # 角色模型抓取计划（模型下载运行时输入）
│   └── standard-paths.md       # 路径 / 临时文件 / 权限规范
├── scripts/
│   ├── workspace_audit.py      # 工作区权限与可写性审计（只读）
│   └── render_gui_screenshots.py  # GUI 截图（视觉回归基准）
├── src/
│   └── mihoyo_toolkit/         # 包体（src/ layout）
│       ├── __init__.py         # 版本元信息（__version__ 由 pyproject.toml 解析）
│       ├── _version.py         # 版本解析（源码 pyproject / 安装元数据 / 占位值）
│       ├── __main__.py         # 双模式入口：CLI / --gui
│       ├── py.typed            # 类型标记
│       ├── core/               # 配置 / 路径 / 存储 / 模型 / 异常
│       │   ├── config.py       #   pydantic-settings 配置
│       │   ├── paths.py        #   PathManager 单例（根探测 / 降级）
│       │   ├── temp.py         #   临时目录（系统 Temp + temp_workspace）
│       │   ├── storage.py      #   统一 SQLite 存储层
│       │   ├── models.py       #   pydantic v2 数据模型
│       │   └── exceptions.py   #   异常层级
│       ├── scrapers/           # 抓取层
│       │   ├── base.py         #   抓取器基类（API 拦截 + HAR 回退）
│       │   ├── browser.py      #   Playwright 会话封装
│       │   ├── config.py       #   ScrapeConfig
│       │   ├── api_client.py   #   content_v2_user API 客户端（httpx）
│       │   ├── news/           #   四站点新闻抓取（base + 4 子类）
│       │   ├── events/         #   活动页抓取：base / album / HTTP / HAR 离线导入 / 持久化
│       │   ├── user.py / weibo.py / baike.py / tutorial.py
│       │   └── custom.py / model_downloader.py
│       ├── extractors/         # 提取层（读库 → 导出 TXT）
│       │   ├── news/           #   新闻提取（base + 4 子类）
│       │   └── posts.py / weibo.py / images.py / tutorial.py
│       ├── exporters/          # 导出层
│       │   ├── excel_writer.py #   Excel 导出
│       │   └── feed.py         #   RSS / JSON Feed
│       ├── cli/                # 命令行
│       │   ├── registry.py     #   命令注册器
│       │   ├── commands.py     #   50 项命令定义
│       │   └── menu.py         #   交互式菜单
│       ├── gui/                # PySide6 MVC 图形界面
│       │   ├── main_window.py / models.py / controllers.py / nav.py
│       │   ├── workers.py / widgets.py / theme.py / fonts.py / paths.py
│       │   ├── ui_state.py     #   主题偏好持久化（data/ui_state.json）
│       │   └── pages/          #   各功能页面（含首页卡片页 home.py）
│       └── utils/              # 工具层
│           ├── logger.py       #   三类日志（单 handler + 轮转）
│           ├── fsio.py         #   原子写入 + 工作区边界校验
│           ├── retry_policy.py #   按当前配置构造重试策略
│           ├── har_loader.py   #   HAR 解析 / 回退
│           ├── cookie_loader.py#   Firefox Cookie（复制到临时区再读）
│           ├── backup_manager.py
│           ├── migration.py    #   旧版数据迁移
│           └── txt_filter.py   #   TXT 过滤
├── tests/                      # 三层测试（标记由 conftest 按目录自动添加）
│   ├── unit/                   #   单元测试（无外部依赖）
│   ├── integration/            #   集成测试（SQLite / 文件 IO / 子进程）
│   ├── e2e/                    #   真实网络端到端（默认跳过，需 MIHOYO_E2E=1）
│   └── fixtures/               #   样例 HAR / HTML / JSON
├── resources/                  # 字体 + 应用图标（必须提交）
│   ├── font/                   #   主中文字体（SourceHanSansCN）+ 游戏字体
│   └── icon/app.ico|app.png
├── data/                       # 运行期数据（自动创建，gitignore）
│   ├── toolkit.db              #   统一 SQLite 数据库
│   ├── html/                   #   抓取的 HTML（如 genshin_news.html）
│   ├── results/                #   提取导出（按来源分目录）
│   │   ├── genshin/zh-cn|en-us/   #   原神新闻（中文 / 英文）
│   │   ├── zzz/ · starrail/       #   绝区零 / 星穹铁道新闻
│   │   ├── user/ · weibo/         #   用户发帖 / 微博
│   │   ├── images/                #   图鉴图片链接
│   │   ├── tutorial/              #   教程角色数据 / 更新日志
│   │   └── filtered/              #   TXT 过滤结果
│   ├── models/                 #   下载的角色模型
│   └── backups/                #   自动备份
├── logs/                       # 日志（自动创建，gitignore）
├── har/                        # HAR 回退文件（自动创建，gitignore）
└── output/                     # 导出产物：news.xlsx / news_feed.xml|json
```

### 日志系统

运行时自动创建 `logs/`，日志按用途分为三类：

| 文件 | 内容 | 来源 |
| ------ | ------ | ------ |
| `logs/console.log` | 控制台全部输出 | `print()`、`stdout`/`stderr`（经 `_TeeStream` 镜像） |
| `logs/gui.log` | GUI 界面日志 | `append_gui_log()`，带时间戳；超限滚动为 `gui.log.1` |
| `logs/app.log` | 模块结构化日志 | 包级根 logger 的 `RotatingFileHandler`（按 `[logging]` 轮转） |

- `setup_console_log()` 用 `_TeeStream` 将 stdout/stderr 同时写终端与文件；
- `append_gui_log()` 供底部面板同步写入，已在消息内带时间戳时不重复添加；
- handler **只在包级根 logger `mihoyo_toolkit` 上装一次**，子模块 logger 通过
  `propagate` 汇总，避免重复行与多份文件句柄；
- 级别与轮转由 `[logging]` 配置（`level` / `max_bytes` / `backup_count`）；
- 文件 handler 延迟到首次写日志时才创建 `logs/`，因此 `--version` / `--help`
  这类纯查询不会留下任何目录。

### HAR 回退与 Firefox Cookie

**HAR 回退** — 当 API 直连与 Playwright 拦截均无数据时，程序打印分步指引，引导从
Firefox 导出 HAR 文件；将 HAR 放入 `har/{scraper_name}/` 后重新运行即可解析复用。

**HAR 自动更新** — Playwright 回退抓取时会自动把命中的 API 响应录制到对应目录
（`auto-YYYYmmdd-HHMMSS.har`），仅保留最新 `[har].max_files` 个；选择回退文件时优先
「最新且含 JSON 响应体」的 HAR，避免空录制遮蔽手动导出的有效文件。该行为由
`config.toml` 的 `[har].auto_update` 控制，且只对配置了 API 拦截的抓取器生效
（用户发帖 / 微博 / 四站点新闻），图鉴等纯 HTML 抓取器不录制。

**HAR 自动清理** — 启动时（CLI / GUI 均生效）检查 `har/`，按保存时间**每个目录保留最新
`[har].keep_files` 个自动录制文件**（默认 1 个），日期取自文件名内时间戳
（`auto-YYYYmmdd-HHMMSS` / `站点_Archive [yy-MM-dd HH-mm-ss]`），取不到时回退文件修改时间；
目录中**最新的手动导出 HAR 也始终保留**，避免自动录制的空 HAR 把它顶掉。该行为由
`[har].cleanup_on_startup` 控制。用户随时可以把新导出的 HAR 放进对应目录，然后执行
`mihoyo-toolkit --har`（或菜单「系统工具 → 更新 HAR 文件」、GUI「更新 HAR 文件」页）
即可清理旧文件并查看各站点当前生效的 HAR。

**更新 HAR 时的页面地址** — `--har` / 菜单命令的报告中，每个站点都会列出**用于导出 HAR 的
页面地址**（米游社用户页取 `[sources.user].url`，可自行替换 UID）；GUI「更新 HAR 文件」页的
表格同样带「页面网址」列，选中行后点击「打开站点页面」（或双击该行）即可在浏览器打开。
带 Cookie 访问该页面并滚动加载，再导出 HAR 放入对应目录即可。

| 抓取器 | HAR 目录 |
| ------ | ------ |
| 米游社用户发帖 | `har/user/` |
| 原神 / 原神英文版 / 绝区零 / 星穹铁道新闻 | `har/news_genshin/` · `har/news_genshin_en/` · `har/news_zzz/` · `har/news_starrail/` |
| 微博 | `har/weibo/` |
| 教程（中/英） | `har/tutorial/zh_cn/` · `har/tutorial/en_us/` |

**Firefox Cookie 免登录** — 在 Firefox 登录米游社 / 微博后，程序自动读取 Firefox 的
`cookies.sqlite` 并注入 Playwright，无需每次手动登录（由 `config.toml` 的
`[cookies].use_firefox` 控制）。

> 注意：**会话 Cookie 不进 `cookies.sqlite`**。例如活动页接口依赖的 `e_hk4e_token`
> 属于会话 Cookie，自动注入拿不到；请用环境变量 `MIHOYO_EVENT_TOKEN` 显式提供。

### 活动页抓取

`[[sources.events]]` 数组表可配置多个 `act.mihoyo.com` 活动页（2–5 个、同 album 结构），
每个活动按活动 ID 严格隔离接口响应、文件结果与数据库记录。
**实时抓取必须本次成功**，不会自动回退旧 HAR；登录态只接受环境变量
`MIHOYO_EVENT_TOKEN`（`e_hk4e_token` 的值），不再从 Firefox Cookie 隐式读取。

流程为「Playwright 打开页面 → 仅拦截当前活动域名+路径的 `/index` 与 `/chapter/list` →
解析 → 复用/下载资源 → 写 JSON / TXT / HTML → 在一个事务内替换该活动的 SQLite 快照」。

- 结果文件：`data/results/events/<活动ID>/`（`raw/*.json`、`meta.json`、`album.txt`、`album.html`）
- 图片 / 音频：`data/assets/events/<活动ID>/<章节ID>/`
- 数据库：`event_meta` / `event_chapters` / `event_assets`；每次落库以最新快照替换，
  已删除的章节/资源不会残留，`meta.json` 记录 `source`（`browser` / `http` / `har` / `legacy`）
- 资源复用：同一活动/章节/资源键、URL 未变且本地文件 SHA-256 与记录一致时跳过网络下载；
  仍保持单线程与 `0.2s` 间隔
- 性能与修复：`--event-repair` 会先备份数据库，再按本地文件重算路径/哈希/字节数
- 备份与迁移：启动时若旧库 schema 版本落后，会先在 `data/backups/` 在线备份，再执行
  无损 schema 迁移（`PRAGMA user_version=2`）；破坏性修复只走显式命令
- 兼容迁移：旧 `event_chapters` / `event_assets` 数据保留；缺少 `event_meta` 的旧库
  离线导出时回退读取旧 `meta.json`，来源标记为 `legacy`

```bash
# 实时浏览器拦截（需要 MIHOYO_EVENT_TOKEN）
export MIHOYO_EVENT_TOKEN=<e_hk4e_token 值>
mihoyo-toolkit --event e20261204album
mihoyo-toolkit --event e20261204album,e2027xxxx
# 不启动浏览器，仅用 MIHOYO_EVENT_TOKEN 直连接口
mihoyo-toolkit --event e20261204album --http
# 抓取全部启用的活动（有失败时退出码为 1，逐活动打印摘要）
mihoyo-toolkit --event all
# 显式离线导入 HAR：严格按活动 ID、api_host 与接口路径匹配
mihoyo-toolkit --event-har e20261204album path/to/event.har
# 显式修复本地资源元数据（先备份数据库）
mihoyo-toolkit --event-repair
```

### 公开 API 与版本策略

本项目遵循 [语义化版本 2.0.0](https://semver.org/lang/zh-CN/)。按规范第 1 条，
**公开 API 以本节声明为准**，只有以下五个面受版本号约束：

| 面 | 内容 |
| ------ | ------ |
| CLI 命令与参数 | 50 项命令的 `key` 与分组、`--fetch` / `--export-feed` / `--har` / `--event*` 等参数取值 |
| Python 包 API | `core` / `scrapers` / `extractors` / `exporters` / `cli` / `gui` / `utils` 各自 `__all__` 列出的符号 |
| 配置格式 | `config.toml` 小节与字段、`MIHOYO_*` 环境变量与加载优先级 |
| 数据与目录约定 | `data/toolkit.db` 表结构、`data/html/{game}_news.html`、`data/results/<来源>/*.txt`、`output/*`、`logs/*`、`har/*` |
| GUI 导航结构 | 由命令注册表派生的导航分组与顺序 |

未列入的模块与字段均视为内部实现。版本号规则：破坏上表任一面 → **MAJOR**；
向后兼容地新增（新命令、新配置项、新公开符号，或内部架构重大改进）→ **MINOR**；
向后兼容的修复与文档 → **PATCH**。已发布版本的内容不再修改。

### 构建与打包

#### Windows EXE（PyInstaller）

```powershell
.\build.ps1 deps            # 安装依赖 + Playwright 浏览器
.\build.ps1 exe-onedir      # 文件夹模式（推荐，启动快）
.\build.ps1 exe-onefile     # 单文件模式
```

产物位于 `dist/`（已含应用图标与版本信息）。EXE **不打包** Playwright 浏览器，
首次运行前需 `playwright install chromium`。

#### Docker

```bash
# CLI 模式（轻量：仅 API/CLI 依赖）
docker build -t mihoyo-toolkit .
docker run --rm -v $PWD/data:/app/data mihoyo-toolkit --fetch all --export-excel

# 完整模式（含 Playwright + PySide6；GUI 需 X11 转发）
docker build --build-arg MODE=full -t mihoyo-toolkit:full .
```

> 项目为 src/ layout，镜像内通过 `pip install -e .` 注册包与入口点（详见 Dockerfile 注释）。

#### 构建脚本命令

| 命令 | 说明 |
| ------ | ------ |
| `build.ps1 deps` | 安装依赖（`pip install -e ".[dev,pinyin,excel,icon]"` + Playwright chromium） |
| `build.ps1 test` | 运行 `pytest --cov --cov-report=term-missing` |
| `build.ps1 lint` | `ruff check .` + `ruff format --check .` |
| `build.ps1 type` | `mypy` 类型检查 |
| `build.ps1 exe-onefile` / `exe-onedir` | 打包单文件 / 文件夹模式 EXE |
| `build.ps1 docker` | 构建 Docker 镜像 |
| `build.ps1 clean` | 清理缓存（需输入 YES 确认） |
| `build.ps1 all` | `deps + lint + type + test + exe-onedir` |

`build.bat` 为 cmd 包装器，`build.sh` 为 Linux/macOS 等价实现。

#### CI

GitHub Actions（`.github/workflows/build.yml`）：

- **触发范围** — 仅 `main` 分支推送与 `v*` 标签触发；其他分支推送不会起流水线，
  向 `main` 提 Pull Request 会触发检查
- **test** — Python 3.11 / 3.12 / 3.13 矩阵测试 + 覆盖率
- **lint** — ruff check + format 检查
- **type** — mypy（失败即阻断流水线）
- **build-windows / build-docker** — tag 或 release 时构建 EXE / 镜像并上传产物
- **release** — 从 `CHANGELOG.md` 抽取对应版本段落，创建 GitHub Release 并附加产物

### 测试

```bash
pip install -e ".[dev]"
pytest --cov --cov-report=term-missing

pytest -m unit                  # 只跑单元测试
pytest -m integration           # 只跑集成测试
MIHOYO_E2E=1 pytest -m e2e      # 真实网络端到端（默认跳过，约 1s）
MIHOYO_E2E=1 MIHOYO_E2E_FULL=1 pytest -m e2e   # 追加完整分页（约 10s）
```

测试分为 `unit` / `integration` / `e2e` 三层（`e2e` 默认跳过），标记由
`tests/conftest.py` **按目录自动添加**，因此 `-m` 筛选开箱可用；e2e 默认档只发一次
请求，完整分页档由 `MIHOYO_E2E_FULL=1` 解锁。真实网络用例也可在 Actions 页面手动触发
`E2E (manual)` workflow（`scope` 选 `fast` / `full`，不随 push 自动运行）。覆盖率门槛
**≥80%**（按 `pyproject.toml` 的 coverage 配置，`gui/` 与 `__main__.py` 不计入；GUI 由
`tests/unit/test_gui_smoke.py` 做 offscreen 冒烟测试）。

---

## English Docs

### Quick Start

```bash
git clone https://github.com/vers123/mihoyo-tool-kit.git
cd mihoyo-tool-kit
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # macOS / Linux

pip install -e ".[dev,pinyin,excel,icon]"
playwright install chromium

mihoyo-toolkit                  # CLI interactive menu
python -m mihoyo_toolkit        # equivalent module form
mihoyo-toolkit --gui            # PySide6 GUI
```

### Core Features

- **API-first with browser fallback** — news uses the `content_v2_user` API over httpx;
  falls back to Playwright interception, then HAR files.
- **Automatic HAR housekeeping** — old HAR files are pruned on startup (newest per
  directory kept); refresh manually via `--har` or the GUI "HAR 文件管理" page.
- **Unified SQLite storage** — all results (news/posts/weibo/tutorial/images) stored in
  `data/toolkit.db` with unique-index upserts and WAL mode.
- **pydantic-settings configuration** — typed `config.toml`, overridable via
  `MIHOYO_`-prefixed environment variables.
- **Decorator command registry** — `@registry.register(...)`; the CLI menu and GUI share
  one command catalogue.
- **Qt MVC GUI** — PySide6 Model/View/Controller + QThread workers; left navigation,
  content area and a global bottom log panel, themed with in-game fonts.
- **Layered architecture** — core / scrapers / extractors / exporters / cli / gui / utils.
- **Quality tooling** — ruff (lint + format), mypy, pytest with ≥80% coverage.
- **Packaging** — PyInstaller EXE, Docker (cli/full), GitHub Actions CI.

### Features

The toolkit ships **50 functions across 10 groups**: event-page fetching/offline import,
miyoushe user posts, Genshin (CN/EN) / ZZZ / Star Rail news fetching & extraction,
other scraping (baike / tutorial / custom / model download), Weibo, system tools
(incl. HAR cleanup), and data export (Excel / RSS / JSON / TXT filter).

**News coverage** (unified `content_v2_user` API):

| Game | Endpoint | iChanId | Approx. total |
| ------ | ------ | :---: | :---: |
| Genshin Impact (CN) | `act-api-takumi-static.mihoyo.com` | 719 | 4,637 |
| Genshin Impact (EN) | `sg-public-api-static.hoyoverse.com` | 395 | 2,163 |
| Zenless Zone Zero | `api-takumi-static.mihoyo.com` | 273 | 1,554 |
| Star Rail | `act-api-takumi-static.mihoyo.com` | 255 | 792 |

### CLI Options

```bash
mihoyo-toolkit --fetch {genshin,genshin_en,zzz,starrail,all}
mihoyo-toolkit --export-excel
mihoyo-toolkit --export-feed {rss,json}
mihoyo-toolkit --count
mihoyo-toolkit --filter
mihoyo-toolkit --migrate
mihoyo-toolkit --har
mihoyo-toolkit --event e20261204album
mihoyo-toolkit --event-har e20261204album event.har
mihoyo-toolkit --event-repair
mihoyo-toolkit --gui
mihoyo-toolkit --version
```

### Configuration

Config file: `config.toml` (loaded via pydantic-settings). Any setting can be overridden
by an environment variable with the `MIHOYO_` prefix and `__` nesting, e.g.
`MIHOYO_FETCH__HEADLESS=false`. Precedence: `init > env > config.toml`.

### Build & Packaging

See [构建与打包](#构建与打包). Supports PyInstaller EXE (Windows), Docker (cli/full modes)
and GitHub Actions CI/CD.

> The UI font is Source Han Sans CN (SIL OFL 1.1; see `resources/font/SourceHanSansCN/LICENSE.txt`).
> Game fonts are from [HoYo-Glyphs](https://github.com/SpeedyOrc-C/HoYo-Glyphs).
> For non-commercial use only. Font files are unmodified. See `resources/font/LICENSE`.

### Testing

```bash
pytest --cov --cov-report=term-missing
```

Three test tiers (`unit` / `integration` / `e2e`; `e2e` skipped by default), coverage ≥80%.

---

**V3.3.1** · Licensed under [MIT](LICENSE) · Maintained by LingLan · [Changelog](CHANGELOG.md)
