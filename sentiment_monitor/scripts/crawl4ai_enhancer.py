#!/usr/bin/env python3
"""
Crawl4AI 深度内容增强模块 (Phase 4)
用于对已发现的 URL 进行深度爬取和结构化提取
- 使用 Crawl4AI 提取完整文章内容
- 支持 Markdown 格式输出
- 与 LLM 友好的内容提取

Author: Lumos Sentiment Monitor
Phase: 4 (Deep Content Enhancement)
"""

import os
import sys
import json
import hashlib
from datetime import datetime
from typing import List, Dict, Optional
from dataclasses import dataclass, asdict

# Crawl4AI imports
try:
    from crawl4ai import AsyncWebCrawler, CrawlerRunConfig, BrowserConfig
    from crawl4ai.markdown_generation_strategy import DefaultMarkdownGenerator
    CRAWL4AI_AVAILABLE = True
except ImportError:
    CRAWL4AI_AVAILABLE = False
    print("Warning: crawl4ai not installed. Run: pip install crawl4ai")


@dataclass
class EnhancedContent:
    """增强后的内容数据结构"""
    url: str
    title: str
    markdown_content: str
    plain_text: str
    links: List[str]
    images: List[str]
    crawl_timestamp: str
    success: bool
    error_message: Optional[str] = None
    content_hash: Optional[str] = None
    word_count: int = 0


def compute_content_hash(content: str) -> str:
    """计算内容哈希用于去重"""
    return hashlib.sha256(content.encode('utf-8')).hexdigest()[:16]


class Crawl4AIEnhancer:
    """
    Crawl4AI 内容增强器

    功能：
    1. 对 WebSearch 发现的 URL 进行深度爬取
    2. 提取完整文章内容（Markdown 格式）
    3. 生成结构化数据供 LLM 分析
    4. 支持批量处理和去重
    """

    def __init__(self, output_dir: str = "./data/enhanced"):
        self.output_dir = output_dir
        os.makedirs(output_dir, exist_ok=True)
        self.crawler = None
        self.browser_config = None
        self.crawl_config = None

    async def initialize(self):
        """初始化 Crawl4AI 爬虫"""
        if not CRAWL4AI_AVAILABLE:
            raise ImportError("crawl4ai not installed. Run: pip install crawl4ai")

        # 浏览器配置 - 使用无头模式
        self.browser_config = BrowserConfig(
            headless=True,
            verbose=False,
            extra_args=["--disable-gpu", "--disable-dev-shm-usage", "--no-sandbox"]
        )

        # 爬取配置
        self.crawl_config = CrawlerRunConfig(
            markdown_generator=DefaultMarkdownGenerator(),
            exclude_external_links=True,
            remove_overlay_elements=True,
            process_iframes=False,
        )

        # 初始化爬虫
        self.crawler = AsyncWebCrawler(config=self.browser_config)
        await self.crawler.start()

    async def close(self):
        """关闭爬虫"""
        if self.crawler:
            await self.crawler.close()

    async def enhance_url(self, url: str, source_mention: Dict = None) -> EnhancedContent:
        """
        对单个 URL 进行深度增强

        Args:
            url: 要爬取的 URL
            source_mention: 原始 mention 数据（用于关联）

        Returns:
            EnhancedContent: 增强后的内容
        """
        if not self.crawler:
            await self.initialize()

        try:
            result = await self.crawler.arun(
                url=url,
                config=self.crawl_config
            )

            if result.success:
                content = EnhancedContent(
                    url=url,
                    title=result.metadata.get("title", "") if result.metadata else "",
                    markdown_content=result.markdown or "",
                    plain_text=self._extract_plain_text(result.markdown or ""),
                    links=result.links.get("internal", []) if result.links else [],
                    images=result.media.get("images", []) if result.media else [],
                    crawl_timestamp=datetime.utcnow().isoformat(),
                    success=True,
                    content_hash=compute_content_hash(result.markdown or ""),
                    word_count=len((result.markdown or "").split())
                )
            else:
                content = EnhancedContent(
                    url=url,
                    title="",
                    markdown_content="",
                    plain_text="",
                    links=[],
                    images=[],
                    crawl_timestamp=datetime.utcnow().isoformat(),
                    success=False,
                    error_message=result.error_message if hasattr(result, 'error_message') else "Unknown error"
                )

            return content

        except Exception as e:
            return EnhancedContent(
                url=url,
                title="",
                markdown_content="",
                plain_text="",
                links=[],
                images=[],
                crawl_timestamp=datetime.utcnow().isoformat(),
                success=False,
                error_message=str(e)
            )

    def _extract_plain_text(self, markdown: str) -> str:
        """从 Markdown 提取纯文本"""
        import re
        # 移除 Markdown 标记
        text = re.sub(r'[#*_`\[\]()]', '', markdown)
        # 移除链接
        text = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', text)
        # 移除图片
        text = re.sub(r'!\[([^\]]*)\]\([^)]+\)', '', text)
        # 清理空白
        text = re.sub(r'\n+', '\n', text).strip()
        return text

    async def enhance_batch(self, urls: List[str], source_mentions: List[Dict] = None) -> List[EnhancedContent]:
        """
        批量增强多个 URL

        Args:
            urls: URL 列表
            source_mentions: 对应的原始 mention 列表

        Returns:
            List[EnhancedContent]: 增强后的内容列表
        """
        results = []
        source_map = {m.get("source_url", m.get("url")): m for m in (source_mentions or [])}

        for url in urls:
            source = source_map.get(url)
            result = await self.enhance_url(url, source)
            results.append(result)

        return results

    def save_enhanced(self, content: EnhancedContent, run_id: str):
        """保存增强后的内容到文件"""
        filename = f"{run_id}_enhanced_{compute_content_hash(content.url)}.json"
        filepath = os.path.join(self.output_dir, filename)

        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(asdict(content), f, ensure_ascii=False, indent=2)

        return filepath

    def load_enhanced(self, filepath: str) -> EnhancedContent:
        """从文件加载增强内容"""
        with open(filepath, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return EnhancedContent(**data)


class ContentAnalyzer:
    """
    基于 Crawl4AI 提取内容的分析器
    用于生成 LLM-ready 的分析输入
    """

    def __init__(self):
        self.keywords = {
            "lumos": ["lumos", "lumos ultra", "lumos nyxel", "lumos kickstart", "lumos firefly"],
            "competitors": {
                "sena": ["sena", "sena helmet", "sena r1", "sena m1"],
                "thousand": ["thousand", "thousand helmet", "thousand chapter"],
                "abus": ["abus", "abus helmet", "abus cycling"],
                "woom": ["woom", "woom ready", "woom helmet"],
            },
            "topics": {
                "safety": ["safety", "accident", "crash", "injury", "protection", "impact"],
                "quality": ["quality", "durability", "build", "material", "defect"],
                "feature": ["light", "signal", "turn", "brake", "visibility", "led"],
                "battery": ["battery", "charge", "power", "runtime", "drain"],
                "comfort": ["comfort", "fit", "weight", "ventilation", "sweat"]
            }
        }

    def analyze_content(self, content: EnhancedContent) -> Dict:
        """
        分析增强后的内容，提取关键信息

        Returns:
            Dict: 包含分析结果的字典
        """
        if not content.success:
            return {"error": content.error_message}

        text_lower = content.plain_text.lower()

        # 品牌提及检测
        brand_mentions = {}
        for brand, keywords in self.keywords.items():
            if brand == "topics":
                continue
            if isinstance(keywords, dict):
                # Competitor sub-brands
                for sub_brand, sub_kws in keywords.items():
                    count = sum(1 for kw in sub_kws if kw in text_lower)
                    if count > 0:
                        brand_mentions[sub_brand] = count
            else:
                count = sum(1 for kw in keywords if kw in text_lower)
                if count > 0:
                    brand_mentions[brand] = count

        # 主题分类
        topic_scores = {}
        for topic, keywords in self.keywords["topics"].items():
            score = sum(1 for kw in keywords if kw in text_lower)
            if score > 0:
                topic_scores[topic] = score

        # 情感简单判断（基于关键词）
        positive_words = ["good", "great", "excellent", "love", "recommend", "best"]
        negative_words = ["bad", "terrible", "worst", "hate", "disappoint", "problem", "issue", "defect"]

        pos_count = sum(1 for w in positive_words if w in text_lower)
        neg_count = sum(1 for w in negative_words if w in text_lower)

        if neg_count > pos_count:
            sentiment = "negative"
        elif pos_count > neg_count:
            sentiment = "positive"
        else:
            sentiment = "neutral"

        return {
            "url": content.url,
            "title": content.title,
            "word_count": content.word_count,
            "brand_mentions": brand_mentions,
            "topic_scores": topic_scores,
            "sentiment_hint": sentiment,
            "content_hash": content.content_hash,
            "crawl_timestamp": content.crawl_timestamp
        }

    def generate_llm_prompt(self, contents: List[EnhancedContent], analysis_type: str = "weekly") -> str:
        """
        生成 LLM 分析提示词

        Args:
            contents: 增强后的内容列表
            analysis_type: 分析类型 (daily/weekly/monthly)

        Returns:
            str: LLM 提示词
        """
        analyses = [self.analyze_content(c) for c in contents if c.success]

        prompt = f"""# Lumos 舆情监控深度分析报告

## 分析周期: {analysis_type}
## 数据来源: Crawl4AI 深度爬取
## 内容数量: {len(analyses)} 篇文章

---

## 内容摘要

"""
        for i, (content, analysis) in enumerate(zip(contents, analyses), 1):
            if not content.success:
                continue
            prompt += f"""
### 文章 {i}: {content.title or '无标题'}
- URL: {content.url}
- 字数: {content.word_count}
- 品牌提及: {analysis.get('brand_mentions', {})}
- 主题分布: {analysis.get('topic_scores', {})}
- 情感倾向: {analysis.get('sentiment_hint', 'neutral')}

**内容节选 (前500字符):**
{content.plain_text[:500]}...

---
"""

        prompt += """
## 分析任务

请基于以上内容，提供以下分析：

1. **总体舆情趋势**: 本周/本月整体舆论走向
2. **品牌对比**: Lumos 与竞品的提及情况对比
3. **关键话题**: 最受关注的产品特性或问题
4. **风险提示**: 需要特别关注的负面内容
5. **行动建议**: 针对发现的问题提出建议

请用中文输出分析报告。
"""

        return prompt


# 同步包装函数（方便非异步代码调用）
def enhance_urls_sync(urls: List[str], output_dir: str = "./data/enhanced") -> List[Dict]:
    """
    同步方式批量增强 URL（自动处理事件循环）

    Args:
        urls: URL 列表
        output_dir: 输出目录

    Returns:
        List[Dict]: 增强结果列表
    """
    import asyncio

    async def _run():
        enhancer = Crawl4AIEnhancer(output_dir=output_dir)
        try:
            await enhancer.initialize()
            results = await enhancer.enhance_batch(urls)
            return [asdict(r) for r in results]
        finally:
            await enhancer.close()

    return asyncio.run(_run())


if __name__ == "__main__":
    # 测试代码
    if not CRAWL4AI_AVAILABLE:
        print("请先安装 crawl4ai: pip install crawl4ai")
        sys.exit(1)

    # 测试 URL
    test_urls = [
        "https://www.reddit.com/r/cycling/comments/example1",
        "https://www.bikeradar.com/reviews/lumos-ultra-helmet-review/"
    ]

    print("Testing Crawl4AI Enhancer...")
    results = enhance_urls_sync(test_urls)

    for result in results:
        print(f"\nURL: {result['url']}")
        print(f"Success: {result['success']}")
        if result['success']:
            print(f"Title: {result['title']}")
            print(f"Word Count: {result['word_count']}")
        else:
            print(f"Error: {result.get('error_message', 'Unknown')}")
