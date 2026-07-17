# Lumos KOL Workbench

一个供个人或小团队本地使用的 KOL 发现、证据审核、合作评分和公开舆情监控工作台。仓库只包含程序、测试、通用配置与虚构演示数据，不包含真实 KOL 名单、联系方式、内部预算、历史合作记录、API 密钥或作者本机路径。

公开仓库：<https://github.com/ykopp/lumos-kol-workbench-public>

## 5 分钟启动

需要 Python 3.11 或更高版本。Mac 用户首次使用可以双击 `bootstrap.command`，安装完成后双击 `start.command`。浏览器通常会打开 <http://localhost:8501>。

也可以使用命令行：

```bash
git clone https://github.com/ykopp/lumos-kol-workbench-public.git
cd lumos-kol-workbench-public
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python scripts/bootstrap_demo_data.py
streamlit run influencer_marketing_system/app.py
```

演示数据中的创作者均为虚构对象，链接使用 `example.invalid`，仅用于理解页面和评分流程，不能用于真实联系或投放决策。初始化脚本发现已有用户数据时不会覆盖。

## 主要能力

- `Historical Library`：管理经审核的 KOL 资料与来源。
- `Discover New KOLs`：从历史 skill 产物、公开网页搜索或 CSV/TSV 导入中发现候选。
- `L1 Collection`：采集并整理 YouTube、Instagram、TikTok、Reddit 候选和证据。
- `L2 Analysis`：计算内容质量、传播、受众匹配、技能和综合分，并显示置信度。
- `L3 Outreach`：按曝光、评测背书、转化、竞品受众四类目标输出合作建议与预算区间。
- `PR & Social Monitor`：手动运行 YouTube、Reddit 与公开网页监控，生成可追溯报告。

所有采集和监控都由用户手动触发，不包含定时任务。

## TikTok 与 Instagram 搜索

系统现已支持 TikTok 和 Instagram 的公开网页候选发现：

1. 默认使用免费的 `ddgs` 与公开搜索结果页，生成多组品类、场景、竞品和地区查询。
2. 可导入浏览器或其他搜索工具导出的 `title,snippet,url,query` CSV/TSV。
3. 可选使用用户自己的 Firecrawl 云端密钥，或自己部署的 Firecrawl 服务。
4. 每次运行保存搜索词、每条查询命中数、候选示例、来源和数据质量摘要。

这项能力覆盖“公开网页可检索到的 TikTok/Instagram 证据”，不等同于平台官方站内完整索引。平台未公开、需要登录、受地区限制或未被搜索引擎收录的账号可能无法发现；粉丝量、受众地域和内容表现仍需人工或合规数据源复核。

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

基础页面和免费公开网页搜索不需要 API。需要增强数据时执行：

```bash
cp .env.example .env
```

然后只填写你或团队自己申请并获准使用的变量：

- `YOUTUBE_API_KEY`：提高 YouTube 搜索稳定性。
- `FIRECRAWL_API_KEY`：使用自己的 Firecrawl Cloud 账户。
- `FIRECRAWL_API_URL`：连接自己的 Firecrawl 自托管实例。
- `REDDIT_CLIENT_ID` / `REDDIT_CLIENT_SECRET`：可选 Reddit OAuth。
- `LAST30DAYS_SCRIPT` / `LAST30DAYS_PYTHON`：可选本机 last30days 适配器。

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

离线验证流程：

```bash
python sentiment_monitor/scripts/run_pipeline.py weekly --days 7 --web-source none
python scripts/self_check.py
```

更详细的参数和数据契约见 [RUNBOOK](influencer_marketing_system/RUNBOOK.md)。

## 数据边界

- 免费公开搜索适合发现线索，不是 Instagram/TikTok 官方数据库。
- 缺失发布时间、观看、点赞或粉丝量时，系统会降低置信度并提示补充，不会把缺失值伪装成真实低表现。
- 预算为保守估算，正式报价、受众真实性、品牌安全和授权范围必须人工确认。
- 新候选应先进入 discovery pool，证据复核后再进入实际合作决策。
- 公开仓库的 `KOL_PR/` 故意保持空白；真实业务数据只应保存在团队批准的私有位置。

## 发布前自检

```bash
python scripts/self_check.py
```

自检包括编译、数据健康、单元与集成测试、个人路径/常见密钥特征扫描。CI 会在每次 push 和 pull request 时重复执行。
