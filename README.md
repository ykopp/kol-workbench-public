# KOL Workbench

一个供个人或小团队本地使用的 KOL 发现、证据审核、合作评分和公开舆情监控工作台。仓库只包含程序、测试、通用配置与虚构演示数据，不包含真实 KOL 名单、联系方式、内部预算、历史合作记录、API 密钥或作者本机路径。

公开仓库：<https://github.com/ykopp/kol-workbench-public>

## 一键启动

需要 Python 3.11 或更高版本，不需要 API，也不需要登录 YouTube/Instagram/TikTok 浏览器账号。

- macOS：双击 `launch.command`。
- Windows：双击 `launch_windows.bat`。

首次运行会在仓库内安装独立环境并生成虚构演示数据；以后再次双击会直接启动，只有依赖清单变化或本地环境需要修复时才会重新安装。启动器会验证 Python 3.11+，并可自动恢复缺少 `pip` 的托管 `.venv`。浏览器通常会打开 <http://localhost:8501>。

本地启动器和仓库内 Streamlit 配置固定绑定 `127.0.0.1`，不会监听局域网接口。该工作台没有远程访问认证；不要通过 `--server.address 0.0.0.0`、端口转发或公网代理对外暴露。

## 一键更新

开始更新前先关闭正在运行的 KOL Workbench 页面和终端窗口。

- macOS：双击 `update.command`。
- Windows：双击 `update_windows.bat`。

更新器只会从官方 `ykopp/kol-workbench-public` GitHub HTTPS 或 SSH 地址，把干净的 `main` 分支安全快进到最新版本，然后自动启动系统。它不会执行强制覆盖，也不会改动被 Git 忽略的 `.env`、数据库、浏览器状态、搜索结果和导出文件。发现远程地址不匹配、源码有本地改动、当前不是 `main` 分支或无法连接 GitHub 时，更新器会停止并显示原因。

已经在使用旧版本的同事需要先在项目目录执行一次：

```bash
git pull --ff-only origin main
```

获得更新入口后，以后只需双击对应的更新文件。通过 GitHub ZIP 下载的目录没有 Git 历史，不能自动更新；应重新使用 `git clone https://github.com/ykopp/kol-workbench-public.git` 安装一次。

进入首页 `Find & review > Find KOLs`，选择平台、市场并填写产品或创作者主题；展开 `Target profile` 还可指定创作者类型、创作者年龄、受众年龄、受众侧重、兴趣、内容语言和粉丝区间。点击 `Find KOLs` 后默认只运行免费公开网页搜索，同一搜索条件会缓存 24 小时，避免重复查询。`Offline demo` 会完整生成可下载名单，但所有账号均为虚构对象，也不会写入真实候选库。页面的 `Recent searches` 会保留最近运行的成功、部分成功或失败状态，以及与上次同条件搜索相比的新增、重复和消失数量。

也可以使用命令行：

```bash
git clone https://github.com/ykopp/kol-workbench-public.git
cd kol-workbench-public
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python scripts/bootstrap_demo_data.py
streamlit run influencer_marketing_system/app.py --server.address 127.0.0.1
```

演示数据中的创作者均为虚构对象，链接使用 `example.invalid`，仅用于理解页面和评分流程，不能用于真实联系或投放决策。初始化脚本发现已有用户数据时不会覆盖。

## 主要能力

- `Find KOLs`：零 API 快速生成 YouTube/Instagram/TikTok 候选名单，可按目标画像排序或严格筛选并下载 CSV/TSV。
- `Creator library`：管理经审核的 KOL 资料与来源。
- `Evidence review`：审核从历史 skill 产物、公开网页搜索、监控或 CSV/TSV 导入的候选。
- `Similar creators`：提交一个 YouTube/Instagram/TikTok KOL 主页链接，或从合作优质池选择种子，向公开网络召回并评分新的相似 KOL。
- `L1 Collection`：采集并整理 YouTube、Instagram、TikTok、Reddit 候选和证据。
- `L2 Analysis`：计算内容质量、传播、受众匹配、技能和综合分，并显示置信度。
- `L3 Outreach`：按曝光、评测背书、转化、竞品受众四类目标输出合作建议与预算区间。
- `PR & Social Monitor`：手动运行 YouTube、Reddit 与公开网页监控，生成可追溯报告，并把有公开作者身份和内容证据的个人创作者送入候选审核。

所有采集和监控都由用户手动触发，不包含定时任务。

## 找相似 KOL 与合作优质池

进入 `Analysis & recommendations > Similar creators`，可选择三种模式：

1. `KOL link`：粘贴一个 YouTube、Instagram 或 TikTok 创作者主页，填写希望保持相似的主题，并搜索新的相似账号。
2. `Quality pool`：录入已完成合作的目标、实际/目标指标、成本效率、内容质量、执行和品牌适配评分；高分对象进入潜力或已验证优质池，再作为搜索种子。
3. `Compare current pool`：只比较历史库与现有候选，不访问公开网络。

一次高分合作只会进入 `promising`。至少两次同一细分类型的成功合作、分数和证据置信度均达标后，才进入 `proven`。缺失的效果或成本指标保持未知，不按零分处理；合规或品牌安全风险会阻止对象进入可用优质池。

相似搜索同时输出：

- `similarity_score`：内容、平台、市场和规模等公开特征的相似程度。
- `replacement_score`：证据覆盖惩罚后的替代代理分；只有提供目标画像证据时才会同时纳入目标匹配，`replacement_basis` 会说明计算依据。
- `similarity_confidence`：可比较维度的证据覆盖率。
- `similarity_reasons` 与 `similarity_unknown_fields`：可复核的相似原因和缺失数据。

所有外部召回结果仍先进入 `discovery_candidates.tsv`，必须在 `Evidence review` 审批后才能进入 L2/L3。合作复盘、优质池和每次种子搜索关系分别保存在本机被 Git 忽略的数据目录，不会提交到公共仓库。

## YouTube、TikTok 与 Instagram 搜索

系统现已支持 YouTube、TikTok 和 Instagram 的公开候选发现：

1. YouTube 首页搜索使用免费的 `yt-dlp` 公开视频搜索，并在有限预算内补充公开频道简介与订阅量，同时保留频道主页和具体视频证据，不需要 API key。
2. Instagram/TikTok 首页搜索使用免费的 `ddgs` 与公开搜索结果页；只运行用户填写的主题和市场词，默认最多 6 条查询。
3. 可导入浏览器或其他搜索工具导出的 CSV/TSV 搜索结果。
4. 可选使用用户自己的 Firecrawl 云端密钥，或自己部署的 Firecrawl 服务。
5. 每次运行保存搜索词、每条查询命中数、候选示例、来源和数据质量摘要。
6. 相同首页搜索缓存 24 小时，减少重复访问和免费搜索限流。

这项能力覆盖 YouTube 公开视频搜索，以及公开网页可检索到的 TikTok/Instagram 证据，不等同于任何平台的官方完整索引。平台未公开、需要登录、受地区限制或未被搜索引擎收录的账号可能无法发现；粉丝量、受众地域和内容表现仍需人工或合规数据源复核。

### 当前找 KOL 的逻辑

1. 将用户填写的产品或创作者主题拆成最多 5 个关键词组，并结合目标市场生成最多 12 条有界查询。
2. YouTube 使用 `yt-dlp` 公开视频搜索；Instagram/TikTok 使用免费公开网页搜索或用户导入的搜索结果。
3. 只接受结果标题或摘要中确实出现主题证据的记录，搜索词本身不算证据。
4. 从结果中提取频道或账号主页，并按主页、handle 和平台去重；具体视频或帖子作为 evidence URL 保留。
5. 根据公开名称、handle、标题和摘要区分 `creator`、`ibd_retailer`、`brand`、`media_publisher`、`organization` 和 `unknown`。
6. KOL 主名单默认排除明确的 IBD、品牌、媒体和机构账号；被排除对象仍在页面和 diagnostics JSON 中保留分类原因，便于审计或转到渠道/PR 工作流。
7. `unknown` 表示公开证据不足以确认个人身份，会保留为 `needs_review`，不会被描述为已确认个人 KOL。
8. 最终导出 CSV/TSV，并且只有 KOL 主名单会写入 discovery pool；评分前仍需补充粉丝、受众地域、近期内容和品牌安全证据。
9. 在 `Evidence review` 中选择候选并记录 `Approve`、`Needs evidence` 或 `Reject`。批准会把候选移入历史库和 `creator_profiles.tsv`；需补证据和拒绝会保留原因、审核人、时间及事件记录。未经批准的发现结果不会进入 L2/L3 合作评分。
10. 每次首页搜索都会写入 `data/processed/search_runs.jsonl`；记录不保存账号 handle、主页 URL、凭据或本机绝对路径。

### 定向找 KOL

`Target profile` 支持以下筛选条件：

- 创作者类型：评测、通勤、运动员、教练、生活方式、科技。
- 创作者年龄：只接受简介、标题等公开文字中的明确年龄，不根据头像或外貌推断。
- 受众年龄与性别侧重：基于公开内容主题做弱代理判断，不等同于平台后台受众数据。
- 受众兴趣与内容语言：用于扩展搜索词，并在候选公开文字中检查证据。
- 粉丝区间：有公开粉丝数时校验；没有时标记为未知，不当作低表现。

默认使用 `Rank all`：优先排列有匹配证据的候选，同时保留资料未知者供人工复核。`Evidence only` 只保留所有已选条件都有公开证据且全部匹配的候选，结果会更少，适合二次收窄而不是首次发现。

定向命令行示例：

```bash
python -m influencer_marketing_system.scripts.team_quickstart \
  --platform youtube \
  --market "North America" \
  --topic "smart bike helmet, urban cycling" \
  --creator-type reviewer \
  --creator-type commuter \
  --creator-age 25-34 \
  --audience-age 25-34 \
  --audience-focus all_genders \
  --audience-interests "urban commuting,e-bike safety" \
  --content-language english \
  --follower-min 10000 \
  --follower-max 500000 \
  --targeting-mode rank_all
```

导出的 `target_match_score` 只衡量已有证据是否匹配，`target_evidence_coverage` 衡量已选条件有多少能够验证；必须结合 `target_unknown_fields` 一起阅读。

示例命令：

```bash
python -m influencer_marketing_system \
  --mode brand \
  --platforms tiktok \
  --tiktok-live-max-queries 12 \
  --tiktok-live-max-results 40
```

导入公开搜索结果：

```bash
python -m influencer_marketing_system \
  --mode brand \
  --platforms tiktok \
  --tiktok-search-results-file ./my_tiktok_search_results.csv
```

## 配置自己的凭据

基础页面、首页候选搜索和离线演示都不需要 API，也不使用浏览器登录状态。只有在团队决定启用增强来源时才需要执行：

```bash
cp .env.example .env
```

然后只填写你或团队自己申请并获准使用的变量：

- `YOUTUBE_API_KEY`：预留给团队自行接入的 YouTube Data API；当前首页搜索不读取此变量。
- `FIRECRAWL_API_KEY`：使用自己的 Firecrawl Cloud 账户。
- `FIRECRAWL_API_URL`：连接自己的 Firecrawl 自托管实例。
- `REDDIT_CLIENT_ID` / `REDDIT_CLIENT_SECRET`：可选 Reddit OAuth。
- `LAST30DAYS_SCRIPT` / `LAST30DAYS_PYTHON`：可选本机 last30days 适配器。

这些变量都是可选增强项，不填写不会影响首页找 KOL、下载名单或查看演示数据。Instagram 登录态只用于高级 L1 指标补充，与 API 配置不是同一件事；默认团队流程两者都不需要。

`.env`、数据库、浏览器状态、运行结果、KOL 导出和报告默认被 Git 忽略。不要把 API key、token、cookie、个人浏览器 profile、真实联系方式或本机绝对路径提交到仓库。

## 手动运行

刷新候选并执行分析：

```bash
python -m influencer_marketing_system --mode brand --platforms youtube,instagram,tiktok
python -m influencer_marketing_system.layer2_analysis.pipeline
python -m influencer_marketing_system.layer3_outreach.pipeline
```

手动运行一轮舆情监控：

```bash
python sentiment_monitor/scripts/run_pipeline.py weekly --days 7 --web-source auto
```

监控完成后进入 `PR & competitor monitor > PR & social monitor`。只有与当前运行窗口对齐、包含公开内容链接、可追溯作者主页且未被判定为品牌/门店/媒体/机构的记录，才能通过 `Add selected to evidence review` 进入候选池；它们仍需人工批准后才会参与评分。

离线验证流程：

```bash
python -m influencer_marketing_system.scripts.team_quickstart \
  --platform youtube \
  --market "North America" \
  --topic "smart bike helmet, urban cycling" \
  --max-results 10 \
  --simulate \
  --no-persist
python sentiment_monitor/scripts/run_pipeline.py weekly --days 7 --web-source none
python scripts/self_check.py
```

模拟命令仍会经过正式的搜索结果解析、账号提取、去重、证据绑定和 CSV/TSV 导出，只跳过网络访问。成功后终端会显示名单文件位置。

更详细的参数和数据契约见 [RUNBOOK](influencer_marketing_system/RUNBOOK.md)。

## 数据边界

- 免费公开搜索适合发现线索，不是 YouTube/Instagram/TikTok 官方数据库。
- 缺失发布时间、观看、点赞或粉丝量时，系统会降低置信度并提示补充，不会把缺失值伪装成真实低表现。
- 预算为保守估算，正式报价、受众真实性、品牌安全和授权范围必须人工确认。
- 新候选应先进入 discovery pool，证据复核后再进入实际合作决策。
- 公开仓库的 `KOL_PR/` 故意保持空白；真实业务数据只应保存在团队批准的私有位置。

## 发布前自检

```bash
python scripts/self_check.py
```

自检包括编译、数据健康、单元与集成测试、个人路径/常见密钥特征扫描。CI 会在每次 push 和 pull request 时重复执行。
