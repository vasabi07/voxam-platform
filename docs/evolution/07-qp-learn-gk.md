# Question papers, the learn agent and the GK pipeline (shorter histories)

These three have thin git histories (much of their work sits inside the
Jan 25 and May 14 bundle commits), so this is a compact record of what
changed, without a phase-by-phase narrative.

## Question-paper generation
| When | Change |
|---|---|
| Nov 3, 2025 (`ed80c90`) | `qp_agent.py`: a LangGraph pipeline where gpt-4.1 picks question ids via structured output (`QuestionPlanResponse`), questions grouped by chunk, stored in Redis + Postgres |
| Nov 28 (`5e7000d`) | Reads `QuestionSet` JSON blobs from Neo4j |
| Feb 25 (`29f73da`) | Individual `Question` nodes; selection over per-question metadata |
| May (in `fceaa1b`) | **Mastery-aware selection**: a 40% quota of questions on the student's weak concepts, enforced in code after the LLM picks (`_enforce_quota`) because a soft preference was "too soft to verify or demo" |
| May 15 → (committed Oct 21, `4ff0839`) | **`mock_qp_agent.py`** for CLAT mocks: deterministic blueprint, whole passages, no LLM (decision 0010) |
| Oct 21-22 | Review A7: the LLM planner can return fewer questions than asked and drops CLAT `foundation` questions with its default filter; the mock blueprint totals 122, not 120; mocks don't avoid repeat passages. D2 designs a brain-driven voice paper |

**Arc:** LLM-planned everywhere → deterministic where the shape is fixed
(mocks) → a deterministic, explainable selector proposed for voice (D2).
Same lesson as the exam agent: put constraints in code.

## The learn agent (voice tutor)
| When | Change |
|---|---|
| Nov 2025 | "Learn mode" was a second prompt inside the exam agent ("ENCOURAGE DISCUSSION, PROVIDE GUIDANCE") |
| Jan 25, 2026 (`acaaef0`) | **Its own agent**: `learn_agent.py` with a conversational flow (greeting → pick document → pick topic → teaching), an LLM content router, **web search when the notes don't cover something** (announced before it runs), running summary, an LLM session summary (`LearnSessionSummary`), and a streaming realtime session (`realtime_learn_streaming.py`). The earlier `realtime_learn.py` stayed as legacy (archived Oct 22) |
| Oct 22 (`04ced29`) | **No learn summary had ever been saved**: the insert lacked `id` and, in the conversational flow, `lpId`. Fixed. Still open: the summary only runs when the graph decides teaching is done, so a student who hangs up gets none (review A9 #1); learn voice isn't metered or turn-locked |

**Arc:** split from the exam agent early, then barely touched. Its session
summaries (concepts the student struggled with) are the planned learn → brain
input (D1), once they're actually written.

## The CLAT GK (current affairs) pipeline
| When | Change |
|---|---|
| Apr 22, 2026 (`1d01a68`) | **GK scraper agent**: RSS feeds + Tavily gap-fill + LLM curation + a quality gate, into Neo4j under its own `GKCurriculum → GKDomain → GKSubtopic → GKStory` labels; a **Remotion renderer** service that turns stories into image cards (uploaded to R2); **Instagram carousel posting** via the Meta Graph API with LLM captions; Celery beat at 4 AM IST |
| Apr-May | Daily GK page in the CLAT app (`/gk/daily`, `/gk/dates`, stories, search) |
| May 15 → (committed Oct 21) | **Curated GK passages** for mocks (`clat_gk_content_generator.py`, 6 passages × 5 questions), separate from the daily feed because 1-question-per-story doesn't match the CLAT GK format |
| Oct 21 (`6276888`) | The Daily GK page failed on every first load (`redis` never imported in `/gk/daily`); fixed. Scrape jobs moved to the ingestion queue so they can't delay reports (`314a244`) |

**Arc:** a content engine that also fed marketing (cards, Instagram),
kept in its own subgraph (decision 0009). Its curated passages are what
let mocks reach the full five sections.
