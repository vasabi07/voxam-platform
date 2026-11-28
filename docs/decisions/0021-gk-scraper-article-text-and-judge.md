# 0021 - GK scraper: read the article body, back up stories, fact-check with a judge

- **Status:** Accepted (sprint); judge model choice still open; code is in the worktree, not committed
- **Date:** 2026-11-25
- **Area:** scraper, guardrails

## Context
Twelve stored runs (9 April to 24 November) and yesterday's 11 cards were read by hand against their stored source text (`docs/demo/gk_scraper_architecture.html`). Since 18 April, 40 of 45 curated Hindu articles were replaced by a Tavily search on the story title, and in the last run 4 of 9 news cards contradicted or did not follow their source (wrong year, a statement attributed to the Chief Justice of India, a US Defense Department story, an unrelated app).

Cause: the paywall check looked for phrases in the first 1,000 characters of the page's markdown. The Hindu's page starts with a hidden account dialog ("You are logged in ... Active Subscription. Subscribe now"), so every Hindu article was flagged and the fallback ran. The article body was on the page (0.8 to 3.7 thousand characters on 10 pages measured on 25 November). Separately, the "judge" model (Qwen3.5-397B on DeepInfra) was defined in the first commit (22 April) and never called in any commit since.

## Options considered
| Option | What we saw | Verdict |
|---|---|---|
| Keep the Tavily title-search fallback, tighten the paywall check | The fallback feeds Tavily's own written answer (which can say "the sources do not provide information") and results from other sites to the writer | Rejected |
| Add a library (trafilatura) for extraction | Not installed; would add a dependency | Not needed: paragraph-density extraction with BeautifulSoup gave body text on 18 of 18 sample pages from 8 publishers |
| Read the article body, run the paywall check on the body, skip unreadable stories and try 5 backups | Live run of the real step: 10 stories kept from 6 publishers, a dead link skipped | **Chosen** |
| Judge on the same model as the writer | A card and its checker would agree with each other | Rejected: the judge stays a different model (gpt-oss-120b writes, Qwen judges) |
| Judge fails open when unreachable | Unverified cards reach students and Instagram | Fail closed by default (`GK_JUDGE_FAIL_OPEN=1` to override) |

## Decision
- `lib/article_text.py`: extract the body and check for a paywall on the body (short body or wording inside it).
- The curator sees 80 articles taken in turns across feeds (`lib/gk_guards.select_for_curation`); the picks beyond the best 10 are kept as backups; `extract_content` keeps the first 10 stories that have a readable article and no longer calls Tavily for paywalled ones.
- Questions are repaired in code (plain options, key = option text, seeded shuffle); the quality gate drops a card without a usable question.
- New step `judge_nuggets` between writing and the gate (policy in `lib/gk_guards.judge_decision`).
- The safety filter matches at word starts; the digest is dated by the IST day; the audit keeps the full source text, feed health and judge verdicts with estimated cost.

## Consequences
- 62 new tests pass; the real article-reading step was run on live pages. Not yet run: the whole pipeline, the new feed sampling, the judge on full source text.
- **Open: the judge model.** Qwen3.5-397B uses all 4,096 tokens thinking before it writes JSON (`/no_think` has no effect), so 9 of 11 calls on yesterday's cards failed; about $0.013 per failed call, 11 minutes for 11 cards. The 2 calls that returned were right (no "Space Activities Act, 2023", no "Public Service Commission Act, 1950"). Choose a non-thinking model or switch thinking off, then repeat on the same cards. `GK_JUDGE_MODEL` selects the model.
- Cost of the judge test so far: about $0.25 to $0.5 on DeepInfra (estimated from the API's own cost field; the first, interrupted run was not measured).
- Not changed: prompt example leakage, card length, literal markdown, category labels, the Instagram token, the policy on sensitive legal headlines.

## Evidence
`docs/demo/gk_scraper_architecture.html`; `python/lib/article_text.py`, `python/lib/gk_guards.py`, `python/agents/gk_scraper_agent.py`; tests in `python/tests/lib/` and `python/tests/agents/test_gk_scraper_judge.py`; stored runs and scripts in `chat_quality/gk_review/`.
