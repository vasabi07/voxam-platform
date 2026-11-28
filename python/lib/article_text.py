"""Pull the article body out of a news page, and tell a real paywall from page chrome.

Why this exists: the scraper used to check the first 1,000 characters of the page's
markdown for paywall wording. The Hindu's page starts with a hidden account dialog
("You are logged in ... You don't have any Active Subscription. Subscribe now"), so every
Hindu article was flagged as paywalled and replaced by search-engine text, even though the
full article was on the page (see docs/demo/gk_scraper_architecture.html). The check now
runs on the extracted article body only.
"""

from __future__ import annotations

import re
from collections import defaultdict

from bs4 import BeautifulSoup

# Elements that never hold article text.
_DROP_TAGS = ["script", "style", "noscript", "nav", "header", "footer", "aside", "form", "iframe", "svg", "button"]
# Lines that are page furniture even when they sit in a paragraph.
_BOILERPLATE_LINE = re.compile(
    r"^(advertisement|subscribe|sign in|log in|login|read more|also read|related|follow us|share this|"
    r"copyright|all rights reserved|click here|download the|if you are already a registered user|"
    r"users can access their older comments|by registering|we use cookies)",
    re.I,
)
# Wording that appears INSIDE the article body when the site cut it off behind a meter or paywall.
PAYWALL_BODY_MARKERS = [
    "subscribe to continue reading", "subscribe to read", "to continue reading", "continue reading this article",
    "you have reached your limit", "you've reached your limit", "reached your free article",
    "this article is for subscribers", "subscribers only", "premium article", "sign in to read",
    "already a subscriber", "unlock this article", "create an account to read", "membership required",
    "become a member to read", "free articles remaining",
]

MIN_PARAGRAPH_CHARS = 40
MIN_BODY_CHARS = 600  # shorter than this is a teaser or a failed extraction, not an article


def extract_article_text(html: str, max_chars: int = 6000) -> str:
    """Return the article body of a news page as plain text (paragraphs joined by blank lines).

    Strategy: drop page furniture tags, group the remaining paragraphs by their parent element and
    keep the parent that holds the most paragraph text (the article body). If that is thin, use
    every paragraph on the page. Empty string if the page has no usable paragraphs.
    """
    if not html:
        return ""
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(_DROP_TAGS):
        tag.decompose()

    groups: dict[int, list[str]] = defaultdict(list)
    parents: dict[int, object] = {}
    for p in soup.find_all("p"):
        text = p.get_text(" ", strip=True)
        if len(text) < MIN_PARAGRAPH_CHARS or _BOILERPLATE_LINE.match(text):
            continue
        parent = p.parent
        groups[id(parent)].append(text)
        parents[id(parent)] = parent
    if not groups:
        return ""

    # The densest parent is the article body. If it sits inside an <article> element, use every
    # paragraph of that element when it holds at least as much text (some pages split the body).
    best_key = max(groups, key=lambda k: sum(len(t) for t in groups[k]))
    chosen = groups[best_key]
    best_parent = parents[best_key]
    article_el = best_parent if best_parent.name == "article" else best_parent.find_parent("article")
    if article_el is not None:
        in_article = [t for t in (p.get_text(" ", strip=True) for p in article_el.find_all("p"))
                      if len(t) >= MIN_PARAGRAPH_CHARS and not _BOILERPLATE_LINE.match(t)]
        if sum(len(t) for t in in_article) >= sum(len(t) for t in chosen):
            chosen = in_article
    if sum(len(t) for t in chosen) < MIN_BODY_CHARS:
        # Some sites put the body in many small wrappers; fall back to every paragraph on the page.
        everything = [t for k in groups for t in groups[k]]
        if sum(len(t) for t in everything) > sum(len(t) for t in chosen):
            chosen = everything
    text = "\n\n".join(chosen)
    return text[:max_chars]


def looks_paywalled(body: str) -> bool:
    """True when the extracted article body is a teaser or carries paywall wording."""
    if len(body or "") < MIN_BODY_CHARS:
        return True
    lower = body.lower()
    return any(marker in lower for marker in PAYWALL_BODY_MARKERS)
