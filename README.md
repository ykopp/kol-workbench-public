# KOL Workbench

KOL Workbench 是一个供个人和小团队本地使用的 KOL 研究工作台，覆盖候选发现、证据审核、相似创作者搜索、合作评分、推荐建议和公开社媒监控。

系统默认使用免费公开网页数据，不要求平台 API，也不需要登录 Instagram、TikTok 或 YouTube。公开搜索适合建立可复核的候选名单，不等同于平台官方全量数据库。

- 支持平台：YouTube、Instagram、TikTok
- 辅助监控：YouTube、Reddit、公开网页
- 运行方式：本地 Python + Streamlit Web 界面
- 公开仓库：<https://github.com/ykopp/kol-workbench-public>
- 版本记录：[CHANGELOG.md](CHANGELOG.md)
- 详细操作与数据契约：[RUNBOOK.md](influencer_marketing_system/RUNBOOK.md)

## 5 分钟开始使用

### 1. 安装要求

- Python 3.11 或更高版本
- Git
- 可访问 GitHub 的网络

不需要额外安装桌面应用程序。

### 2. 获取项目

```bash
git clone https://github.com/ykopp/kol-workbench-public.git
cd kol-workbench-public
```

不要使用 GitHub 的 `Download ZIP` 安装团队工作副本。ZIP 目录没有 Git 历史，无法使用一键更新。

### 3. 一键启动

- macOS：双击 `launch.command`
- Windows：双击 `launch_windows.bat`

首次启动会：

1. 在项目内创建独立的 `.venv` Python 环境。
2. 安装依赖。
3. 生成不会覆盖用户数据的虚构演示数据。
4. 在浏览器打开 <http://localhost:8501>。

以后再次启动只会在依赖变化或环境损坏时修复环境。

> 系统固定监听 `127.0.0.1`，没有远程访问认证。不要将其改成 `0.0.0.0`，也不要通过端口转发或公网代理暴露。

## 第一次生成 KOL 名单

1. 打开 `Find & review > Find KOLs`。
2. 选择 YouTube、Instagram 或 TikTok。
3. 填写目标市场和产品、内容或创作者主题。
4. 在 `Target profile` 中按需设置创作者类型、年龄、受众、语言、兴趣和粉丝区间。
5. 点击 `Find KOLs`。
6. 检查证据链接、账号类型、缺失字段和匹配置信度。
7. 下载 CSV/TSV，或将候选送入 `Evidence review`。

默认搜索免费公开网页，并将相同条件缓存 24 小时，减少重复访问和搜索限流。`Offline demo` 会生成可下载的虚构名单，适合培训和流程测试，不可用于真实联络。

## 核心工作流

### 1. 发现与审核

`Find KOLs` 根据主题、市场和目标画像召回候选。系统从搜索结果中提取主页、handle 和内容证据，并区分：

- `creator`：个人创作者或可确认的创作者账号
- `ibd_retailer`：独立经销商或门店
- `brand`：品牌账号
- `media_publisher`：媒体或内容机构
- `organization`：组织、协会或企业
- `unknown`：公开证据不足，需人工确认

KOL 主名单只保留已有公开证据确认的个人创作者。`unknown` 账号进入单独的
`Identity Review` 区，不计入 KOL 数量，也不进入 KOL 下载名单；明确的门店、品牌、
媒体和机构账号进入 `Filtered Non-KOL`。两类结果和原因都保留，便于人工核验和审计。

候选审核状态为：

- `pending`：等待审核
- `needs_evidence`：证据不足
- `approved`：批准进入创作者资料库
- `rejected`：拒绝，并保留原因

只有 `approved` 候选会进入正式创作者资料库并参与后续评分。

### 2. 定向找 KOL

`Target profile` 支持：

- 创作者类型：评测、通勤、运动员、教练、生活方式、科技
- 创作者年龄：只使用公开文字中的明确证据，不根据头像推断
- 受众年龄与性别侧重：属于内容主题代理判断，不是平台后台数据
- 受众兴趣与内容语言
- 粉丝量区间

`Rank all` 会优先排列有匹配证据的候选，同时保留未知项供人工复核。`Evidence only` 只保留所有已选条件都有证据且匹配的候选，适合二次收窄。

阅读结果时应同时查看：

- `target_match_score`：已有证据与目标画像的匹配程度
- `target_evidence_coverage`：有多少条件能够被验证
- `target_unknown_fields`：仍然缺少哪些数据

### 3. 找相似 KOL

打开 `Analysis & recommendations > Similar creators`：

- `KOL link`：提交一个 YouTube、Instagram 或 TikTok 创作者主页，搜索相似账号
- `Quality pool`：根据历史合作效果、成本效率、内容质量、执行和品牌适配评分建立优质池
- `Compare current pool`：只比较本地资料库和候选池，不访问公开网络

一次高分合作进入 `promising`；至少两次同一细分类型的成功合作，并达到分数和证据要求后，才进入 `proven`。

相似结果包含：

- `similarity_score`：内容、平台、市场和规模等特征的相似度
- `replacement_score`：考虑证据覆盖后的替代参考分
- `similarity_confidence`：可比较维度的证据覆盖率
- `similarity_reasons`：相似原因
- `similarity_unknown_fields`：缺失数据

外部搜索得到的相似账号仍需通过 `Evidence review`，不会直接进入合作推荐。

### 4. 分析与合作建议

- `L1 Collection`：采集并整理创作者资料和内容证据
- `L2 Analysis`：计算内容质量、传播、受众匹配、技能和综合分
- `L3 Outreach`：按曝光、评测背书、转化和竞品受众目标生成建议

系统会展示评分置信度、代表内容、缺失数据、建议合作形式和预算区间。预算只用于初筛，正式报价、授权范围、品牌安全和受众真实性必须人工确认。

### 5. PR 与社媒监控

`PR & competitor monitor > PR & social monitor` 可手动运行 YouTube、Reddit 和公开网页监控。系统不包含定时任务。

只有包含公开内容链接、可追溯作者主页，且未被判定为品牌、门店、媒体或机构的个人创作者，才能送入候选审核。

## 搜索能力与准确性边界

| 平台 | 默认免费来源 | 适合用途 | 主要限制 |
| --- | --- | --- | --- |
| YouTube | `yt-dlp` 公开视频搜索；超时后降级到公开网页 | 频道发现、视频证据、公开订阅量补充 | 不是 YouTube 官方完整索引 |
| Instagram | 公开搜索结果页与 `ddgs` | 主页线索、公开内容证据 | 登录后内容、私密账号、地域限制可能不可见 |
| TikTok | 公开搜索结果页与 `ddgs` | 作者身份、视频证据、主题发现 | 页面反爬、地区和搜索引擎收录会影响覆盖 |
| Reddit | 公开接口或可选 OAuth | 话题和口碑监控 | 不作为 KOL 粉丝与受众数据源 |
| 公开网页 | 搜索引擎或可选 Firecrawl | PR、媒体提及和跨平台证据 | 结果依赖网页收录和来源质量 |

系统遵循以下原则：

- 搜索词本身不算候选证据。
- 常见主题短语会使用有限同义表达扩展召回，但页面标题或摘要仍必须提供主题证据。
- 缺失粉丝、发布时间、观看或点赞时保持 `unknown`，不按真实低表现计分。
- `unknown` 身份不会被描述为已确认个人 KOL。
- 只有主页证据的 Instagram/TikTok 账号不会被自动认定为目标地区，地域保持 `Needs Review`。
- 年龄、受众和地域不能从头像、姓名或刻板印象推断。
- 新候选必须先审核，再进入分析和合作建议。
- 免费公开搜索适合可信初筛，不适合自动决定预算或替代平台后台数据。

## 可选增强配置

基础搜索、离线演示和 Web 界面不需要 API。如团队决定启用增强来源：

```bash
cp .env.example .env
```

按需填写团队自己申请并获准使用的变量：

| 变量 | 用途 | 是否必需 |
| --- | --- | --- |
| `FIRECRAWL_API_KEY` | Firecrawl Cloud | 否 |
| `FIRECRAWL_API_URL` | Firecrawl 自托管实例 | 否 |
| `REDDIT_CLIENT_ID` / `REDDIT_CLIENT_SECRET` | Reddit OAuth | 否 |
| `LAST30DAYS_SCRIPT` / `LAST30DAYS_PYTHON` | 本机 last30days 适配器 | 否 |
| `YOUTUBE_API_KEY` | 预留给团队自行扩展 YouTube Data API | 否，当前首页不读取 |

`.env`、数据库、浏览器状态、搜索结果、导出、报告和真实业务数据默认被 Git 忽略。不要提交 API key、token、cookie、浏览器 profile、真实联系方式或本机绝对路径。

## 一键更新

更新前关闭正在运行的页面和终端窗口：

- macOS：双击 `update.command`
- Windows：双击 `update_windows.bat`

更新器只允许官方仓库，且只对干净的 `main` 分支执行 fast-forward。它不会覆盖本地源码改动，也不会删除被 Git 忽略的数据。

旧仓库地址会自动迁移到：

```text
https://github.com/ykopp/kol-workbench-public.git
```

如果更新器提示源码有本地改动，应先确认这些改动是否需要保留，不要使用强制重置。

## 命令行安装与运行

不使用一键启动时：

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python scripts/bootstrap_demo_data.py
streamlit run influencer_marketing_system/app.py --server.address 127.0.0.1
```

Windows 激活环境：

```powershell
.venv\Scripts\activate
```

模拟生成 10 个 KOL：

```bash
python -m influencer_marketing_system.scripts.team_quickstart \
  --platform youtube \
  --market "North America" \
  --topic "smart bike helmet, urban cycling" \
  --max-results 10 \
  --simulate \
  --no-persist
```

刷新数据并运行分析：

```bash
python -m influencer_marketing_system --mode brand --platforms youtube,instagram,tiktok
python -m influencer_marketing_system.layer2_analysis.pipeline
python -m influencer_marketing_system.layer3_outreach.pipeline
```

手动运行一轮监控：

```bash
python sentiment_monitor/scripts/run_pipeline.py weekly --days 7 --web-source auto
```

更多搜索参数、导入格式和数据文件说明见 [RUNBOOK.md](influencer_marketing_system/RUNBOOK.md)。

## 自检与开发

运行完整自检：

```bash
python scripts/self_check.py
```

自检包括：

- 隐私和常见密钥特征扫描
- Python 编译
- 离线模拟 KOL 名单
- 数据健康检查
- 单元与集成测试

只运行测试：

```bash
python -m pytest -q influencer_marketing_system/tests sentiment_monitor/tests
```

GitHub Actions 会在 push 和 pull request 时重复执行自检。

## 数据与隐私

公开仓库只包含程序、测试、通用配置和虚构演示数据，不包含：

- 真实 KOL 名单或联系方式
- 内部预算和历史合作记录
- API key、token 或 cookie
- 个人浏览器登录状态
- 作者本机路径

演示账号和链接均为虚构数据，只用于理解页面、评分和导出流程，不可用于真实联系或投放决策。
