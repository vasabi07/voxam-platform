"""
CLAT GK/Current Affairs Daily Scraper Agent.

Simple architecture:
  1. Fetch RSS feeds, sample them across feeds for the curator
  2. Worker LLM picks stories (the best 10 plus backups)
  3. Crawl4AI reads each story's article; a story whose article cannot be read is replaced by the
     next backup (never written from other text)
  4. Tavily searches for 1 static GK subtopic (2 calls)
  5. Worker LLM writes nuggets + MCQs; questions are repaired and shuffled in code
  6. Judge LLM fact-checks every nugget against the source text it was written from
  7. Quality gate (rules), match stories, persist to Neo4j

LLMs:
  - Worker (pick stories, write nuggets, Instagram caption): gpt-oss-120b on Cerebras
  - Judge (fact-check, step 6): Qwen3.5-397B-A17B on DeepInfra (GK_JUDGE_MODEL to change).
    If the judge is unreachable the nuggets are dropped, unless GK_JUDGE_FAIL_OPEN=1.

Usage:
    uv run python agents/gk_scraper_agent.py                    # Run for today
    uv run python agents/gk_scraper_agent.py --date 2026-04-09  # Run for specific date
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from pathlib import Path
from typing import Annotated

from dotenv import load_dotenv
from langchain_core.messages import SystemMessage
from langchain_openai import ChatOpenAI
from langgraph.graph import END, StateGraph
from neo4j import GraphDatabase
from openai import OpenAI
from pydantic import BaseModel, Field

from lib.gk_guards import (
    build_judge_prompt,
    is_content_safe,
    judge_decision,
    normalize_question,
    parse_judge_result,
    question_problem,
    select_for_curation,
)

load_dotenv()

# ---- Config ----------------------------------------------------------------

NEO4J_URI = os.getenv("NEO4J_URI")
NEO4J_USER = os.getenv("NEO4J_USER")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD")
TAVILY_API_KEY = os.getenv("TAVILY_API_KEY")
DEEPINFRA_API_KEY = os.getenv("DEEPINFRA_API_KEY")
REDIS_URI = os.getenv("REDIS_URI", "redis://localhost:6379/0")

EMBED_MODEL = "text-embedding-3-small"
CURRICULUM_ID = "clat-gk-2027"
GK_DOC_PREFIX = "clat-gk-daily"
GK_COLLECTION_DOC_ID = "clat-gk-collection"
DEDUP_COSINE_THRESHOLD = 0.92
STORY_CONTINUATION_THRESHOLD = 0.85
STORY_RELATED_THRESHOLD = 0.60

openai_client = OpenAI()

# Audit trail
AUDIT_DIR = Path(__file__).parent.parent / "tests" / "gk_audit"
_audit_data: dict = {}

DEEPINFRA_BASE_URL = "https://api.deepinfra.com/v1/openai"

# Judge: fact-checks every nugget against its source text (node judge_nuggets)
JUDGE_MODEL = os.getenv("GK_JUDGE_MODEL", "Qwen/Qwen3.5-397B-A17B")
llm_judge = ChatOpenAI(
    model=JUDGE_MODEL,
    base_url=DEEPINFRA_BASE_URL,
    api_key=DEEPINFRA_API_KEY,
    temperature=0,
    max_tokens=4096,
    model_kwargs={"response_format": {"type": "json_object"}},
)

# Worker: generate nuggets + MCQs (grounded in provided content)
# Cerebras: same gpt-oss-120b, fastest inference (1733 tok/s)
llm_worker = ChatOpenAI(
    model="gpt-oss-120b",
    base_url="https://api.cerebras.ai/v1",
    api_key=os.getenv("CEREBRAS_API_KEY"),
    temperature=0,
    max_tokens=4096,
    model_kwargs={"response_format": {"type": "json_object"}},
)

# Curation window and extraction targets
CURATION_WINDOW = 80      # articles shown to the curator, taken in turns across feeds
TARGET_STORIES = 10       # stories that become cards (Instagram carousels hold 10)
CANDIDATE_BACKUPS = 5     # extra picks kept in case an article cannot be read
MAX_CRAWL_URLS = 25
IST = ZoneInfo("Asia/Kolkata")  # the digest is dated by the Indian calendar day

# ---- RSS Feed Configuration ------------------------------------------------

RSS_FEEDS = [
    # Legal (2 feeds — editorial court reporting only, NO raw case databases)
    {"url": "https://www.livelaw.in/feed", "category": "Legal Affairs", "priority": 1},
    {"url": "https://www.barandbench.com/feed", "category": "Legal Affairs", "priority": 1},
    # National (4 feeds)
    {"url": "https://www.thehindu.com/news/national/feeder/default.rss", "category": "National Affairs", "priority": 2},
    {"url": "https://indianexpress.com/section/india/feed/", "category": "National Affairs", "priority": 2},
    {"url": "https://www.ndtv.com/rss/india", "category": "National Affairs", "priority": 2},
    {"url": "https://www.hindustantimes.com/feeds/rss/india-news/rssfeed.xml", "category": "National Affairs", "priority": 2},
    # Government
    {"url": "https://pib.gov.in/RssMain.aspx?ModId=6&Lang=1&Regid=3", "category": "Government Schemes", "priority": 2},
    # Economy (2 feeds)
    {"url": "https://www.livemint.com/rss/economy", "category": "Economy & Finance", "priority": 3},
    {"url": "https://economictimes.indiatimes.com/rssfeedstopstories.cms", "category": "Economy & Finance", "priority": 3},
    # International
    {"url": "https://www.thehindu.com/news/international/feeder/default.rss", "category": "International Affairs", "priority": 3},
    # Science & Environment
    {"url": "https://www.thehindu.com/sci-tech/science/feeder/default.rss", "category": "Science & Technology", "priority": 3},
    {"url": "https://www.downtoearth.org.in/rss", "category": "Environment", "priority": 3},
    # Opinion/Analysis
    {"url": "https://www.thehindu.com/opinion/feeder/default.rss", "category": "National Affairs", "priority": 2},
]

# Target distribution for daily digest
TARGET_DISTRIBUTION = {
    "Legal Affairs": (0, 1),        # Only landmark SC/HC judgments, not routine court reporting
    "National Affairs": (3, 5),     # Elections, governance, policy - CLAT bread and butter
    "Economy & Finance": (1, 2),
    "International Affairs": (1, 2),
    "Government Schemes": (1, 2),
    "Science & Technology": (0, 1),
    "Environment": (0, 1),
    "Sports": (0, 1),
    "Awards & Appointments": (0, 1),
}

# Categories that RSS rarely covers well - Tavily fills these gaps
TAVILY_GAP_CATEGORIES = ["Sports", "Awards & Appointments", "Environment", "Government Schemes"]

# Content safety filter - CLAT aspirants are minors (16-17 years old)
# Stories matching these patterns are excluded before curation
PAYWALL_MARKERS = [
    "you are logged in", "subscribe now", "active subscription",
    "paywall", "premium article", "sign in to read", "subscribers only",
    "continue reading", "already a subscriber", "unlock this article",
    "membership required", "create an account to read",
]

# Content safety (word-boundary matching, for 16-17 year olds) lives in lib/gk_guards.py: is_content_safe.

# ---- Pydantic Models --------------------------------------------------------


class CuratedStory(BaseModel):
    """A story selected by the judge as CLAT-relevant."""
    title: str
    category: str
    why_clat_relevant: str
    article_indices: list[int] = Field(description="Indices of relevant articles from the RSS list")


class CurationResult(BaseModel):
    """Top stories curated by the judge."""
    stories: list[CuratedStory]


class GKScraperState(BaseModel):
    """Pipeline state."""
    scrape_date: str = ""

    # Curriculum
    curriculum_progress: dict = Field(default_factory=dict)
    selected_subtopic: dict = Field(default_factory=dict)

    # Story graph
    active_stories: list[dict] = Field(default_factory=list)

    # RSS
    rss_articles: list[dict] = Field(default_factory=list)
    curated_stories: list[dict] = Field(default_factory=list)

    # Content
    enriched_stories: list[dict] = Field(default_factory=list)
    static_gk_research: dict = Field(default_factory=dict)

    # Output
    nuggets: list[dict] = Field(default_factory=list)
    persisted_count: int = 0
    doc_id: str = ""
    errors: list[str] = Field(default_factory=list)


# ---- Utilities --------------------------------------------------------------


def get_neo4j_driver():
    driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))
    return driver


def embed_text(text: str) -> list[float]:
    resp = openai_client.embeddings.create(model=EMBED_MODEL, input=text[:8000])
    return resp.data[0].embedding


def embed_texts(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    resp = openai_client.embeddings.create(model=EMBED_MODEL, input=[t[:8000] for t in texts])
    return [d.embedding for d in resp.data]


def make_block_id(doc_id: str, nugget_title: str) -> str:
    slug = hashlib.md5(nugget_title.encode()).hexdigest()[:12]
    return f"{doc_id}::block::{slug}"


def extract_json(text: str) -> dict | None:
    """Extract JSON from LLM response, stripping think tags and markdown fences."""
    import re
    # Strip <think>...</think> tags (Qwen3.5 thinking mode leaks)
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()
    # Strip markdown code fences
    text = re.sub(r"^```json\s*", "", text, flags=re.MULTILINE)
    text = re.sub(r"^```\s*$", "", text, flags=re.MULTILINE)
    text = text.strip()
    # Find JSON object
    start = text.find("{")
    end = text.rfind("}") + 1
    if start >= 0 and end > start:
        try:
            return json.loads(text[start:end])
        except json.JSONDecodeError:
            pass
    return None


def save_audit(scrape_date: str, data: dict):
    AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    path = AUDIT_DIR / f"audit_{scrape_date}.json"
    with open(path, "w") as f:
        json.dump(data, f, indent=2, default=str)
    print(f"  Audit saved: {path}")


# ---- Node 1: Load History ---------------------------------------------------


def load_history(state: GKScraperState) -> dict:
    """Read curriculum progress and active stories from Neo4j."""
    driver = get_neo4j_driver()
    curriculum_progress = {}
    active_stories = []

    with driver.session() as session:
        result = session.run(
            """
            MATCH (d:GKDomain {curriculum_id: $cid})-[:HAS_SUBTOPIC]->(st:GKSubtopic)
            RETURN d.name AS domain, st.name AS subtopic, st.covered AS covered,
                   st.priority AS priority, st.difficulty AS difficulty
            ORDER BY d.name, st.priority
            """,
            cid=CURRICULUM_ID,
        )
        for record in result:
            domain = record["domain"]
            if domain not in curriculum_progress:
                curriculum_progress[domain] = {"covered": 0, "total": 0, "subtopics": []}
            curriculum_progress[domain]["total"] += 1
            if record["covered"]:
                curriculum_progress[domain]["covered"] += 1
            curriculum_progress[domain]["subtopics"].append({
                "name": record["subtopic"],
                "covered": record["covered"],
                "priority": record["priority"],
                "difficulty": record["difficulty"],
            })

        result = session.run(
            """
            MATCH (s:GKStory {status: 'active'})
            RETURN s.story_id AS story_id, s.title AS title, s.summary AS summary,
                   s.category AS category, s.embedding AS embedding
            """,
        )
        for record in result:
            active_stories.append(dict(record))

    driver.close()
    total_c = sum(d["covered"] for d in curriculum_progress.values())
    total_a = sum(d["total"] for d in curriculum_progress.values())
    print(f"  History: {total_c}/{total_a} subtopics covered, {len(active_stories)} active stories")
    return {"curriculum_progress": curriculum_progress, "active_stories": active_stories}


# ---- Node 2: Fetch RSS + Fill Gaps + Two-Pass Curation -----------------------


def fetch_and_curate(state: GKScraperState) -> dict:
    """
    Step 1: Fetch RSS feeds
    Step 2: Analyze gaps - which categories are underrepresented?
    Step 3: Tavily fills gaps for missing categories
    Step 4: Worker LLM picks top 12-15 stories
    Step 5: Judge LLM reviews and enforces balanced distribution
    """
    import fastfeedparser

    month_year = datetime.strptime(state.scrape_date, "%Y-%m-%d").strftime("%B %Y")
    cutoff = datetime.now(timezone.utc) - timedelta(hours=48)
    articles = []
    seen_urls = set()
    feed_status: dict[str, dict] = {}

    # --- Step 1: Fetch all RSS feeds ---
    for feed_cfg in RSS_FEEDS:
        before = len(articles)
        try:
            data = fastfeedparser.parse(feed_cfg["url"])
            for entry in data.get("entries", []):
                url = entry.get("link", "")
                if not url or url in seen_urls:
                    continue
                seen_urls.add(url)

                published = entry.get("published_parsed") or entry.get("updated_parsed")
                if published:
                    try:
                        pub_dt = datetime(*published[:6], tzinfo=timezone.utc)
                        if pub_dt < cutoff:
                            continue
                    except Exception:
                        pass

                title = entry.get("title", "").strip()
                snippet = (entry.get("summary", "") or entry.get("description", ""))[:300]

                # Content safety filter for minors
                if not is_content_safe(title, snippet):
                    continue

                articles.append({
                    "title": title,
                    "url": url,
                    "snippet": snippet,
                    "source": feed_cfg["url"].split("/")[2],
                    "category": feed_cfg["category"],
                })
            feed_status[feed_cfg["url"]] = {"entries": len(data.get("entries", [])), "kept": len(articles) - before}
        except Exception as e:
            print(f"  RSS error ({feed_cfg['url'].split('/')[2]}): {e}")
            feed_status[feed_cfg["url"]] = {"error": str(e)[:120]}
            continue

    print(f"  RSS: {len(articles)} articles fetched")

    # --- Step 2: Analyze category gaps ---
    rss_categories = {}
    for a in articles:
        rss_categories[a["category"]] = rss_categories.get(a["category"], 0) + 1

    print(f"  RSS coverage: {dict(rss_categories)}")

    # --- Step 3: Tavily fills gaps ---
    tavily_articles = []
    if TAVILY_API_KEY:
        try:
            from tavily import TavilyClient
            client = TavilyClient(api_key=TAVILY_API_KEY)

            gap_searches = {
                "Sports": f"India sports news {month_year} cricket Olympics",
                "Awards & Appointments": f"India awards appointments {month_year} Padma Nobel",
            }

            # Also search for any target category with low RSS coverage
            if rss_categories.get("Environment", 0) < 2:
                gap_searches["Environment"] = f"India environment climate policy {month_year}"
            if rss_categories.get("Economy & Finance", 0) < 3:
                gap_searches["Economy & Finance"] = f"India economy RBI GDP {month_year}"
            if rss_categories.get("International Affairs", 0) < 2:
                gap_searches["International Affairs"] = f"India foreign affairs diplomacy {month_year}"
            if rss_categories.get("Government Schemes", 0) < 2:
                gap_searches["Government Schemes"] = f"India government scheme policy launch {month_year}"

            for cat, query in gap_searches.items():
                resp = client.search(query=query, search_depth="basic", max_results=3)
                for r in resp.get("results", []):
                    url = r.get("url", "")
                    t_title = r.get("title", "")
                    t_snippet = r.get("content", "")[:300]
                    if url and url not in seen_urls and is_content_safe(t_title, t_snippet):
                        seen_urls.add(url)
                        tavily_articles.append({
                            "title": t_title,
                            "url": url,
                            "snippet": r.get("content", "")[:300],
                            "source": url.split("/")[2] if url else "tavily",
                            "category": cat,
                        })
                time.sleep(0.3)

            if tavily_articles:
                articles.extend(tavily_articles)
                print(f"  Tavily: {len(tavily_articles)} articles for gaps ({len(gap_searches)} searches)")
        except Exception as e:
            print(f"  Tavily gap-fill error: {e}")

    # Audit
    _audit_data["feed_status"] = feed_status
    _audit_data["rss_articles"] = [
        {"title": a["title"], "url": a["url"], "source": a["source"], "category": a["category"]}
        for a in articles[:50]
    ]
    _audit_data["tavily_gap_fill"] = [
        {"title": a["title"], "category": a["category"], "source": a["source"]}
        for a in tavily_articles
    ]

    if not articles:
        return {"rss_articles": [], "curated_stories": []}

    # --- Step 4: Worker LLM picks top 12-15 stories ---
    # Show articles from every feed, taking turns (the first 40 in feed order were only 1-2 publishers).
    shown = select_for_curation(articles, limit=CURATION_WINDOW)
    article_list = [f"[{i}] [{a['category']}] {a['title']}" for i, a in enumerate(shown)]

    articles_text = "\n".join(article_list)

    worker_prompt = f"""/no_think
Pick the TOP 12-15 most important stories from these articles for CLAT GK/Current Affairs prep. Tag each with a category.

PRIORITY: Pick the BIGGEST news stories of the day that a well-informed citizen should know. State elections (polling day, results, turnout), Union Budget, PM addresses, major policy announcements, international summits, economic data releases - these MUST be included if present.

SKIP: celebrity news, local crime, weather, entertainment, opinion without substance.
SKIP LEGAL JUNK: Raw case database listings (e.g. "X vs Y on [date]" from Indian Kanoon or similar databases) are NOT news. Only include SC/HC judgments if they are LANDMARK rulings that change law or affect fundamental rights. Skip routine court proceedings, bail hearings, adjournments, live-update summaries.
SKIP HYPERLOCAL: City-level traffic rules, local utility tariff revisions, municipal ward issues, district-level administrative orders. If the story only matters to residents of one city/district - REJECT it.
CONTENT SAFETY: The audience is 16-17 year old students. NEVER select stories about sexual assault details, voyeurism, graphic violence, obscenity, or any content inappropriate for minors.
INCLUDE: Elections, governance, legislation, economic policy, international relations, government schemes, sports achievements, notable appointments, landmark judgments.

Articles:
{articles_text}

Respond ONLY with JSON: {{"stories": [{{
  "title": "descriptive title",
  "category": "Legal Affairs|National Affairs|International Affairs|Economy & Finance|Government Schemes|Science & Technology|Environment|Sports|Awards & Appointments",
  "why_clat_relevant": "one sentence",
  "article_indices": [indices]
}}]}}"""

    try:
        resp = llm_worker.invoke([{"role": "user", "content": worker_prompt}])
        worker_curation = extract_json(resp.content)
        worker_stories = worker_curation.get("stories", []) if worker_curation else []
    except Exception as e:
        print(f"  Worker curation error: {e}")
        worker_stories = []

    print(f"  Worker picked: {len(worker_stories)} stories")

    # --- Step 5: Enforce balanced distribution (code, no LLM needed) ---
    final_stories = []
    if worker_stories:
        # Group worker picks by category
        by_category: dict[str, list[dict]] = {}
        for s in worker_stories:
            cat = s.get("category", "Other")
            by_category.setdefault(cat, []).append(s)

        # Pick according to target distribution
        for cat, (min_count, max_count) in TARGET_DISTRIBUTION.items():
            available = by_category.get(cat, [])
            take = min(max_count, len(available))
            final_stories.extend(available[:take])

        # If under 8 stories, fill from remaining (but respect category caps)
        used_titles = {s.get("title") for s in final_stories}
        cat_counts = {}
        for s in final_stories:
            cat_counts[s.get("category", "")] = cat_counts.get(s.get("category", ""), 0) + 1

        if len(final_stories) < 8:
            for s in worker_stories:
                if len(final_stories) >= 10:
                    break
                cat = s.get("category", "Other")
                max_for_cat = TARGET_DISTRIBUTION.get(cat, (0, 2))[1]
                if s.get("title") not in used_titles and cat_counts.get(cat, 0) < max_for_cat:
                    final_stories.append(s)
                    used_titles.add(s.get("title"))
                    cat_counts[cat] = cat_counts.get(cat, 0) + 1

        # Cap at TARGET_STORIES, then keep the rest of the picks as backups: a story whose article
        # cannot be read is replaced by the next one instead of being written from other text.
        final_stories = final_stories[:TARGET_STORIES]
        chosen_titles = {s.get("title") for s in final_stories}
        backups = [s for s in worker_stories if s.get("title") not in chosen_titles][:CANDIDATE_BACKUPS]
        final_stories = final_stories + backups

        print(f"  Balanced: {len(final_stories) - len(backups)} stories + {len(backups)} backups from {len(worker_stories)} picks")

    # Build curated stories with their articles
    curated = []
    for story in final_stories:
        story_articles = []
        for idx in story.get("article_indices", []):
            if isinstance(idx, int) and 0 <= idx < len(shown):
                story_articles.append(shown[idx])
        if story_articles:
            curated.append({
                "title": story.get("title", ""),
                "category": story.get("category", ""),
                "why_clat_relevant": story.get("why_clat_relevant", ""),
                "articles": story_articles,
            })

    # Audit
    _audit_data["curation"] = {
        "total_articles": len(articles),
        "rss_count": len(articles) - len(tavily_articles),
        "tavily_count": len(tavily_articles),
        "shown_to_curator": len(shown),
        "shown_by_source": dict(Counter(a.get("source", "") for a in shown).most_common(20)),
        "worker_picked": len(worker_stories),
        "candidates_for_extraction": len(curated),
        "curated_stories": [
            {"title": s["title"], "category": s["category"], "why": s["why_clat_relevant"]}
            for s in curated
        ],
    }

    # Print final distribution
    dist = {}
    for s in curated:
        dist[s["category"]] = dist.get(s["category"], 0) + 1
    print(f"  Final distribution: {dict(dist)}")

    return {"rss_articles": articles, "curated_stories": curated}


# ---- Node 3: Extract Full Text -----------------------------------------------


def extract_content(state: GKScraperState) -> dict:
    """Read each candidate story's article and keep the first TARGET_STORIES that have real text.

    The article body is cut out of the page HTML (lib/article_text.py) and the paywall check runs
    on that body. Before, the check ran on the first 1,000 characters of the page, where The Hindu's
    account dialog ("You are logged in ... Subscribe now") made every Hindu article look paywalled,
    and the story was then written from a Tavily search on its title, sometimes about another story.
    Now a story whose article cannot be read is skipped and the next backup is tried.
    """
    import asyncio

    from lib.article_text import extract_article_text, looks_paywalled

    async def _crawl_stories(stories):
        from crawl4ai import AsyncWebCrawler, BrowserConfig, CrawlerRunConfig

        kept, per_story, attempted = [], [], 0
        async with AsyncWebCrawler(config=BrowserConfig(headless=True, verbose=False)) as crawler:
            for story in stories:
                if len(kept) >= TARGET_STORIES or attempted >= MAX_CRAWL_URLS:
                    break
                good, audit_articles = [], []
                for article in story.get("articles", []):
                    url = article.get("url")
                    if not url or attempted >= MAX_CRAWL_URLS:
                        continue
                    attempted += 1
                    status, body = "crawl_failed", ""
                    try:
                        result = await crawler.arun(url=url, config=CrawlerRunConfig(cache_mode="bypass"))
                        if result.success:
                            body = extract_article_text(result.html)
                            status = "paywalled_or_thin" if looks_paywalled(body) else "ok"
                    except Exception as e:
                        print(f"    Crawl error ({url[:50]}): {e}")
                    audit_articles.append({
                        "url": url, "source": article.get("source", ""), "status": status,
                        "has_full_text": status == "ok", "text_length": len(body), "text_preview": body[:300],
                    })
                    if status == "ok":
                        good.append({**article, "full_text": body})
                per_story.append({"title": story.get("title", ""), "kept": bool(good), "articles": audit_articles})
                if good:
                    kept.append({**story, "articles": good})
        return kept, per_story, attempted

    if not state.curated_stories:
        return {"enriched_stories": []}

    print(f"  Reading articles for up to {TARGET_STORIES} of {len(state.curated_stories)} candidate stories...")
    try:
        enriched, per_story, attempted = asyncio.run(_crawl_stories(state.curated_stories))
    except Exception as e:
        print(f"  Crawl4AI error: {e}")
        enriched, per_story, attempted = [], [], 0

    skipped = [s for s in per_story if not s["kept"]]
    for s in skipped:
        print(f"  Skipped (no readable article): {s['title'][:60]}")
    print(f"  Kept {len(enriched)} stories with full text ({attempted} pages read, {len(skipped)} skipped)")

    _audit_data["extraction"] = {
        "urls_attempted": attempted,
        "urls_extracted": sum(1 for s in per_story for a in s["articles"] if a["status"] == "ok"),
        "stories_kept": len(enriched),
        "stories_skipped": len(skipped),
        "per_story": per_story,
    }
    return {"enriched_stories": enriched}


# ---- Node 4: Research Static GK Subtopic -------------------------------------


def research_static_gk(state: GKScraperState) -> dict:
    """Pick next uncovered subtopic, search with Tavily (2-3 calls max)."""
    selected = {}

    if state.curriculum_progress:
        # Sort domains by coverage % (lowest first)
        domains_sorted = sorted(
            state.curriculum_progress.items(),
            key=lambda x: x[1]["covered"] / max(x[1]["total"], 1),
        )
        for domain_name, domain_data in domains_sorted:
            for st in domain_data["subtopics"]:
                if not st["covered"]:
                    selected = {"name": st["name"], "domain": domain_name, "difficulty": st["difficulty"]}
                    break
            if selected:
                break

    if not selected:
        print("  Static GK: all subtopics covered!")
        return {"selected_subtopic": {}, "static_gk_research": {}}

    print(f"  Static GK: researching '{selected['name']}'")

    # Tavily search: 2 queries max (basic depth = 1 credit each)
    search_results = []
    if TAVILY_API_KEY:
        try:
            from tavily import TavilyClient
            client = TavilyClient(api_key=TAVILY_API_KEY)

            queries = [
                f"{selected['name']} India key facts for competitive exam",
                f"{selected['name']} UPSC CLAT important points",
            ]
            for q in queries:
                resp = client.search(query=q, search_depth="basic", max_results=3, include_answer=True)
                for r in resp.get("results", []):
                    search_results.append({
                        "title": r.get("title", ""),
                        "url": r.get("url", ""),
                        "content": r.get("content", "")[:500],
                        "source": r.get("url", "").split("/")[2] if r.get("url") else "",
                    })
                if resp.get("answer"):
                    search_results.append({
                        "title": f"Tavily summary: {selected['name']}",
                        "url": "",
                        "content": resp["answer"][:1000],
                        "source": "tavily-answer",
                    })
                time.sleep(0.3)
            print(f"  Static GK: {len(search_results)} search results (2 Tavily credits)")
        except Exception as e:
            print(f"  Tavily error: {e}")

    research = {
        "subtopic": selected,
        "search_results": search_results,
    }

    # Audit
    _audit_data["static_gk"] = {
        "subtopic": selected,
        "tavily_calls": 2,
        "results_count": len(search_results),
        "results": [{"title": r["title"], "source": r["source"], "content_preview": r["content"][:200]} for r in search_results],
    }

    return {"selected_subtopic": selected, "static_gk_research": research}


# ---- Node 5: Generate Nuggets ------------------------------------------------


def _clean_questions(nugget: dict) -> None:
    """Plain options, answer = option text, shuffled options. Unrepairable questions are dropped
    (the quality gate then drops a card left without a question)."""
    cleaned = []
    for q in nugget.get("questions") or []:
        fixed = normalize_question(q, seed=nugget.get("title", ""))
        if fixed:
            cleaned.append(fixed)
    nugget["questions"] = cleaned


def generate_nuggets(state: GKScraperState) -> dict:
    """Generate nuggets + MCQs from curated stories + static GK research."""
    all_nuggets = []

    # --- Current Affairs nuggets (from curated stories) ---
    skipped_thin = 0
    for story in state.enriched_stories:
        # Combine article content
        content_parts = []
        source_urls = []
        for article in story.get("articles", []):
            text = article.get("full_text", article.get("snippet", ""))
            if text:
                content_parts.append(f"Source: {article.get('source', '')}\n{text[:1500]}")
                if article.get("url"):
                    source_urls.append(article["url"])

        if not content_parts:
            continue

        # Skip stories where all content is just thin RSS snippets (paywall fallback)
        total_content_len = sum(len(p) for p in content_parts)
        if total_content_len < 400:
            skipped_thin += 1
            print(f"  Skipping thin content: {story['title'][:50]} ({total_content_len} chars)")
            continue

        combined_content = "\n---\n".join(content_parts[:5])

        prompt = f"""/no_think
Create 1 GK nugget for CLAT exam prep from this news story. This will be rendered as an Instagram card, so content must be RICH and DETAILED.

Story: {story['title']}
Category: {story['category']}
CLAT Relevance: {story.get('why_clat_relevant', '')}

Source Content:
{combined_content}

CRITICAL CONTENT RULES:
- "headline": a short punchy hook (2-3 short lines). NOT the article title. Write it like a newspaper headline that makes you stop scrolling.
- "headline_accent": the last line of the headline in gold color - should be a hook/question like "What every CLAT aspirant must know." or "Why India watches closely."
- "key_facts": MUST be 4-5 DETAILED facts. Each fact should be a full sentence with **bold key terms**. Example: "**CRR** - Cash banks must keep with RBI. Higher CRR = less money to lend" NOT just "CRR is important"
- "stats": if the story has notable numbers, include 2-3 stats as {{"num": "2.71Cr", "label": "KERALA VOTERS"}}. Only include if there are real numbers.
- "why_clat_relevant": mention specific Articles, Acts, or legal provisions. Be precise. Example: "Article 324 (Election Commission), Article 170 (State Legislature), UT governance under Part VIII."
- "content": 150-300 words of context. First sentence should work as a subtitle on the card.
- Use ONLY facts from the source content above.

Respond ONLY with JSON:
{{"nuggets": [{{
  "title": "short descriptive title",
  "headline": "Punchy hook line 1.\\nLine 2.",
  "headline_accent": "What every aspirant must know.",
  "category": "{story['category']}",
  "content": "150-300 word context. First sentence = subtitle.",
  "key_facts": ["**Bold term** - detailed explanation with specifics", "**Another** - full sentence fact", "**Term** - what it means and why it matters", "**Fourth fact** - with numbers or provisions"],
  "stats": null,
  "why_clat_relevant": "Article X, Act Y, provision Z - specific exam connection.",
  "source_urls": {json.dumps(source_urls[:3])},
  "difficulty": "basic|intermediate",
  "nugget_type": "current_affairs",
  "questions": [{{
    "text": "question?",
    "options": ["A", "B", "C", "D"],
    "correct_answer": "B",
    "explanation": "why B is correct",
    "bloom_level": "remember|understand",
    "difficulty": "basic|intermediate",
    "tested_concepts": ["concept1"]
  }}]
}}]}}"""

        try:
            resp = llm_worker.invoke([{"role": "user", "content": prompt}])
            raw = resp.content
            batch = extract_json(raw) or {}
            parsed = []
            for n in batch.get("nuggets", []):
                if n.get("title") and n.get("content"):
                    n["source_text"] = combined_content[:6000]  # what the writer saw; the judge checks against it
                    n["source_title"] = story["title"]
                    _clean_questions(n)
                    all_nuggets.append(n)
                    parsed.append(n)

            _audit_data.setdefault("generation_traces", []).append({
                "type": "current_affairs",
                "story_title": story["title"],
                "source_urls": source_urls[:3],
                "source_content_preview": combined_content[:500],
                "raw_llm_response": raw[:2000],
                "nuggets_parsed": len(parsed),
            })
        except Exception as e:
            print(f"  Nugget error ({story['title'][:40]}): {e}")

    # --- Static GK nuggets (from Tavily research) ---
    if state.static_gk_research.get("search_results"):
        subtopic = state.static_gk_research["subtopic"]
        content_parts = []
        source_urls = []
        for r in state.static_gk_research["search_results"]:
            content_parts.append(f"Source: {r['source']}\n{r['content']}")
            if r.get("url"):
                source_urls.append(r["url"])

        combined = "\n---\n".join(content_parts)

        prompt = f"""/no_think
Create 2-3 GK nuggets for CLAT exam prep on this static GK topic. These render as Instagram cards, so content must be RICH and FILL the card.

Topic: {subtopic['name']}
Domain: {subtopic['domain']}

Research Content:
{combined}

CRITICAL CONTENT RULES:
- "headline": a punchy hook (2-3 short lines). NOT a textbook heading. Example: "6 things\\nthe RBI does.\\n"
- "headline_accent": hook line in gold. Example: "Most aspirants know 2."
- "key_facts": MUST be 5-6 DETAILED facts with **bold key terms**. Example: "**Currency management** - issues, distributes and destroys banknotes and coins" NOT just "RBI manages currency"
- "why_clat_relevant": or use "bottom_label": "THE TRAP QUESTION" with a common misconception. Example: '"Setting corporate tax rates is a function of the RBI." FALSE. Tax policy is fiscal (Ministry of Finance), not monetary (RBI).'
- "content": 150-300 words. First sentence = italic subtitle for the card.
- "facts_label": custom label like "6 CORE FUNCTIONS" or "THE 4 KEY TOOLS" instead of generic "KEY FACTS"

Respond ONLY with JSON:
{{"nuggets": [{{
  "title": "short descriptive title",
  "headline": "Punchy line 1.\\nLine 2.",
  "headline_accent": "Hook that makes you read more.",
  "category": "{subtopic['domain']}",
  "content": "150-300 words. First sentence = subtitle.",
  "key_facts": ["**Bold term** - detailed explanation", "**Another** - full fact with numbers"],
  "facts_label": "CUSTOM LABEL or KEY FACTS",
  "bottom_label": "WHY THIS MATTERS FOR CLAT",
  "why_clat_relevant": "Specific articles, acts, common exam traps.",
  "source_urls": {json.dumps(source_urls[:3])},
  "difficulty": "{subtopic.get('difficulty', 'basic')}",
  "nugget_type": "static_gk",
  "questions": [{{
    "text": "?",
    "options": ["A", "B", "C", "D"],
    "correct_answer": "...",
    "explanation": "...",
    "bloom_level": "remember|understand",
    "difficulty": "{subtopic.get('difficulty', 'basic')}",
    "tested_concepts": ["..."]
  }}]
}}]}}"""

        try:
            resp = llm_worker.invoke([{"role": "user", "content": prompt}])
            raw = resp.content
            batch = extract_json(raw) or {}
            for n in batch.get("nuggets", []):
                if n.get("title") and n.get("content"):
                    n["source_text"] = combined[:6000]
                    n["source_title"] = subtopic["name"]
                    _clean_questions(n)
                    all_nuggets.append(n)

            _audit_data.setdefault("generation_traces", []).append({
                "type": "static_gk",
                "subtopic": subtopic["name"],
                "source_content_preview": combined[:500],
                "raw_llm_response": raw[:2000],
            })
        except Exception as e:
            print(f"  Static GK nugget error: {e}")

    thin_msg = f", {skipped_thin} skipped (thin content)" if skipped_thin else ""
    print(f"  Generated {len(all_nuggets)} nuggets ({len(state.enriched_stories)} CA + 1 static GK{thin_msg})")
    return {"nuggets": all_nuggets}


# ---- Node 6: Quality Gate ----------------------------------------------------

# ---- Node 5b: Judge ----------------------------------------------------------

JUDGE_WORKERS = 4
JUDGE_ATTEMPTS = 2


def _usage_cost(usage) -> float:
    """Best-effort cost in dollars from a provider usage object or dict (DeepInfra reports estimated_cost)."""
    value = usage.get("estimated_cost") if isinstance(usage, dict) else getattr(usage, "estimated_cost", None)
    return float(value) if isinstance(value, (int, float)) else 0.0


def _judge_one(nugget: dict) -> tuple[dict | None, str, float]:
    """Ask the judge model to fact-check one nugget against the text it was written from.

    Returns (result or None, error text, estimated dollars spent on the calls made)."""
    prompt = build_judge_prompt(nugget, nugget.get("source_text", ""), nugget.get("source_title", ""))
    error, cost = "", 0.0
    for _ in range(JUDGE_ATTEMPTS):
        try:
            resp = llm_judge.invoke([{"role": "user", "content": prompt}])
            cost += _usage_cost((getattr(resp, "response_metadata", None) or {}).get("token_usage"))
            result = parse_judge_result(extract_json(resp.content))
            if result:
                return result, "", cost
            error = "answer could not be parsed"
        except Exception as e:
            # A reply cut off at the token limit raises here; the usage is on the exception.
            cost += _usage_cost(getattr(getattr(e, "completion", None), "usage", None))
            error = f"{type(e).__name__}: {str(e)[:160]}"
    return None, error, cost


def judge_nuggets(state: GKScraperState) -> dict:
    """Fact-check every nugget with the judge model; drop the ones that fail.

    A nugget is dropped when its source text is about a different story, its facts are not
    supported by that text, or its question/answer key is wrong. A wrong legal reference is
    replaced by the judge's corrected line. If the judge cannot be reached the nugget is dropped
    too (GK_JUDGE_FAIL_OPEN=1 keeps it, marked unverified). Everything is written to the audit.
    """
    if not state.nuggets:
        return {}
    fail_open = os.getenv("GK_JUDGE_FAIL_OPEN", "0") == "1"
    with ThreadPoolExecutor(max_workers=JUDGE_WORKERS) as pool:
        outcomes = list(pool.map(_judge_one, state.nuggets))

    kept, dropped, repaired, unverified = [], [], 0, 0
    total_cost = sum(cost for _, _, cost in outcomes)
    for nugget, (result, error, _cost) in zip(state.nuggets, outcomes):
        verdict, reasons = judge_decision(result)
        record = {"verdict": verdict, "reasons": reasons, "error": error, **(result or {})}
        if verdict == "unverified":
            unverified += 1
            if not fail_open:
                verdict, reasons = "drop", ["judge unavailable"]
        if verdict == "drop":
            dropped.append({"title": nugget.get("title", ""), "reasons": reasons, "problems": record.get("problems", []), "error": error})
            print(f"  JUDGE DROP: {nugget.get('title', '')[:50]} ({'; '.join(reasons)})")
            continue
        fixed = (result or {}).get("why_clat_fixed", "")
        if result and not result["legal_refs_ok"] and len(fixed) >= 20:
            record["why_clat_before"] = nugget.get("why_clat_relevant", "")
            nugget["why_clat_relevant"] = fixed
            repaired += 1
        nugget["judge"] = record
        kept.append(nugget)

    print(f"  Judge ({JUDGE_MODEL}): {len(kept)} passed, {len(dropped)} dropped, {repaired} legal lines repaired, {unverified} unverified, ~${total_cost:.3f}")
    _audit_data["judge"] = {
        "model": JUDGE_MODEL, "input": len(state.nuggets), "passed": len(kept), "dropped": dropped,
        "why_clat_repaired": repaired, "unverified": unverified, "fail_open": fail_open,
        "estimated_cost_usd": round(total_cost, 4),
    }
    return {"nuggets": kept}


# Indian Kanoon / raw case database patterns
KANOON_PATTERNS = [
    "indian kanoon", "indiankanoon.org", " vs ", " v. ", "on [date]",
    "case no.", "writ petition", "civil appeal no", "criminal appeal no",
    "slp (", "special leave petition",
]

# Partisan / opinion-only signals (no legal principle)
PARTISAN_SIGNALS = [
    "slams", "hits back", "lashes out", "blasts", "attacks",
    "demands resignation", "war of words",
]

# Minor-in-sensitive-context patterns
MINOR_SAFETY_PATTERNS = [
    "minor victim", "child victim", "minor girl", "minor boy",
    "juvenile accused", "pocso accused name",
]


def quality_gate(state: GKScraperState) -> dict:
    """Validate nuggets before persistence. Drop bad ones, flag imbalance."""
    if not state.nuggets:
        return {}

    passed = []
    dropped = {"kanoon": 0, "paywall": 0, "partisan": 0, "minor": 0, "hyperlocal": 0, "truncated": 0, "bad_question": 0}

    for nugget in state.nuggets:
        title = nugget.get("title", "").lower()
        content = nugget.get("content", "").lower()
        facts = " ".join(nugget.get("key_facts", [])).lower()
        combined = f"{title} {content} {facts}"
        reason = None

        # Rule 1: Indian Kanoon raw case listing
        kanoon_hits = sum(1 for p in KANOON_PATTERNS if p in combined)
        if kanoon_hits >= 2 and not nugget.get("why_clat_relevant"):
            reason = "kanoon"

        # Rule 2: Paywall residue in generated content
        if not reason:
            paywall_in_content = sum(1 for m in PAYWALL_MARKERS if m in combined)
            if paywall_in_content >= 1:
                reason = "paywall"

        # Rule 3: Too partisan, no legal principle
        if not reason:
            partisan_hits = sum(1 for p in PARTISAN_SIGNALS if p in combined)
            has_legal_hook = any(kw in combined for kw in ["article", "section", "act,", "act ", "amendment", "constitution"])
            if partisan_hits >= 2 and not has_legal_hook:
                reason = "partisan"

        # Rule 4: Named minor in sensitive context
        if not reason:
            if any(p in combined for p in MINOR_SAFETY_PATTERNS):
                reason = "minor"

        # Rule 5: Hyperlocal - no constitutional/national principle
        # (Curation prompt should catch most, this is the safety net)

        # Rule 6: Truncated / missing fields
        if not reason:
            has_title = bool(nugget.get("title", "").strip())
            has_content = len(nugget.get("content", "")) >= 80
            has_facts = len(nugget.get("key_facts", [])) >= 2
            has_clat = len(nugget.get("why_clat_relevant", "")) >= 20
            if not (has_title and has_content and has_facts and has_clat):
                reason = "truncated"

        # Rule 8: every card needs one usable question (4 different options, the key is one of them)
        if not reason:
            questions = nugget.get("questions") or []
            if not questions or question_problem(questions[0]):
                reason = "bad_question"

        if reason:
            dropped[reason] += 1
            print(f"  QG DROP [{reason}]: {nugget.get('title', '')[:50]}")
        else:
            passed.append(nugget)

    # Rule 7: Flag category imbalance (legal > 50%)
    if passed:
        legal_count = sum(1 for n in passed if n.get("category", "").lower().startswith("legal"))
        if legal_count > len(passed) * 0.5:
            print(f"  QG FLAG: Legal Affairs is {legal_count}/{len(passed)} ({int(legal_count/len(passed)*100)}%) - consider diversifying sources")

    total_dropped = sum(dropped.values())
    if total_dropped:
        reasons = ", ".join(f"{k}={v}" for k, v in dropped.items() if v > 0)
        print(f"  Quality gate: {len(passed)} passed, {total_dropped} dropped ({reasons})")
    else:
        print(f"  Quality gate: {len(passed)} passed, all clean")

    # Audit
    _audit_data["quality_gate"] = {
        "input_count": len(state.nuggets),
        "passed_count": len(passed),
        "dropped": dropped,
    }

    return {"nuggets": passed}





def match_stories(state: GKScraperState) -> dict:
    """Link nuggets to existing story graph."""
    if not state.active_stories or not state.nuggets:
        return {}

    for nugget in state.nuggets:
        if nugget.get("nugget_type") == "static_gk":
            continue

        nugget_text = f"{nugget.get('title', '')} {' '.join(nugget.get('key_facts', [])[:3])}"
        nugget_embedding = embed_text(nugget_text)

        best_match = None
        best_score = 0.0

        for story in state.active_stories:
            if not story.get("embedding"):
                continue
            dot = sum(a * b for a, b in zip(nugget_embedding, story["embedding"]))
            norm_a = sum(a * a for a in nugget_embedding) ** 0.5
            norm_b = sum(b * b for b in story["embedding"]) ** 0.5
            if norm_a > 0 and norm_b > 0:
                sim = dot / (norm_a * norm_b)
                if sim > best_score:
                    best_score = sim
                    best_match = story

        if best_score >= STORY_CONTINUATION_THRESHOLD and best_match:
            nugget["story_id"] = best_match["story_id"]
            nugget["is_continuation"] = True
            print(f"  Story match: '{nugget['title'][:40]}' -> '{best_match['title'][:40]}' ({best_score:.2f})")

    return {}


# ---- Node 7: Persist ---------------------------------------------------------


def persist(state: GKScraperState) -> dict:
    """Persist nuggets to Neo4j, update curriculum and story graph."""
    if not state.nuggets:
        print("  No nuggets to persist")
        return {"persisted_count": 0}

    driver = get_neo4j_driver()
    doc_id = f"{GK_DOC_PREFIX}-{state.scrape_date}"

    # Embed all nuggets
    nugget_texts = [f"{n.get('title', '')} {n.get('content', '')}" for n in state.nuggets]
    embeddings = embed_texts(nugget_texts)

    persisted = 0

    with driver.session() as session:
        # Create daily + collection documents
        session.run(
            """
            MERGE (d:Document {documentId: $doc_id})
            ON CREATE SET d.title = $title, d.source = 'gk-scraper-agent',
                d.scrape_date = $date, d.system_document = true, d.created_at = datetime()
            """,
            doc_id=doc_id, title=f"CLAT GK Daily - {state.scrape_date}", date=state.scrape_date,
        )
        session.run(
            """
            MERGE (d:Document {documentId: $doc_id})
            ON CREATE SET d.title = 'CLAT GK Collection', d.source = 'gk-scraper-agent',
                d.system_document = true, d.created_at = datetime()
            ON MATCH SET d.last_updated = datetime()
            """,
            doc_id=GK_COLLECTION_DOC_ID,
        )

        for nugget_idx, (nugget, embedding) in enumerate(zip(state.nuggets, embeddings)):
            block_id = make_block_id(doc_id, nugget.get("title", ""))

            # ContentBlock
            session.run(
                """
                MATCH (d:Document {documentId: $doc_id})
                MERGE (cb:ContentBlock {block_id: $block_id})
                ON CREATE SET
                    cb.chunk_index = $chunk_index, cb.text_content = $text, cb.combined_context = $context,
                    cb.page_from = 0, cb.page_to = 0, cb.page_start = 0, cb.page_end = 0,
                    cb.has_images = false, cb.has_tables = false, cb.image_count = 0, cb.table_count = 0,
                    cb.embedding = $embedding, cb.page_number = 0, cb.bbox = [],
                    cb.chapter_title = $category, cb.section_title = $title, cb.heading_level = 2,
                    cb.image_urls = [], cb.image_descriptions = [], cb.image_types = [],
                    cb.content_type = 'gk_nugget', cb.nugget_type = $nugget_type,
                    cb.definitions = '[]', cb.procedure_steps = '[]', cb.equations = '[]',
                    cb.code_blocks = '[]', cb.tables = '[]',
                    cb.source_urls = $source_urls, cb.key_facts = $key_facts,
                    cb.why_clat_relevant = $why_clat, cb.scrape_date = $date
                MERGE (d)-[:HAS_CONTENT_BLOCK]->(cb)
                """,
                doc_id=doc_id, block_id=block_id, chunk_index=nugget_idx,
                text=nugget.get("content", "")[:5000],
                context=f"GK | {nugget.get('category', '')} | {nugget.get('title', '')}\n\n{nugget.get('content', '')}",
                embedding=embedding,
                category=nugget.get("category", ""), title=nugget.get("title", ""),
                nugget_type=nugget.get("nugget_type", "current_affairs"),
                source_urls=nugget.get("source_urls", []),
                key_facts=nugget.get("key_facts", []),
                why_clat=nugget.get("why_clat_relevant", ""),
                date=state.scrape_date,
            )

            # Link to collection
            session.run(
                "MATCH (d:Document {documentId: $cid}) MATCH (cb:ContentBlock {block_id: $bid}) MERGE (d)-[:HAS_CONTENT_BLOCK]->(cb)",
                cid=GK_COLLECTION_DOC_ID, bid=block_id,
            )

            # Chapter + Section
            session.run(
                """
                MERGE (ch:Chapter {doc_id: $doc_id, title: $cat})
                MERGE (s:Section {doc_id: $doc_id, title: $title, chapter: $cat})
                MERGE (ch)-[:HAS_SECTION]->(s)
                MATCH (cb:ContentBlock {block_id: $bid}) MERGE (s)-[:CONTAINS]->(cb)
                MATCH (d:Document {documentId: $doc_id}) MERGE (d)-[:HAS_CHAPTER]->(ch)
                """,
                doc_id=doc_id, cat=nugget.get("category", ""), title=nugget.get("title", ""), bid=block_id,
            )

            # Questions
            for q_idx, q in enumerate(nugget.get("questions", [])):
                qid = f"{block_id}::q::{q_idx}"
                session.run(
                    """
                    MERGE (q:Question {question_id: $qid})
                    ON CREATE SET q.text = $text, q.bloom_level = $bloom, q.difficulty = $diff,
                        q.question_type = 'multiple_choice', q.expected_time = 60,
                        q.options = $options, q.correct_answer = $answer,
                        q.tested_concepts = $concepts, q.key_points = $concepts,
                        q.doc_id = $doc_id, q.block_id = $bid
                    """,
                    qid=qid, text=q.get("text", ""), bloom=q.get("bloom_level", "remember"),
                    diff=q.get("difficulty", "basic"), options=q.get("options", []),
                    answer=q.get("correct_answer", ""), concepts=q.get("tested_concepts", []),
                    doc_id=doc_id, bid=block_id,
                )

            persisted += 1

        # Update curriculum for static GK
        if state.selected_subtopic:
            session.run(
                """
                MATCH (st:GKSubtopic {name: $name, domain: $domain, curriculum_id: $cid})
                SET st.covered = true, st.last_covered_date = $date
                WITH st
                MATCH (d:GKDomain {name: $domain, curriculum_id: $cid})
                SET d.covered_count = d.covered_count + 1
                """,
                name=state.selected_subtopic["name"], domain=state.selected_subtopic["domain"],
                cid=CURRICULUM_ID, date=state.scrape_date,
            )

        # Update story graph for current affairs nuggets
        for nugget, embedding in zip(state.nuggets, embeddings):
            if nugget.get("nugget_type") != "current_affairs":
                continue

            story_text = f"{nugget.get('title', '')} {' '.join(nugget.get('key_facts', [])[:3])}"

            if nugget.get("is_continuation") and nugget.get("story_id"):
                session.run(
                    "MATCH (s:GKStory {story_id: $sid}) SET s.last_updated_date = $date, s.update_count = s.update_count + 1",
                    sid=nugget["story_id"], date=state.scrape_date,
                )
            else:
                story_id = hashlib.md5(f"{nugget.get('title', '')}-{state.scrape_date}".encode()).hexdigest()[:16]
                story_embedding = embed_text(story_text)
                session.run(
                    """
                    MERGE (s:GKStory {story_id: $sid})
                    ON CREATE SET s.title = $title, s.category = $cat,
                        s.first_seen_date = $date, s.last_updated_date = $date,
                        s.update_count = 1, s.summary = $summary,
                        s.keywords = $keywords, s.embedding = $embedding, s.status = 'active'
                    """,
                    sid=story_id, title=nugget.get("title", ""), cat=nugget.get("category", ""),
                    date=state.scrape_date, summary=nugget.get("content", "")[:300],
                    keywords=nugget.get("key_facts", [])[:5], embedding=story_embedding,
                )

        # Mark dormant stories
        cutoff = (datetime.strptime(state.scrape_date, "%Y-%m-%d") - timedelta(days=30)).strftime("%Y-%m-%d")
        session.run("MATCH (s:GKStory {status: 'active'}) WHERE s.last_updated_date < $cutoff SET s.status = 'dormant'", cutoff=cutoff)

    driver.close()

    # Redis
    try:
        import redis as redis_lib
        r = redis_lib.from_url(REDIS_URI)
        r.set("gk:latest_date", state.scrape_date)
    except Exception:
        pass

    print(f"  Persisted {persisted} nuggets to Neo4j")
    return {"persisted_count": persisted, "doc_id": doc_id}


# ---- Build Graph -------------------------------------------------------------


def build_gk_scraper_graph():
    graph = StateGraph(GKScraperState)

    graph.add_node("load_history", load_history)
    graph.add_node("fetch_and_curate", fetch_and_curate)
    graph.add_node("extract_content", extract_content)
    graph.add_node("research_static_gk", research_static_gk)
    graph.add_node("generate_nuggets", generate_nuggets)
    graph.add_node("judge_nuggets", judge_nuggets)
    graph.add_node("quality_gate", quality_gate)
    graph.add_node("match_stories", match_stories)
    graph.add_node("persist", persist)

    graph.set_entry_point("load_history")
    graph.add_edge("load_history", "fetch_and_curate")
    graph.add_edge("fetch_and_curate", "extract_content")
    graph.add_edge("extract_content", "research_static_gk")
    graph.add_edge("research_static_gk", "generate_nuggets")
    graph.add_edge("generate_nuggets", "judge_nuggets")
    graph.add_edge("judge_nuggets", "quality_gate")
    graph.add_edge("quality_gate", "match_stories")
    graph.add_edge("match_stories", "persist")
    graph.add_edge("persist", END)

    return graph.compile()


# ---- Main -------------------------------------------------------------------


def run_gk_scraper(scrape_date: str | None = None):
    if not scrape_date:
        scrape_date = datetime.now(IST).strftime("%Y-%m-%d")

    print(f"\n{'='*60}")
    print(f"CLAT GK Scraper - {scrape_date}")
    print(f"{'='*60}")

    # Idempotency
    driver = get_neo4j_driver()
    with driver.session() as session:
        result = session.run("MATCH (d:Document {documentId: $did}) RETURN d", did=f"{GK_DOC_PREFIX}-{scrape_date}")
        if result.single():
            print(f"  Already ran for {scrape_date}, skipping")
            driver.close()
            return
    driver.close()

    # Reset audit
    _audit_data.clear()
    _audit_data["scrape_date"] = scrape_date
    _audit_data["started_at"] = datetime.now(timezone.utc).isoformat()

    graph = build_gk_scraper_graph()
    result = graph.invoke(GKScraperState(scrape_date=scrape_date))

    # Save audit
    _audit_data["finished_at"] = datetime.now(timezone.utc).isoformat()
    _audit_data["persisted_count"] = result.get("persisted_count", 0)
    _audit_data["final_nuggets"] = result.get("nuggets", [])
    _audit_data["errors"] = result.get("errors", [])
    save_audit(scrape_date, _audit_data)

    print(f"\n{'='*60}")
    print(f"Done. Persisted {result.get('persisted_count', 0)} nuggets.")
    print(f"{'='*60}\n")
    return result


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="CLAT GK Daily Scraper")
    parser.add_argument("--date", type=str, default=None, help="Scrape date (YYYY-MM-DD)")
    args = parser.parse_args()
    run_gk_scraper(args.date)
