# Changelog

KOL Workbench 的重要变更记录在此文件中。

格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)。当前仓库尚未使用语义化版本标签，因此历史版本按发布日期和合并提交记录。

## [Unreleased]

### Changed

- `Find KOLs` 新增可选 EgoLite 真实浏览器兜底，只在普通搜索候选不足时触发。
- Instagram/TikTok 默认先超额发现身份，再做个人创作者、待审核与非 KOL 分类。
- 搜索结果明确区分 `no_results`、`captcha`、`rate_limited`、`timeout` 和来源错误。
- Reddit Arctic Shift 改用活跃社区支持的 `query` 搜索，并增加总时间预算与限流短路。
- Scrapling 社媒探测改为显式启用，并置于可终止的独立进程内，不再默认阻塞手动监控。
- `Find KOLs` 新增可选 Agent Reach/OpenCLI Instagram 登录态增强，并保留公共网页兜底。
- OpenCLI 主页与近期内容信号用于补充粉丝量、账号类型和主题判断；缺少稳定帖子 URL 的行不会被写成内容证据。
- OpenCLI 登录、限流、超时和返回结构异常会单独记录并将运行标为部分完成，不再等同于 0 个结果。
- `last30days` 保留 Reddit、YouTube 和公开网页信号；Instagram/TikTok 不再提示额外付费抓取器配置。
- 重构 README，按安装、首次使用、核心工作流、准确性边界、更新和自检组织团队使用说明。
- `Find KOLs` 改用可终止的顺序公共查询，并保留真实逐查询进度。
- 首页默认执行 4 条查询，并在 45 秒总预算后保留可用的部分结果。
- `Find KOLs` 将已确认个人创作者、身份待核验账号和明确非 KOL 分成三个结果区。
- 常见骑行主题增加有限同义短语扩展，Instagram 查询保留一条地域定向并使用其余预算提升主题召回。
- YouTube 多查询改为受预算约束的并行搜索，原生搜索超时后自动降级到免费公开网页频道搜索。

### Fixed

- 修复公共搜索线程在页面返回后继续运行、重复点击进一步放大限流的问题。
- 修复 Firecrawl 将搜索词写入证据文本，以及非平台 URL 仅因正文提及域名而通过的问题。
- 修复监控评分混入其他历史运行、部分失败仍返回成功退出码的问题。
- 修复候选删除时先删父记录导致 SQLite 外键失败的问题。
- 修复 CSV 单元格可被不可信公开文本触发公式执行的问题。
- 修复旧版 Streamlit 不支持 `segmented_control(required=...)` 导致页面无法打开的问题。
- 修复 YouTube 单查询和频道资料补充可能分别阻塞 60 秒和 30 秒的问题。
- 修复 Instagram/TikTok 多条公开网页查询串行执行导致页面长时间转圈的问题。
- 修复 EgoLite 沿用过度精确查询、无法把帖子结果作者映射回 KOL 主页的问题。
- 修复 `creator program` 被误判为个人创作者，以及产品型账号混入 KOL 名单的问题。
- 修复缺失粉丝量时传播评分暗中按 1,000 粉计算的问题。
- 修复超时、空结果或部分结果被缓存 24 小时，导致重试仍无结果的问题。
- 修复中断搜索永久保留为 `running`，以及 0 候选结果缺少明确状态的问题。
- 修复 `unknown / needs_review` 账号被计入 KOL 主名单并进入下载文件的问题。
- 修复 Instagram 相关性判断使用 URL 文本、以及聚合搜索摘要污染主页地域判断的问题。
- 修复 Shop、Store、Foundation 等商业或组织式名称未被识别，和实名个人账号无法与主题主页区分的问题。

## [2026-07-28] - Evidence-aware discovery and quality pool

提交：[fdee968](https://github.com/ykopp/kol-workbench-public/commit/fdee968ec3dd099c021724060a4a6d0fc6aa012b)

### Added

- 支持提交 YouTube、Instagram 或 TikTok 创作者主页，召回并评分相似 KOL。
- 新增合作复盘评分和 `promising` / `proven` 优质池。
- 新增搜索运行记录、证据记录、审核事件和监控候选桥接。
- 新增相似度、替代参考分、证据覆盖率、相似原因和未知字段。
- 新增缓存、文件锁和原子写入，保护多人或并发审核数据。
- 新增前端工作流、证据契约、合作复盘、监控桥接和持久化测试。

### Changed

- 优化 Streamlit 导航、搜索表单、审核、分析、推荐和监控页面。
- 强化候选去重、平台身份、证据时效、评分置信度和导出字段。
- 改进舆情监控采集、评分、日报、周报和持久化流程。
- 公开名称统一为 KOL Workbench。
- 一键更新器改用 `ykopp/kol-workbench-public`，并兼容旧仓库地址自动迁移。

### Fixed

- 修复多文件审核并发时可能产生的数据不一致。
- 修复缺失数据被误当成低表现的部分评分路径。
- 修复监控结果缺少可追溯作者或时间窗口约束时进入候选池的问题。
- 修复更新器在仓库改名后拒绝既有团队副本的问题。

### Verification

- 本地完整自检通过：280 项测试。
- GitHub Actions `self-check` 通过。
- 隐私扫描、编译、模拟 10 人名单和数据健康检查通过。

## [2026-07-21] - Targeted search and social discovery accuracy

提交：

- [82b7025](https://github.com/ykopp/kol-workbench-public/commit/82b7025e8558bdc200999f0a75bee3450ffa96bc)
- [080fc66](https://github.com/ykopp/kol-workbench-public/commit/080fc666bed55aa8e0d6a1b4846b2d810e56ea47)
- [7dc33b8](https://github.com/ykopp/kol-workbench-public/commit/7dc33b84016bd3d47aeed2c5b1aca1ebf0fdd93c)

### Added

- 新增创作者类型、年龄、受众、兴趣、语言和粉丝区间定向条件。
- 新增 `Rank all` 与 `Evidence only` 两种目标画像筛选方式。
- 新增 macOS 和 Windows 一键更新入口。
- 新增搜索缓存、近期搜索状态和同条件结果变化统计。

### Changed

- 改进 Instagram Open Graph 资料补充。
- TikTok 身份以证据视频作者为主要来源。
- 搜索结果按主页、handle、平台和内容证据去重。
- 搜索查询、结果数量和候选来源进入可审计 diagnostics。

### Fixed

- 识别并默认排除 IBD 门店、品牌、媒体和机构账号。
- 公开证据不足的账号改为 `unknown` / `needs_review`，不再直接描述为个人 KOL。
- 修复部分 Instagram/TikTok 搜索结果数量少、身份错配和陈旧缓存问题。

## [2026-07-20] - YouTube quick search

提交：[aeb7064](https://github.com/ykopp/kol-workbench-public/commit/aeb70646accb6cff6916187ddeadf2fe7ba234c2)

### Added

- 首页快速搜索增加 YouTube。
- 免费 `yt-dlp` 搜索保留频道主页和具体视频证据。
- 在有限搜索预算内补充公开频道简介和订阅量。

## [2026-07-17] - Initial public team release

提交：

- [0d704f1](https://github.com/ykopp/kol-workbench-public/commit/0d704f1677366273ff7d36bd6b4a8481b968bc13)
- [4024821](https://github.com/ykopp/kol-workbench-public/commit/40248218bd745ac013d21532d8eec70b808334ff)

### Added

- 发布可供团队本地运行的 Streamlit KOL 工作台。
- 提供 TikTok 和 Instagram 免费公开候选发现。
- 提供零 API 快速搜索、CSV/TSV 导出和虚构演示数据。
- 提供 L1 采集、L2 分析、L3 推荐和候选库基础流程。
- 提供 PR 与公开社媒监控基础能力。
- 提供 `.env.example`、隐私忽略规则、启动脚本和自检流程。

### Security

- 公开仓库不包含 API key、token、浏览器状态、真实联系方式、运行数据库或个人绝对路径。

[Unreleased]: https://github.com/ykopp/kol-workbench-public/compare/main...HEAD
[2026-07-28]: https://github.com/ykopp/kol-workbench-public/compare/82b7025e8558bdc200999f0a75bee3450ffa96bc...fdee968ec3dd099c021724060a4a6d0fc6aa012b
[2026-07-21]: https://github.com/ykopp/kol-workbench-public/compare/aeb70646accb6cff6916187ddeadf2fe7ba234c2...82b7025e8558bdc200999f0a75bee3450ffa96bc
[2026-07-20]: https://github.com/ykopp/kol-workbench-public/compare/0d704f1677366273ff7d36bd6b4a8481b968bc13...aeb70646accb6cff6916187ddeadf2fe7ba234c2
[2026-07-17]: https://github.com/ykopp/kol-workbench-public/commits/main/
