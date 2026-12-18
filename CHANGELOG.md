# 网站更新日志

按发布日期倒序记录页面、阅读功能和数据来源的变化。点击每条记录中的提交编号，可以查看当次修改的文件和代码。日常新增论文见[文献日报](reports/)，完整记录见[提交历史](https://github.com/manyanjiang/Journal-learning/commits/main/)。

## 2026-12-19 · 第三版正式上线

[打开正式网站](https://manyanjiang.github.io/Journal-learning/) · [上线提交 a17cf3d](https://github.com/manyanjiang/Journal-learning/commit/a17cf3d69964897423ba9ef37d8d3902868c89c3)

### 阅读界面

- 顶部并列显示「文献阅读」与「AI 观察」，在同一页面切换。原来的 [AI 观察链接](https://manyanjiang.github.io/Journal-learning/ai.html)仍可使用。
- 页面改用白色背景。卡片底色代表主主题，左侧色条代表推荐等级，底部列出全部命中主题。
- 标题下按可用宽度显示最多三位作者。详情保留作者、摘要、日期、得分、关键词、原文和 DOI 等信息。
- 新增紧凑列表。电脑端使用左侧主题栏，手机端点「筛选」展开主题。点击「调整顺序」可拖动或用箭头移动主题。
- 支持按得分、发表日期、收录日期、期刊名或来源、原文标题排序。两个板块分别记住布局、排序和主题顺序。

### 笔记与引用

- 「导出与备份」可下载两个板块的全部 Markdown 笔记，包括已隐藏条目的笔记。导入前显示匹配结果，保留已有笔记。
- 可逐篇勾选或全选筛选结果，合并下载为一个 RIS 文件。详情页仍可单篇下载。
- 正式站沿用原浏览器中的收藏、已读、隐藏和笔记记录。预览站与正式站分别保存记录。更换设备或清除浏览器数据前，请先导出笔记。

### 每日更新与验证

- 每日任务使用第三版模板生成网页。中文标题按 DOI 或原文链接匹配，避免文献顺序改变后错配。修正了 GCAM/IAM 等带括号主题的识别。
- 上线时收录 1,064 篇论文和 3 条 AI 观察。26 项自动化测试通过，另在电脑和手机宽度下验证了页面切换、旧链接和模拟旧版阅读记录。

## 2026-12-19 · 第三版开放预览

[查看预览](https://manyanjiang.github.io/Journal-learning/preview/) · [提交 69bb50c](https://github.com/manyanjiang/Journal-learning/commit/69bb50c56ffcca7f448d025138cc010639b9af28)

在独立地址发布第三版交互原型，供分享和试用。预览使用发布时的文献快照，日常阅读请使用正式网站。

## 2026-12-18 · 新增 AI 观察

[提交 fe4d7a5](https://github.com/manyanjiang/Journal-learning/commit/fe4d7a5103a704ae231dbda69e30ed43e6c4111c)

新增能源与气候、科学发现、政策与社会、科研实践、重要进展五个栏目。每日抓取时将新增动态合并到原有微信日报。

## 2026-12-18 · 新增人工智能与科学应用主题

[提交 9b743f6](https://github.com/manyanjiang/Journal-learning/commit/9b743f6f60591891a0d4d082df16f70c18111cef) · [补抓清单](reports/人工智能与科学应用/2026-12-18.md)

新增第 14 个研究主题，纳入 Nature Machine Intelligence 和 Nature Computational Science，期刊增至 28 本。补抓 2026 年 10 月 18 日至 12 月 18 日的相关论文，新增 91 篇，为已有 44 篇补充 AI 标签。
