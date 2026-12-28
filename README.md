# Jane气候能源政策经济文献追踪（CEPE tracker）

[打开文献中心](https://manyanjiang.github.io/Journal-learning/) · **[网站更新日志](CHANGELOG.md)** · [全部提交记录](https://github.com/manyanjiang/Journal-learning/commits/main/)

参考 Journal-alert 建立的个人文献阅读中心，从期刊 RSS、OpenAlex 与 Crossref 获取文献，按你的研究方向评分和去重，并生成每日 Markdown 报告及可本地查看的网页。

把期刊 RSS、OpenAlex 与 Crossref 的新文献汇总为**每日 Markdown 阅读报 + 文献卡片网页**，通过 GitHub Actions 自动更新。个人研究假设和阅读笔记以 Markdown 保存在私有仓库中。

它**不依赖你的邮箱**：直接抓取期刊官网 RSS，并用 OpenAlex / Crossref 官方 API 兜底和补充摘要，因此不受邮箱改版、RSS 邮件格式、Outlook 客户端类型的任何影响。**只用 Python 标准库，不需要 pip 安装任何东西。**

**目录**

| | |
|---|---|
| [1. 它做什么](#1-它做什么) | [2. 快速开始](#2-快速开始) |
| [3. 常用命令](#3-常用命令) | [4. 目录结构 / 在线卡片墙 / 学科分区](#4-目录结构) |
| [5. 用 Obsidian 管理日报](#5-用-obsidian-管理日报) | [6. 配置](#6-配置) |
| [7. 微信推送](#7-微信推送) | [8. 每天自动运行](#8-每天自动运行) |
| [9. 换电脑迁移](#9-换电脑迁移) | [10. 数据源](#10-数据源) |
| [11. 故障排查](#11-故障排查) | [12. 维护备忘](#12-维护备忘) |

---

## 1. 它做什么

```
26 本目标期刊 ──┬─ RSS（官网推送源）
                ├─ OpenAlex API（按 ISSN + 日期）
                └─ Crossref API（按 ISSN + 日期）
                        │
                        ▼
        合并去重（DOI 优先）→ 时间窗过滤
                        │
                        ▼
   关键词打分（标题 ×3 / 摘要 ×1，同义词扩展）
                        │
                        ▼
    排除规则（撤稿/勘误/社论/Nature 新闻稿）
                        │
                        ▼
   SQLite 历史库去重 ──► 只保留「从未见过」的新文献
                        │
                        ├─► Markdown 每日阅读报（必读 / 值得一读 / 其他相关）
                        │     └─ 按学科分流：主学科进当天日报，其他学科各写一个子目录
                        ├─► 在线卡片墙 docs/index.html（可本地打开）
                        └─► 微信推送摘要（默认关闭）

GitHub Actions 每天抓取并提交去重数据库、日报和网页文件。笔记保存在 `notes/`，由你手动编辑并提交；两类内容都进入私有仓库的版本历史。
```

**分级规则**（可在 `config.json` 的 `tiers` 里改）：

| 级别 | 条件 | 含义 |
|---|---|---|
| 🔥 必读 | 得分 ≥ 12 | 至少一个关键词命中标题，且另有命中 |
| 值得一读 | 得分 ≥ 6 | 一个关键词命中标题 |
| 其他相关 | 得分 ≥ 3 | 仅摘要命中 |
| 丢弃 | 得分 < 3 | 不进入报告 |

得分 = Σ（关键词权重 × 字段倍数）。默认权重 3，标题倍数 3，摘要倍数 1。所以「标题命中一个关键词」= 9 分。

---

## 2. 快速开始

### 2.1 装 Python

需要 **3.10 或更高版本**，从 <https://www.python.org/downloads/> 下载，安装时**务必勾选 `Add python.exe to PATH`**。

`run_daily.cmd` 会自己找 Python，**你不用改脚本**。查找顺序：`py -3` 启动器 → PATH 里的 `python.exe` → `%LOCALAPPDATA%\Programs\Python`、`C:\Program Files\Python`、`C:\Python` 等常见位置 → `%USERPROFILE%\.dsh\dsh-runtimes\*`（如果装了 DSH）。每一步都会实测能否 `import sqlite3, urllib.request`，所以会自动挡掉微软商店那个「假的 python」。

全都没找到时，`logs\runner.log` 会写 `ERROR: no usable Python 3 found.` 并返回退出码 2。

### 2.2 环境自检（先做这一步）

```powershell
<项目目录>\run_daily.cmd --doctor
```

这一步能提前发现 90% 的部署问题（权限、Python、网络代理）。它会检查并打印：Python 版本与路径、标准库是否齐全、三个目录是否可写、期刊/关键词数量、推送渠道是否已配、以及 Nature RSS / OpenAlex / Crossref 三个海外站点的连通性。

> ⚠️ **浏览器能打开网页 ≠ Python 能联网。** 代理、防火墙或安全软件可能只放行特定程序。本项目所有网络访问都由 Python 完成——**不要试图用 `curl` / PowerShell 复现**，很多机器上这些客户端被挡住而 Python 能通。

确认环境没问题后，再逐本刊验证全部数据源：

```powershell
<项目目录>\run_daily.cmd --check
```

### 2.3 跑一次

```powershell
<项目目录>\run_daily.cmd --once
```

第一次建议放大时间窗，先看一批历史文献：

```powershell
<项目目录>\run_daily.cmd --once --days 14
```

### 2.4 让它每天自动跑

三条路，**只开一条**：

| 方式 | 电脑要开机吗 | 去哪配 |
|---|---|---|
| **GitHub Actions（推荐）** | ❌ 不用 | [第 8.1 节](#8-每天自动运行) |
| Windows 计划任务 | ✅ 要 | [第 8.2 节](#8-每天自动运行) |
| 开机自启 | ✅ 要 | [第 8.3 节](#8-每天自动运行) |

---

## 3. 常用命令

在**项目根目录**下（把 `<项目目录>` 换成实际路径）：

```powershell
# 完整跑一次：抓取 → 筛选 → 写报告 → 推送
run_daily.cmd --once

# 检查配置期刊的数据源连通性，不写任何文件
run_daily.cmd --check

# 试运行：不写库、不写报告、不推送，直接把报告打到屏幕上
run_daily.cmd --dry-run --print

# 放大时间窗到 14 天（适合第一次使用，先看一批历史文献）
run_daily.cmd --once --days 14

# 只用 RSS，不用 API（更快）
run_daily.cmd --once --sources rss

# 不要推送
run_daily.cmd --once --no-push

# 自检推送通道（配好密钥后立刻验证，不用等第二天）
run_daily.cmd --test-push

# 环境自检：Python 版本、目录写入权限、配置完整性、三个海外站点连通性
run_daily.cmd --doctor

# 改完关键词/分级阈值后，重排今天的日报，不必重新联网抓取
run_daily.cmd --rerender

# 只重建在线卡片墙（读 reports/，不联网、不动台账、不推送）
run_daily.cmd --cards
```

`run_daily.cmd` 的两种模式：**不带参数**（计划任务用）输出写进 `logs\run-last.log`；**带参数**输出直接打在屏幕上，方便交互排查。

> ⚠️ `--rerender` 的结果**不要直接往外发**。它是「快照重放」，报告表头的「抓取 N 篇 / 新增 M 篇 / 0 篇已读」不反映真实运行，只用于把之前被 `output.max_entries` 截掉的条目补回报告。

---

## 4. 目录结构

| 路径 | 作用 |
|---|---|
| `config.json` | **唯一需要你改的文件**：期刊、关键词、分级阈值 |
| `run.py` | 主程序（命令行入口） |
| `jalert/fetch.py` | 三源抓取与解析（RSS/Atom/RDF、OpenAlex、Crossref） |
| `jalert/score.py` | 关键词打分、同义词匹配、排除规则 |
| `jalert/state.py` | SQLite 历史库（跨天去重 + 累积文献台账） |
| `jalert/report.py` | Markdown 报告与推送文案生成 |
| `jalert/push.py` | Server酱 / PushPlus / Bark 推送 |
| `jalert/cards.py` | 把 `reports/` 渲染成单文件卡片墙 HTML（见 [4.1](#41-在线卡片墙)） |
| `jalert/config.py` | 配置分层加载（默认值 → `config.json` → `config.local.json` → 环境变量） |
| `reports/YYYY-MM-DD.md` | **每日阅读报**（正文）——只收录标了 `"main": true` 的学科 |
| `reports/<学科>/YYYY-MM-DD.md` | 非主学科的专属日报，每个学科一个子目录（见 [4.2](#42-按学科分流的子目录)） |
| `reports/YYYY-MM-DD.json` | 同日结构化数据（可再导入 Excel/Obsidian）。**不入库** |
| `docs/index.html` | 每次日报更新时重建的文献卡片墙；私有仓库默认不公开发布 |
| `notes/` | 私有研究假设、阅读笔记与模板，手动编辑并提交 |
| `state/daily/YYYY-MM-DD.json` | 当日报表快照。**不入库**，只上传为 artifact |
| `state/seen.sqlite` | 历史库：`articles` 表是累积文献台账，`runs` 表是运行日志 |
| `state/translations.json` | 文献中英文题目与短摘要译文缓存，避免重复调用翻译 API |
| `logs/` | 运行日志（日报库那边另有一份 `.sync.log`） |
| `run_daily.cmd` | 启动脚本（自动寻找可用的 Python） |
| `make_package.py` | 打包成可移植 zip，供复制到另一台电脑 |
| `.github/workflows/daily.yml` | 云端定时任务定义（每天 07:30 东八区跑 `run.py --once`） |
| `config.local.json` | **不入库**的本机覆盖层，推送密钥写这里 |
| `tools/obsidian-sync/` | 把日报同步进 Obsidian 库的脚本（复制到库根目录用，见 [第 5 节](#5-用-obsidian-管理日报)） |
| `.gitattributes` | 行尾统一声明：文本文件一律 LF，批处理保持 CRLF |
| `.gitignore` / `LICENSE` | 入库清单 / MIT 许可证 |

**打包到另一台电脑**（完整清单见 [第 9 节](#9-换电脑迁移)）：

```powershell
run_daily.cmd  # 直接用 Python 也行：
python make_package.py                 # 生成便携 zip（自动排除日志/旧日报/缓存，并清空推送密钥）
python make_package.py --fresh         # 不要已读台账，新电脑从零开始
python make_package.py --keep-secrets  # 保留密钥：只在自己电脑之间用 U 盘直接拷时才用
```

包里会自动放一份 `先读我-安装三步.txt`（内容由 `make_package.py` 里的 `QUICKSTART` 生成，所以仓库里不放这个文件）。已实测：解压到**含空格的任意路径**后 `run_daily.cmd --doctor` 返回「一切正常」。

### 4.1 在线卡片墙

日报之外，每次运行还会把**全部历史日报**渲染为 `docs/index.html`。私有仓库会保存这份网页文件，但不会自动将它发布为公开网站。

小红书式瀑布流，**一张卡片就是一篇文献**，按学科分组，点卡片弹出完整摘要、作者、DOI 和原文链接。顶部可以按学科 / 分级筛选，也能搜标题、摘要、作者、期刊。

每张卡片在英文题目和摘要下方显示“中文速览”，包括中文题目和摘要前 320 个英文字符的译文。每日 Actions 使用 DeepL API 翻译新增或有变化的文献，缓存写入 `state/translations.json`。初次配置后会补译已有文献；没有 API Key 时页面显示待翻译状态，抓取和日报仍会正常完成。

个人使用时，卡片详情还可以记录已读状态、收藏和阅读笔记。它们保存在当前浏览器，不会上传到 GitHub，也不会自动同步到其他设备。排序控件旁的“导出笔记”会把有笔记的论文整理成 Markdown 文件，包含题名、作者、期刊、日期、DOI、原文链接、关注方向和笔记正文；笔记对应的论文即使之后不在当前日报窗口里，也会从本地记录中导出。清理浏览器站点数据前请先导出备份。

需要修改**实际抓取内容**时，编辑 `config.json` 的 `keywords`（主题与关键词）和 `journals`（期刊及数据源），而不是只改网页筛选。当前关键词和 26 本期刊已按你的研究方向与优先顺序整理。日报由 GitHub Actions 自动生成；本地可用 `run_daily.cmd --once --days 14 --no-push` 预览。

| 特性 | 说明 |
|---|---|
| 收录范围 | `reports/` 下**所有**日报（含各学科子目录），跨天按 DOI 去重 |
| 篇数 | 等于日报里实际列出的篇数。受 `output.max_entries` 限制，所以日报列多少，页面就有多少 |
| 期刊优先级 | `config.json` 中期刊列表的顺序就是偏好顺序；相关性和日期相同时，靠前期刊优先显示。网页“按期刊”也按此顺序排列 |
| 依赖 | **零外部资源**——没有 CDN、没有网络字体、没有图片请求。断网、`file://` 双击打开都正常 |
| 更新时机 | 每日 Actions 先补译，再重建并提交页面。`run.py --cards` 只读取已有缓存，不调用翻译 API |

配置项（都有默认值，不写也能跑）：

```jsonc
"output": {
  "cards": true,                    // 关掉就完全不生成卡片墙
  "cards_html": "docs/index.html"   // 输出路径，相对项目根目录
}
```

私有仓库中不要直接把 `/docs` 发布到公开 GitHub Pages：生成的页面含有你的关注方向和文献记录。当前访问方式是本地预览；远程访问应使用支持私有访问控制的托管方案，并先确认 GitHub Pages 套餐与站点可见性。

### 4.2 按学科分流的子目录

学科越加越多时，全塞进一个日报会变得臃肿。所以每个学科组在 `config.json` 里有一个 `main` 标记，决定它的文献写到哪里：

```jsonc
"keywords": [
  { "label": "空气污染", "main": true, "weight": 3, "terms": [ ... ] },   // → reports/2026-10-10.md
  { "label": "温室气体", "main": true, "weight": 3, "terms": [ ... ] },   // → 同上
  { "label": "城市地理信息系统",           "weight": 3, "terms": [ ... ] } // → reports/城市地理信息系统/2026-10-10.md
]
```

实际长这样：

```
reports/
  2026-10-10.md                   ← 主日报，含 6 个主学科：
  2026-10-09.md                     空气污染 / 遥感 / 大气化学 /
                                    生物地球化学 / 温室气体 / 极端天气
  城市地理信息系统/
    2026-10-10.md                 ← 该学科专属日报
    2026-10-09.md
```

当前 `config.json` 中的 11 个主题组都标记为 `main: true`，文献进入主日报：

CO2减排与碳排放、CCUS与地质封存、CDR碳移除与负排放、能源转型与低碳技术、综合评估模型（GCAM/IAM）、电力系统与风光资源、能源地理与全球空间布局、气候变化与极端天气、城市与环境空间建模、生命周期与技术经济评价、减排政策与能源战略。

期刊偏好为 26 本，按 `config.json` 中的顺序排列；`Annual Reviews` 已具体化为 `Annual Review of Environment and Resources`，`Aplied Energy` 已按 `Applied Energy` 配置。RSS 地址为空的期刊仍会通过 OpenAlex 与 Crossref 获取数据。

要点：

* **默认是「没有 `main` 就自己开一个子目录」**。所以加新学科只需要往 `keywords` 里加一组词，不用改代码、也不用记得补标记。
* **一篇文献只落一个文件**。同时命中多个学科时，只要**其中任意一个**是主学科就留在主日报；否则按它命中的第一个学科归档。子目录之间是**划分**关系，不是重叠的索引。
* **限流按文件独立**。主日报和每个学科日报各自吃满 `output.max_entries`，新学科再热闹也挤不掉主日报的位置。
* **子目录日报带 `scope` 属性**，Obsidian 里可以直接 `scope: 城市地理信息系统` 筛出来：

  ```yaml
  ---
  date: 2026-10-10
  scope: "城市地理信息系统"
  topics: ["城市地理信息系统"]
  tags: ["journal-alert", "城市地理信息系统"]
  ---
  ```

* **清理是递归的**。`output.keep_days` 到期的子目录日报一并删除，清空后的学科目录会被回收（不会留下空壳）。
* 想把某个学科在主日报和子目录之间搬家，改 `main` 一个字段即可，不用动别的。

---

## 5. 用 Obsidian 管理日报

`reports/` 下每天一篇 Markdown，天生适合 Obsidian：文件名就是日期，正文是标准语法（标题、引用块、表格、外链），头部还带 YAML 属性。

**推荐：单独建一个只含 `reports/` 的库**，不要混进主笔记库。整个库不到 100 KB。

### 5.1 建库

两种方式，按你的网络情况选：

**方式 A：git sparse clone**（git 通道正常时用）

```bash
git clone --filter=blob:none --sparse https://github.com/<用户名>/Journal-alert.git journal-alert-reports
cd journal-alert-reports
git config core.sparseCheckoutCone false
printf '/reports/\n' > .git/info/sparse-checkout
git read-tree -mu HEAD
```

**方式 B：只镜像文件，不用 git**（git 通道被掐时用，本机走的就是这条）

新建一个空文件夹当库就行（不用装 git，也不用 `git init`），同步脚本会自己创建 `reports/`。
适合 `git fetch` 走不通、但 `api.github.com` 可达的环境（见 [第 12.2 节](#122-本机推拉代码拉取用-git推送走-rest-api)）。
仓库是公开的，因此**不需要任何 token**，也就不必担心密钥存在哪。

两种方式都用 Obsidian 的「打开文件夹作为库」选中该目录。

> **两个坑**：① 不隔离的话，`jalert/*.py`、`state/seen.sqlite`、`README.md` 也会被索引，搜索和图谱里全是噪音；② `sparse-checkout` 的 **cone 模式总是保留根目录文件**，所以上面显式关掉 cone 模式、直接写规则文件。若在 Git Bash 里执行 `sparse-checkout set`，`/reports/` 会被 MSYS 当成绝对路径展开，那一步务必照上面写成规则文件。

### 5.2 每天同步

把 `tools/obsidian-sync/` 下的两个文件复制到**库根目录**，双击 `同步.cmd` 即可。

| 文件 | 作用 |
|---|---|
| `同步.cmd` | 双击运行。自己找 Python（PATH → 托管安装 → 版本目录），找到后调 `sync_reports.py` |
| `auto_sync.cmd` | 给[计划任务](#53-自动同步windows-计划任务)用。不发 `pause`，输出写进 `.sync.log` |
| `sync_reports.py` | 同步引擎。用 GitHub API 列出 `reports/`，逐个比对 git blob sha，只写有变化的文件 |

> `同步.cmd` 里**一个中文都没有**，这不是洁癖：批处理文件按系统 OEM 代码页解析，
> 混进中文就可能在别的机器上报「不是内部或外部命令」。所有中文提示都放在 Python
> 侧输出，脚本名用 ASCII，这样这两个文件放哪台 Windows 上都能跑。

只用 Python 标准库，不需要 pip 装任何东西。命令行的用法：

```bash
python sync_reports.py            # 同步（幂等：没更新时一个文件都不碰）
python sync_reports.py --list     # 只看远端有哪些日报，不下载
python sync_reports.py --stamp    # 额外打一行运行时间戳（计划任务用）
```

> 为什么不用 git 同步：本机到 `github.com:443` 的通道不稳定（代理 502、TLS 握手失败、
> 传输中途断流轮着来），而镜像只读、用不着提交历史。走 API 还顺带避开了行尾问题 ——
> 写进来的是仓库里的原始字节（LF），不会被 `core.autocrlf` 在检出时改成 CRLF。
>
> 脚本按 **git blob 的 sha** 判断是否需要更新，而不是比时间戳或文件大小。这样没更新的日子
> 文件 mtime 不变，Obsidian 不会白重载一遍；内容对不上但只是行尾差异时也只静默修正行尾。

### 5.3 在私有仓库中管理笔记

研究假设与阅读笔记保存在项目的 `notes/` 目录。你可以用 Obsidian 打开整个项目目录，也可以只打开 `notes/`；编辑后通过 Git 提交，即可保留版本历史。日报由 Actions 更新，不要把个人笔记放入 `reports/`。
### 5.4 日报头部的属性

由 `output.frontmatter` 控制（默认开）：

| 字段 | 含义 |
|---|---|
| `date` / `generated` | 日报日期 / 生成时刻 |
| `fetched` / `matched` / `new_count` | 抓取 / 命中 / 新增篇数 |
| `must_read` / `worth_reading` / `other` | 三个级别各多少篇 |
| `topics` | 关注方向（取自 `keywords` 的 `label`） |
| `sources_failed` | 本次抓取失败的数据源条数 |

装了 **Dataview** 插件后，一张索引页就能把这些日报汇总成表：

````markdown
```dataview
TABLE WITHOUT ID file.link AS 日报, must_read AS 必读, worth_reading AS 值得一读
FROM "reports"
WHERE must_read > 0
SORT file.name DESC
```
````

**注意**：别在 Obsidian 里编辑 `reports/` 下的文件 —— 下次同步会按远端内容覆盖回去（内容或行尾只要对不上就会被重写）；库内其他位置随便加自己的笔记。

---

## 6. 配置

### 6.1 改关键词与期刊

编辑 `config.json`：

```jsonc
"keywords": [
  {
    "label": "空气污染",              // 报告里显示的中文名
    "main": true,                     // 进当天主日报；不写则单独开一个子目录（见 4.2）
    "weight": 3,                      // 权重，越大越优先
    "terms": [                        // 命中的英文写法，全部小写、不分大小写匹配
      "air pollution", "pm2.5", "particulate matter", "aerosol", "ozone"
    ]
  }
]
```

要点：

* **`terms` 是召回率的关键**。同一个概念要列出各种英文写法（`pm2.5` / `pm25`）。**复数要单独写**：匹配按字母数字边界，`air pollutant` 匹配不到 `air pollutants`，单复数都得列上，否则会漏一批。
* 匹配使用「字母数字边界」，所以 `no2` 不会误命中 `no2something`，`soa` 也不会命中 `soap`。
* **加一个新学科**：往 `keywords` 里追加一组 `{ "label": ..., "terms": [...] }` 就行。不写 `main` 时它的日报会自动落到 `reports/<学科>/` 子目录，主日报不受影响；写上 `"main": true` 就和空气污染等并列进主日报（现有 6 个主学科，见 [4.2](#42-按学科分流的子目录)）。
* **一篇文献可能同时命中多个学科**。日报的「匹配」行会把它们全部列出（用 `、` 分隔），卡片墙据此把这篇归入每个命中的学科。像「温室气体」「极端天气」这类横切主题，绝大多数命中项本身就属于空气污染/遥感等学科，所以它们主要体现为卡片上的「也属 温室气体」标签，而不是把文章搬走。
* 想临时屏蔽某类内容，加到 `exclude_terms`（命中即整条丢弃，默认已屏蔽撤稿/勘误/社论）。
* `exclude_doi_prefixes` 默认屏蔽 `10.1038/d41586`（Nature 新闻/评论/播客），只保留研究论文。
* 增删期刊：`journals` 数组里加 `{ "name": ..., "issn": ..., "rss": ... }`。`issn` 必须准确，OpenAlex/Crossref 靠它取数。
* **控制日报展示数量**：`output.max_entries`（`0` = 不限；当前不限篇数）。超过设定数量时，只列得分最高的 N 篇，按「必读 → 值得一读 → 其他相关」截取；**全部命中仍会进历史库和 `reports/YYYY-MM-DD.json`**，调大上限后执行 `--rerender` 即可补回其余条目，不用重新联网抓取。
* **报告末尾的数据源表太长**：`output.source_status` 三档 —— `full`（完整表格，排查数据源时用，是默认值）、`summary`（一切正常时只留一行，有失败才列短表，`config.json` 里用的是这个）、`none`（一个字都不提）。每篇日报后面都跟着 47 行表格实在没必要。
* **要不要 YAML 属性**：`output.frontmatter`（默认 `true`）决定日报头部是否写 `date` / `must_read` / `topics` 等属性。用 Obsidian 看日报就保持开着，见 [第 5 节](#5-用-obsidian-管理日报)。

### 6.2 配置的分层（`config.json` vs `config.local.json`）

`config.json` 是**可以公开分享**的那一份：期刊、关键词、阈值、分级规则。**里面不放任何密钥。**

密钥放 `config.local.json`（与 `config.json` 同目录，已被 `.gitignore` 排除）。它会被深合并到 `config.json` 之上，写多少层覆盖多少层，不用把整个 `push` 段抄一遍：

```jsonc
// config.local.json —— 只写要覆盖的部分
{
  "push": {
    "enabled": true,
    "channels": {
      "serverchan": { "enabled": true, "sendkey": "SCT..." }
    }
  }
}
```

完整优先级，从下往上覆盖：

```
DEFAULTS（代码里的默认值）
  → config.json           ← 入库。只放期刊、关键词、阈值。sendkey 留空 ""
    → config.local.json   ← 不入库（已在 .gitignore）。本机密钥写这里
      → 环境变量           ← 最高优先级。CI 用这个
```

在 GitHub Actions 里则完全不碰文件，用仓库 Secrets 通过环境变量注入。`run_daily.cmd --doctor` 会打印「本机覆盖层」路径和密钥最终来源（`Server酱（环境变量 ...）` 或 `Server酱（配置文件）`）。

### 6.3 环境变量总表

| 环境变量 | 覆盖的字段 |
|---|---|
| `JALERT_SERVERCHAN_SENDKEY` | `push.channels.serverchan.sendkey` |
| `JALERT_PUSHPLUS_TOKEN` | `push.channels.pushplus.token` |
| `JALERT_BARK_KEY` | `push.channels.bark.key` |
| `JALERT_BARK_SERVER` | `push.channels.bark.server` |
| `JALERT_PUSH_ENABLED` | `push.enabled`（设成 `0` 可以整体关掉推送） |
| `JALERT_MAILTO` | OpenAlex / Crossref 的「礼貌池」联系邮箱 |
| `JALERT_USER_AGENT` | 抓取时用的 UA |
| `JALERT_CONFIG` / `JALERT_CONFIG_LOCAL` | 配置文件路径（默认就是项目根目录那两个） |

只要变量非空，程序会自动把该渠道 `enabled` 设为 `true`——**填了密钥就代表意图是要用**，不用再改两处。

### 6.4 入库 / 不入库清单

`config.local.json` 和 `.gitignore` 已经配好。原则是**代码 + 可分享的配置 + 每天的日报入库；运行痕迹、机器本地状态、密钥不入库**。

| 不入库 | 原因 |
|---|---|
| `logs/` | 运行日志，含本机 Python 路径；云端改成 Actions artifact |
| `state/daily/` | 每日快照，每天 ~90 KB。本地跑同一天第二次时靠它合并，但 CI 每次都全新检出、拿不到它，所以不入库；缺失时程序会改从当天日报回读，见 [第 8.1 节](#8-每天自动运行) |
| `state/*.bak-*` | 数据库备份 |
| `reports/*.json` | 与日报同内容的机器可读版，每天 ~90 KB，会无限堆积 |
| `config.local.json` | 密钥 |
| `.workbuddy/` | 助手工具的项目数据 |
| `__pycache__/` | 字节码 |

被跟踪的有：`state/seen.sqlite`（去重台账）、`reports/YYYY-MM-DD.md`（主日报正文）、`reports/<学科>/YYYY-MM-DD.md`（各学科子目录日报）、`docs/index.html`（在线卡片墙），以及其余源码与文档。

> 注意上面第 2、4 条：**「同一天多次运行自动合并」依据的快照文件恰好是不入库的**。本机连续跑没问题，CI 上补跑同一天则会走「从日报回读」的降级路径。详见 [8.1 节](#8-每天自动运行) 的说明。

> **注意**：`.gitignore` 对**已跟踪**文件无效。如果某个文件已经被提交过，需要先取消跟踪：
> ```powershell
> git rm -r --cached logs state/daily reports/*.json
> git commit -m "chore: stop tracking run artifacts"
> ```

---

## 7. 微信推送

推送**不是必须**的：不做这一步，你依然每天有本地 Markdown 日报。但只要花三分钟配一次，就能在微信里直接收到「今天有哪些新文献」的卡片，点开即是论文链接。

为什么需要你自己申请：推送要靠第三方服务把你的微信和电脑连起来，密钥等同于密码，只能你自己在手机上扫码领取。

### 7.1 方案 A：Server酱（推荐，最省事）

**第 1 步：拿到 SendKey**
1. 电脑或手机浏览器打开 <https://sct.ftqq.com>
2. 点右上角「登录」，用**微信扫码**（不需要注册账号，扫码即注册）
3. 登录后进入「SendKey」页面，复制那串 **SendKey**，形如 `SCT341234Txxxxxxxxxxxxxxxxxxxxxxxxxxxx`

**第 2 步：关注服务号（否则收不到）**
在刚才那个页面点「**点此关注**」，或在微信里搜索并关注服务号「**Server酱**」。没关注的话消息会被服务端直接丢弃。

**第 3 步：填进配置文件**
新建或打开项目根目录下的 **`config.local.json`**（不是 `config.json`——那个要提交到 Git，不能放密钥）：

```jsonc
{
  "push": {
    "channels": {
      "serverchan": {
        "enabled": true,                             // 改成 true
        "sendkey": "SCT341234Txxxxxxxxxxxxxxxxxxxx"  // 粘贴你的 SendKey
      }
    }
  }
}
```

保存时注意**编码选 UTF-8**（记事本默认即可），文件必须仍是合法 JSON：不要少逗号、不要多逗号。

> 如果你是在 **GitHub Actions** 上跑，这一步改成填仓库 Secrets：`JALERT_SERVERCHAN_SENDKEY`，**不要新建任何文件**。见 [第 8.1 节](#8-每天自动运行)。

**第 4 步：立刻自检（不用等第二天）**

```powershell
<项目目录>\run_daily.cmd --test-push
```

看到这样就是成功：

```
  serverchan   成功  code=0 SUCCESS
```

同时手机上应该马上收到一条「推送通道自检」。免费版每天有额度，本工具每天只推 1 条，够用。

### 7.2 方案 B：PushPlus

1. 打开 <https://www.pushplus.plus>，微信扫码登录。
2. 复制「一对一推送」里的 **token**。
3. 填进 `config.local.json`：
   ```jsonc
   { "push": { "channels": { "pushplus": { "enabled": true, "token": "你的token" } } } }
   ```
4. 运行 `--test-push` 自检。

### 7.3 方案 C：Bark（仅 iPhone，无需关注公众号）

1. App Store 安装「Bark」。
2. 打开 App，首页那串地址 `https://api.day.app/xxxxxxxx` 里的 **xxxxxxxx** 就是 key。
3. 填进 `config.local.json`：
   ```jsonc
   { "push": { "channels": { "bark": { "enabled": true, "key": "xxxxxxxx", "server": "https://api.day.app", "sound": "bird" } } } }
   ```
4. 运行 `--test-push` 自检。

**三个渠道互不冲突，都填了就会都发。** 建议先只用 Server酱，跑通了再说。

推送内容是**摘要卡片**：标题为「大气环境文献日报 YYYY-MM-DD：新增 N 篇，必读 M 篇」，正文列出最多 `push.max_items`（默认 6）条，格式为「标题（可点击）+ 期刊 · 日期 · 命中关键词」。完整内容在本地 Markdown 日报里。

每条文献**自成一段**（条目之间留空行，条目内用 Markdown 硬换行分行）。这是有意为之：如果条目之间不空行，Markdown 会把它们合并成同一个段落，在微信里就显示成一大串连着排的文字。总长超过 `push.max_chars`（默认 1800）时，会在**段落边界**截断，不会把某一条切成一半。

### 7.4 排查表

| 现象 | 原因与处理 |
|---|---|
| `serverchan 失败  code=...` | SendKey 抄错或已失效，回 <https://sct.ftqq.com> 重新复制 |
| 自检显示成功，但手机上没消息 | **没有关注「Server酱」服务号**。这是最常见的原因 |
| `失败 未配置 sendkey` | `config.local.json`（或 Actions 的 Secrets）里 `serverchan.sendkey` 还是空的，或 `enabled` 不是 `true` |
| 提示 JSON 解析错误 | 编辑 `config.local.json` 时破坏了格式（中文逗号、漏引号、多逗号） |
| 一切正常但当天没有推送 | 设计行为：只有**有新增文献**时才推送（`skip_when_empty: true`），避免每天发空消息打扰你 |
| 不知道密钥最终从哪来的 | 跑一次 `--doctor`，会打印「本机覆盖层」路径和密钥来源 |

### 7.5 安全

密钥**只**写进 `config.local.json`（已 git-ignore）或 GitHub 仓库 Secrets。`config.json` 是要提交到 Git 的，里面必须保持 `sendkey: ""`。

万一密钥已经泄露（比如曾经被提交进 Git 历史），**改文件是没用的**——去对应网站「重置」一下，让旧密钥立即作废，这是唯一彻底的办法。删掉提交、`--force` 推送都不能真正清除旧对象，Git 保存的是全部历史。

---

## 8. 每天自动运行

### 8.1 方式 A：GitHub Actions（推荐，电脑不用开机）

仓库里带有 `.github/workflows/daily.yml`：云端每天 07:30（北京时间）抓取文献，并把日报、网页和去重台账提交回私有仓库。电脑无需开机。研究假设和阅读笔记保存在 `notes/`，由你编辑后提交，Actions 不会改写它们。

#### 运行频次与北京时间

工作流里写的是：

```yaml
on:
  schedule:
    - cron: "30 23 * * *"
```

| 项目 | 值 |
|---|---|
| **运行频次** | **每天一次** |
| 触发时刻（本地） | **07:30（北京时间 UTC+8）** |
| 触发时刻（GitHub 视角） | **23:30 UTC，前一天** |
| 为什么差一天 | **GitHub 的 cron 一律按 UTC 解释**。北京 07:30 时，UTC 还是前一天的 23:30。所以「23:30 UTC」和「次日 07:30 北京」是同一时刻 |
| 实际延迟 | 整点高峰期 GitHub 会排队，**延迟 5–30 分钟是常态**。对日报无影响 |

> 工作流里还设了 `TZ: Asia/Shanghai`。这一步不能省：`run.py` 用 `date.today()` 命名日报，容器默认是 UTC，不设就会生成「昨天」文件名的日报。

**改成只跑工作日**（如果就是想贴着原来本机任务的节奏）：

```yaml
    - cron: "30 23 * * 0-4"   # UTC 的周日~周四 == 北京时间的周一~周五 07:30
```

注意 day-of-week 要按 **UTC 视角**填：23:30 UTC 的周日，在北京已经是周一了，所以是 `0-4`（0 = 周日）而**不是** `1-5`。

> 其实**不必**特意改成工作日：周六周日的文献会在周一被自适应时间窗（`max(配置的 3 天, 距上次运行的天数 + 1)`）一起捞回来，不会漏。

#### 它做四件事

1. `python run.py --doctor` —— 先自检（Python 版本、目录写入、三个海外站点连通性），失败原因一眼可见。这一步标了 `continue-on-error`，偶发超时不会把整个任务判失败。
2. `python run.py --once` —— 抓取、筛选、写日报并重建 `docs/index.html`；外部消息推送默认关闭
3. `git commit && git push` —— 把 `state/seen.sqlite`、当日日报和卡片墙写回私有仓库
4. 上传 `logs/` 为 artifact（保留 90 天）+ 把当日日报渲染到运行页面的 Summary 里

#### 一次性配置

在 **Settings → Actions → General → Workflow permissions** 中允许工作流读写仓库内容。在 **Settings → Secrets and variables → Actions → Secrets** 中添加以下 Secret：

| Name | Value |
|---|---|
| `JALERT_SERVERCHAN_SENDKEY` | Server酱 SendKey；只保存在 GitHub Secret，不要写入配置文件 |
| `DEEPL_AUTH_KEY` | （可选）DeepL API Free authentication key；未配置时跳过翻译，不影响抓取 |

配置 Server酱 Secret 后，Actions 的每日推送会启用。配置 DeepL Secret 后，每日任务会将英文题目和摘要片段发送给 DeepL，译文保存在私有仓库；未配置时卡片显示待翻译状态。

可选地在 **Settings → Secrets and variables → Actions → Variables** 添加：

| Name | Value |
|---|---|
| `JALERT_MAILTO` | 你的邮箱。OpenAlex/Crossref 对提供了真实联系方式的调用者给「礼貌池」优先权，成功率更高 |

邮件地址是可选项；推送和翻译 Secret 按需配置。

#### 手动触发与验收

**Actions** → 左侧 `journal-alert daily` → **Run workflow**。可以填两个输入框：

* `days` —— 覆盖时间窗。一次性补抓近半年填 `180`；这不改变日常默认的 3 天窗口
* `sources` —— 例如填 `openalex,crossref` 先只跑 API

OpenAlex 与 Crossref 会按游标分页；每个期刊、每个 API 最多抓取 `window.max_items_per_journal` 条（当前为 5000）。如果运行日志提示达到上限，该期刊的半年结果可能仍不完整。抓取到的结果还会按 `config.json` 关键词评分，未命中关键词的论文不会进入日报和卡片墙。

也可以不点鼠标，用 API 直接触发：

```bash
curl -s -X POST \
  -H "Authorization: Bearer $TOKEN" \
  -H "Accept: application/vnd.github+json" \
  https://api.github.com/repos/<owner>/<repo>/actions/workflows/daily.yml/dispatches \
  -d '{"ref":"main","inputs":{"days":"180"}}'
# HTTP 204 = 已受理
```

**怎么判断运行成功**：Actions 运行日志应显示抓取的期刊数、各来源状态，以及 `cards page written`。生成的日报可在仓库 `reports/` 查看。

```
fetching 26 journals from rss,openalex,crossref
cards page written: docs/index.html
```

#### 状态怎么跨运行存活

Actions 每次运行都是**全新容器**，`state/seen.sqlite`（去重台账）需要提交到仓库；丢失后时间窗内的文献会再次进入日报。三个方案：

| 方案 | 做法 | 优点 | 缺点 |
|---|---|---|---|
| **A. 写回私有仓库（当前实现）** | 每次运行 `git add -A && commit && push` | 台账、日报和网页可回滚，研究方向留在私有仓库 | 每天约 1 个提交，一年约 365 个 |
| B. Actions cache | `actions/cache` + 滚动 key | 不污染提交历史 | 缓存**连续 7 天无人访问就被清理**；工作流挂掉超过一周，台账丢失，下次会把时间窗内全部文献当新的重推 |
| C. 外部存储 | Release asset / 对象存储 / 数据库 | 不污染历史 | 要额外凭证和维护成本 |

**推荐 A，就是现在这份。** 想彻底不要这些提交？把 `reports/` 和 `state/` 都 gitignore，改用方案 B——**不建议**，省下的只是几十个提交，换来一个会静默失效的去重机制。

> **关于「同一天多次运行会合并」**：`state/daily/` 和 `reports/*.json` 都在 `.gitignore` 里（见 [第 6.4 节](#64-入库--不入库清单)），CI 又每次都是全新检出，所以**快照并不会跟着运行走**。平时每天只跑一次，当天从零开始，这个差异无所谓；但**手动补跑同一天**时要留意：
>
> * 程序发现没有快照，会退而从**磁盘上已经写好的当天日报**里把条目读回来当合并基础，再叠加本次新增，所以补跑是**累加**而不是覆盖。
>   从日报回读是有损的（摘要回来只有 700 字截断、命中词的分值丢失），但只用于重新排版，不会写回去重库。
> * 另有兜底：万一确实无内容可渲染、而当天日报已有内容，程序会保留原文件而不是把它清空。
>
> 这两个行为是 2026-10-10 补上的。在那之前，一次「0 篇新增」的补跑会把当天日报直接覆盖成空文件。

#### 其他注意事项

| 现象 | 说明 |
|---|---|
| 定时任务「跑了 60 天后自己停了」 | GitHub 会停用**连续 60 天无仓库活动**的定时工作流。方案 A 每天都有提交，天然不触发 |
| `permissions: contents: write` 安全吗 | 安全。**用自动 `GITHUB_TOKEN` 推送的提交不会触发工作流**，不存在自己触发自己的死循环 |
| Actions 分钟数 | 公开仓库用 GitHub 托管 runner **免费且不计费**。私有仓库走免费额度（2000 分钟/月），本工作流一次约 4–6 分钟，每天一次 ≈ 150 分钟/月，也够 |
| 仓库与 Pages 可见性 | 仓库应保持私有。GitHub Pages 是否能限制访问取决于账户套餐；不要假设私有仓库就会生成私有站点 |
| `keep_days: 365` | 自动清理一年前的日报（`.md` 和 `.json` 都清），仓库体积不会无限增长 |

### 8.2 方式 B：Windows 计划任务

先注册（在**要运行它的这台电脑上**执行）：

```powershell
$action   = New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c <项目目录>\run_daily.cmd"
$trigger  = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At 07:30
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName "JournalAlertDaily" -Action $action -Trigger $trigger -Settings $settings -Force
```

**`$settings` 那一行不能省。** Windows 默认是「电池供电时不启动、切换到电池就停止」，笔记本上会让 07:30 这次运行根本不发生：

| 开关 | 作用 |
|---|---|
| `-AllowStartIfOnBatteries` | 电池供电时也允许启动 |
| `-DontStopIfGoingOnBatteries` | 中途拔电源不掐断 |
| `-StartWhenAvailable` | 睡着了错过 07:30，唤醒后补跑 |
| `-MultipleInstances IgnoreNew` | 上一次没跑完不会叠着跑 |

如果 `Register-ScheduledTask` 报「拒绝访问」，用**管理员身份**打开 PowerShell 再执行一次。

> 提示：`Get-ScheduledTask` 读回来的 `AllowStartIfOnBatteries` / `DontStopIfGoingOnBatteries` 会显示为空值，那是 PowerShell 的显示怪癖（这两个属性名是反向命名）。**验证要看真实 XML**：
> ```powershell
> (Export-ScheduledTask -TaskName "JournalAlertDaily") -split "`n" | Select-String "Batteries"
> ```
> 应输出 `<DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>` 与 `<StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>`。

日常操作：

```powershell
Get-ScheduledTask -TaskName "JournalAlertDaily"                    # 查看状态
Start-ScheduledTask -TaskName "JournalAlertDaily"                  # 立刻手动跑一次
Disable-ScheduledTask -TaskName "JournalAlertDaily"                # 临时停用
Unregister-ScheduledTask -TaskName "JournalAlertDaily" -Confirm:$false   # 彻底删除
```

改时间：重跑上面的 `Register-ScheduledTask`，把 `-At` 改掉即可。

#### 07:30 时电脑处于不同状态，会发生什么

| 状态 | 结果 |
|---|---|
| 开机且已登录 | 准时运行，准时推送 |
| 睡眠 / 休眠 | **不会唤醒**（未开 `WakeToRun`，且电池供电下 Windows 的唤醒定时器本身也是禁用的）；下次开机登录后由 `StartWhenAvailable` 补跑 |
| 完全关机 | 同上，下次开机登录后补跑 |
| 开着但没人登录（锁屏/注销） | 不会运行（任务是 InteractiveToken，要求已登录会话）；登录后补跑 |

**补跑不会漏文献。** 时间窗是自适应的：`max(配置的 3 天, 距上次成功运行的天数 + 1)`，上限为 `max_catchup_days`（默认 30 天）。所以电脑关了两周也不会漏掉中间的文献。用 `--days N` 手动指定时关闭该自适应。

#### 想让睡眠中的电脑也在 07:30 自动醒来跑（可选）

```powershell
# 1) 打开任务的唤醒开关
$t = Get-ScheduledTask -TaskName "JournalAlertDaily"
$t.Settings.WakeToRun = $true
Set-ScheduledTask -TaskName "JournalAlertDaily" -Settings $t.Settings

# 2) 关键补充：默认只在插电时允许唤醒，电池下要单独打开
powercfg /setdcvalueindex SCHEME_CURRENT SUB_SLEEP RTCWAKE 1
powercfg /setactive SCHEME_CURRENT
```

第 2 步不能省——Windows 默认「交流电启用 / 电池禁用」唤醒定时器，不然拔了电源照样叫不醒。代价是 07:30 电脑会短暂亮起或转一下风扇；电脑完全关机时仍无法唤醒（只有极少数机型支持关机定时开机）。

### 8.3 方式 C：开机自启

把 `run_daily.cmd` 的快捷方式放进启动文件夹：`Win+R` → `shell:startup` → 把快捷方式粘进去。缺点是每次开机才跑，不是固定时间。

### 8.4 三种方式怎么选

| | GitHub Actions | Windows 计划任务 | 开机自启 |
|---|---|---|---|
| 电脑要开机 | ❌ | ✅ | ✅ |
| 固定时间 | ✅ 07:30 | ✅ | ❌ 开机时间 |
| 免费 | ✅ 公开仓库完全不花钱 | ✅ | ✅ |
| 适合 | **长期、省心（推荐）** | 想完全本地、不联网到 GitHub | 临时 |

> ⚠️ **本机计划任务和云端 Actions 请只开一个。** 两边各有独立的去重台账，同时开会把同一批文献推两次。

---

## 9. 换电脑迁移

**代码可以直接复制**（纯标准库、无绝对路径、无注册表依赖），但有 **1 件事必须先删、2 件事必须重做、1 件事必须决策**。

### 第 1 步：复制时排除这些（都是本机运行痕迹）

推荐用 `robocopy`，它会自动跳过被排除的目录：

```powershell
robocopy "D:\journal-alert" "E:\apps\journal-alert" /E ^
  /XD __pycache__ logs reports _probe
```

> `robocopy` 的返回码 1–7 都表示成功（1 = 复制了文件），只有 ≥8 才是出错。所以别被它的退出码吓到。

注意上面**刻意没有排除 `state/`**——这是唯一需要你决策的一项（见下）。

| 排除项 | 原因 |
|---|---|
| `logs/` | 旧日志；`runner.log` 里还写着旧电脑的 Python 路径 |
| `reports/` | 旧日报，纯占地方 |
| `_probe/` | 排查数据源时的临时脚本 |
| `__pycache__/` | Python 字节码缓存 |

**需要你决策的一项：`state/` 要不要一起复制？**

* **一起复制**（推荐）→ 两台电脑共享已读历史，新电脑不会重复推送你在旧电脑上已看过的文献。
* **排除掉** → 新电脑从零开始，第一次运行会把时间窗内所有文献都当成新的。

> 反过来提醒：如果两台电脑都注册了每日任务，各自维护独立台账，那么同一批新文献会在两台机器上各推送一次。要么只在一台机器上开任务，要么定期同步 `state/`。

### 第 2 步：装 Python

见 [第 2.1 节](#2-快速开始)。装完新开一个 PowerShell 窗口，输入 `python -V` 验证。

### 第 3 步：环境自检

```powershell
E:\apps\journal-alert\run_daily.cmd --doctor
```

### 第 4 步：重新注册计划任务（必须重做）

**计划任务存在每台电脑自己的任务计划程序里，不会跟着文件夹走。** 在**新电脑上**按 [第 8.2 节](#8-每天自动运行) 的命令重跑一次。

> 如果新电脑就是用 GitHub Actions，这一步可以跳过——那边与机器无关。

### 第 5 步：推送密钥

密钥**跟人不跟机器**，同一串 SendKey 在新电脑上照样推到你的微信。照 [第 7 节](#7-微信推送) 填一次 `config.local.json`，然后：

```powershell
E:\apps\journal-alert\run_daily.cmd --test-push
```

### 第 6 步：立即验证一次完整运行

```powershell
E:\apps\journal-alert\run_daily.cmd
```

无参数运行 = 计划任务模式：不往屏幕上打印，全部输出写进 `logs\run-last.log`。跑完后检查：

```powershell
Get-Content "E:\apps\journal-alert\logs\runner.log" -Tail 3   # 应看到 exit=0
Get-ChildItem "E:\apps\journal-alert\reports"                 # 应生成当天的 .md
```

也可以直接触发计划任务来验证（这才是真正的生产路径）：

```powershell
Start-ScheduledTask -TaskName "JournalAlertDaily"
```

### 需要整套照抄的改动清单

复制到新电脑后，只有这几处与路径有关，且都**不需要手工改**：

| 位置 | 是否硬编码路径 | 说明 |
|---|---|---|
| `run.py` / `jalert\*.py` | ❌ 无 | 项目根目录由 `__file__` 推导，放哪都行 |
| `run_daily.cmd` | ❌ 无 | 用 `%~dp0` 定位自身，自动搜索 Python |
| `config.json` | ❌ 无 | `reports`/`logs` 都是相对路径 |
| 计划任务 | ✅ 有 | 必须用新路径重新注册（第 4 步） |

### 日志在哪

| 文件 | 内容 |
|---|---|
| `logs\jalert-YYYY-MM.log` | **最详细**：每次抓取、每本刊每个数据源的条数与耗时、失败原因。按月分文件 |
| `logs\run-last.log` | 最近一次运行的完整控制台输出（含崩溃 traceback），**每次运行覆盖**，不会无限增长 |
| `logs\runner.log` | 只记启动时间、选中的 Python 路径、退出码。便于快速看「昨天到底跑没跑」 |

---

## 10. 数据源

**当前实际抓取清单以 `config.json` 的 `journals` 数组为准：以下 26 本全部启用，按偏好顺序排列。** 每日流程只抓取这些启用的期刊；卡片页也会从历史日报中筛掉清单之外的旧期刊。历史 Markdown 日报保留原样。

| 序号 | 期刊 | 配置的数据源 |
|---:|---|---|
| 1 | Nature | RSS + OpenAlex + Crossref |
| 2 | Science | RSS + OpenAlex + Crossref |
| 3 | PNAS（The Proceedings of the National Academy of Sciences） | RSS + OpenAlex + Crossref |
| 4 | Nature Climate Change | RSS + OpenAlex + Crossref |
| 5 | Nature Energy | RSS + OpenAlex + Crossref |
| 6 | Nature Geoscience | RSS + OpenAlex + Crossref |
| 7 | Nature Sustainability | RSS + OpenAlex + Crossref |
| 8 | Nature Cities | RSS + OpenAlex + Crossref |
| 9 | Nature Communications | RSS + OpenAlex + Crossref |
| 10 | Nature Reviews Earth & Environment | RSS + OpenAlex + Crossref |
| 11 | Science Advances | RSS + OpenAlex + Crossref |
| 12 | One Earth | RSS + OpenAlex + Crossref |
| 13 | Energy & Environmental Science | OpenAlex + Crossref |
| 14 | Environmental Science & Technology | OpenAlex + Crossref |
| 15 | Renewable & Sustainable Energy Reviews | RSS + OpenAlex + Crossref |
| 16 | Renewable Energy | RSS + OpenAlex + Crossref |
| 17 | Annual Review of Environment and Resources | OpenAlex + Crossref |
| 18 | Applied Energy | RSS + OpenAlex + Crossref |
| 19 | Earth's Future | RSS + OpenAlex + Crossref |
| 20 | Global Environmental Change | RSS + OpenAlex + Crossref |
| 21 | Journal of Cleaner Production | RSS + OpenAlex + Crossref |
| 22 | Environmental Research Letters | RSS + OpenAlex + Crossref |
| 23 | Geophysical Research Letters | RSS + OpenAlex + Crossref |
| 24 | Energy Economics | RSS + OpenAlex + Crossref |
| 25 | npj Clean Energy | RSS + OpenAlex |
| 26 | npj Climate and Atmospheric Science | RSS + OpenAlex + Crossref |

23 本配置了 RSS，3 本使用 OpenAlex + Crossref；npj Clean Energy 的 Crossref 通道关闭。以上表示配置通道，不代表每次运行都会成功；实际状态以当日日报的“数据源状态”为准。单一数据源失败不会影响其他通道。

Nature RSS 中的新闻/评论/播客通过 DOI 前缀 `10.1038/d41586` 排除。OpenAlex/Crossref 偶有网络超时，流程会重试并记录逐刊状态。

---

## 11. 故障排查

| 现象 | 原因与处理 |
|---|---|
| 报告里「数据源状态」出现 ❌ | 正常现象，单个源失败不影响整体。常见原因：出版商反爬（ACS/IOP/ScienceDirect 常见 403）、对方临时故障。会靠 OpenAlex/Crossref 兜底 |
| 一次运行时间很长 | OpenAlex 大刊（如 Science、Nature Communications）返回条数多，加上失败重试会慢。可以 `--sources rss` 只用 RSS 提速，或在 `window.max_items_per_journal` 调小 |
| 推送没收到 | 看 `logs/jalert-YYYY-MM.log` 里 `push ... FAIL` 那行。最常见是 SendKey 填错，或微信没关注服务号。详见 [第 7.4 节](#7-微信推送) |
| 报告里空空的 | 看日志里 `keyword matched X/Y`。若 Y 很大而 X=0，说明关键词 `terms` 没覆盖到实际用词，去 `config.json` 加词 |
| 想重看某天 | 直接打开 `reports\YYYY-MM-DD.md`；历史台账查 `state\seen.sqlite` 的 `articles` 表 |
| 想重新推送一次 | 删掉 `state/seen.sqlite` 里对应行即可（或简单删库重来，会重新报告时间窗内所有文献） |
| `runner.log` 里写 `no usable Python 3 found` | 装 Python 并勾选 `Add python.exe to PATH`，或让 DSH 装一份运行时 |
| `--doctor` 显示写入权限不可写 | 别放在 `C:\Program Files` 等受保护目录，换 `D:\`、`E:\` 或用户目录 |
| `--doctor` 显示海外站点全部 FAIL | 这台机器的网络策略挡住了 Python。检查代理设置与安全软件白名单 |
| 计划任务显示「就绪」但从没执行过 | 检查是否勾了「只在交流电下运行」；用 [第 8.2 节](#8-每天自动运行) 的 `$settings` 重注册一次 |
| 日报是空的（刚换电脑） | 正常——`state/` 是从旧电脑复制过来的，所有文献都算已读。删掉 `state\seen.sqlite` 再跑一次 |
| 想换回全新开始 | 删掉 `state\` 和 `reports\` 整个目录，下次运行会重新报告时间窗内全部文献 |
| 云端日报文件名日期差一天 | 说明 `TZ` 没生效。确认工作流的 job 级 `env:` 里有 `TZ: Asia/Shanghai` |
| 本地和 Actions 同时跑 | 会各自基于自己那份台账判断「新增」，可能重复推送。只开一边，或跑完先同步 |
| 同一天手动重跑，日报条目变少 | 设计行为：报告只含**本次运行**的新增，同一天第二次运行会把当天报告覆盖成只剩第二次的新增。每天只跑一次定时任务不会遇到 |

---

## 12. 个人仓库维护

- GitHub Actions 每天 07:30（北京时间）运行；也可在仓库的 **Actions → journal-alert daily → Run workflow** 手动触发。
- `state/seen.sqlite`、`reports/` 和 `docs/index.html` 由工作流更新并提交，`notes/` 由你手动维护。
- 仓库应保持私有。不要将 `/docs` 发布到默认公开的 GitHub Pages；私有站点访问能力取决于 GitHub 套餐和站点权限设置。
- `output.keep_days` 默认保留 365 天日报。删除或重置 `state/seen.sqlite` 会使时间窗内的论文重新被视为新文献。
- 阅读状态、收藏和网页内笔记保存在当前浏览器的 `localStorage`，不会跨浏览器或设备同步；重要内容可用网页上的“导出笔记”下载为 Markdown，或另存到 `notes/`。

---

## 13. 政策参数提取与个人审核

政策页的「参数研究」是个人入口，需密码。公开浏览政策不需要密码。

日常使用：每天 08:15 只更新政策列表。需要分析参数时，打开政策页，进入「参数研究」，点「运行分析」，勾选文件后按页面提示到 GitHub Actions 手动运行。然后逐条通过、修正、驳回或补漏。审核记录保存在当前浏览器，请定期用页面上的「导出研究备份」。

本机命令：

```powershell
python -m jalert.policy_cn --new-only
python -m jalert.policy_intl --new-only
python -m jalert.params.pipeline --files "https://example.test/policy"
python -m jalert.policy_render
python -m jalert.params.gate
```

不带 `--files` 时，本机命令仍可按旧规则处理待分析队列。`python -m jalert.params.gate` 只写入密码哈希。云端模型默认关闭；只有仓库变量 `CEPE_AI_FREE_ENABLED=true` 且配置了 `CF_ACCOUNT_ID`、`CF_API_TOKEN` 时才会调用 Cloudflare 免费模型。测试可设 `CEPE_AI_MOCK=1`。历史全库模型补提默认关闭，需要时再设 `CEPE_BACKFILL_ENABLED=true`。

---
## 许可证

MIT，见 [LICENSE](LICENSE)。
