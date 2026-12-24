# Chat / RAG over the student's own notes: Nov 2025 → Oct 2026

How Workspace chat went from a toolless CopilotKit demo to an agentic
GraphRAG assistant, and why the biggest latency win had nothing to do with
the model. Sources: 12 commits (much of the May work landed inside the
May 14 bundle commit), 8 TTFB runs and 12 retrieval A/B runs from May 2-3
in `python/tests/eval/reports/`, the routing probe, and the October review.
Decisions: `docs/decisions/0004`, `0009`.

## TL;DR
- **v0 (Nov 3, 2025):** CopilotKit demo, one node, gpt-4o-mini, no tools,
  no retrieval, in-memory history.
- **Nov 28:** a fixed pipeline: optional query rewrite → hybrid vector +
  keyword search with RRF → answer. **No user scoping**: retrieval
  searched every document in the index.
- **Dec → Feb:** user scoping, then an **agentic** tool-calling loop with
  Text2Cypher, a running summary and streaming; section-sibling expansion.
- **May 2-3, the measurement sprint:** six LLMs on routing and TTFB, a
  four-way retrieval A/B, and a profiling pass that found two plumbing
  wedges. **Median factoid TTFB 4,072 → 2,121 ms on the same model** after
  caching a Neo4j driver and a per-turn lookup. gpt-4.1-mini chosen.
- **May 14:** concept expansion via the graph (`TEACHES`), threads
  persisted in Postgres, reranking behind a flag (it lost the A/B).
- **Oct:** Text2Cypher made read-only; the review found the "user-filtered"
  search is post-filtered (a recall bug at scale).

## What it is today
`/chat/stream` (SSE through a Next.js route) runs a LangGraph agent with
the model chosen by `CHAT_LLM_PROVIDER` (default gpt-4.1-mini). The agent
picks a tool:
- `search_documents` (hybrid vector + fulltext, RRF, section-sibling expansion);
- `search_documents_concept` (for comparisons: expand through
  `ContentBlock-[:TEACHES]->Concept<-[:TEACHES]-ContentBlock`);
- `list_chapter_contents`;
- `query_structure` (Text2Cypher, read-only);
- `get_questions`;
- UI tools that open the QP, upload or learn forms.

Retrieval is anchored at `(User)-[:UPLOADED]->(Document)`. History lives in
the Redis checkpointer with a running summary; threads and messages are
mirrored to Postgres (`ChatThread`, `ChatMessage`) so a reload restores them.

---

## 1. Timeline

### Phase 0: CopilotKit demo (Nov 3, 2025)
`ed80c90`. "Simple chat agent for testing CopilotKit integration. No tools,
just basic conversation." One `chat_node`, gpt-4o-mini at temperature 0.7,
`MemorySaver` (lost on restart), CopilotKit's AG-UI endpoint.

### Phase 1: A RAG pipeline (Nov 28, 2025)
`5e7000d` "GraphRAG + Agentic RAG chat". A fixed graph:
`should_rewrite?` → `query_rewriter` (gpt-4o-mini) or skip → `retriever` →
`generator`. `retrieval.py` introduced **hybrid search**: vector
(`contentBlockEmbeddingIdx`) plus fulltext, fused with **RRF** (k = 60).
- **No user or document scoping.** The query ran over the whole index
  (the code had `# doc_id can be used for scoped retrieval in future`).
  Harmless with one developer, a data leak with two users.

### Phase 2: Scoped and agentic (Dec 2025 → Feb 2026)
- `48fb73e` (Dec 13): auth arrives, and retrieval starts at
  `(User)-[:UPLOADED]->(Document)`, optionally narrowed to one document.
- `acaaef0` (Jan 25):
  - **tool calling** replaces the fixed pipeline (`bind_tools`);
  - **`query_structure`** (Text2Cypher on Groq Llama 8B, for questions
    about chapters and structure);
  - a **running conversation summary**;
  - a custom **`/chat/stream`** endpoint; the CopilotKit AG-UI agent was
    dropped (kept until Oct as `chat_agent_backup_copilotkit.py`, now archived).
- `16d6d8a` (Feb 17): **section-sibling expansion**: hits pull in
  neighbouring blocks from the same section, so answers aren't built from
  a single chunk.
- `29f73da` (Feb 25): a concept-boosted retrieval for weak concepts
  (`retrieve_with_concept_boost`). **Never wired in**; still dead code in October.

### Phase 3: Fast models (Apr 2026)
- `900ff46` (Apr 12): **Cerebras gpt-oss-120b** as primary, Groq as fallback,
  the same switch as the exam agent.

### Phase 4: The measurement sprint (May 2-3, 2026)
Three harnesses were built and run over one biology chapter
(`biology-ch6-controlcoord`):

**a) Routing probe** (`archive/scripts/probe_chat_tool_calling.py`, 3
golden queries including a comparison):

| Model | Routing | Tool decision |
|---|---|---|
| Cerebras gpt-oss-120b | **2/3** (missed "compare X with Y") | 476 ms |
| DeepInfra Kimi K2.6 | 3/3 | 9,111 ms |
| DeepInfra GLM-5.1 | 3/3 | 1,481 ms |
| DeepInfra MiniMax-M2.5 | 3/3 | 1,378 ms |
| DeepInfra Qwen3.6-35B | 3/3 | 2,302 ms |
| OpenAI gpt-4.1-mini | 3/3 | 1,756 ms |

**b) TTFB harness** (`tests/eval/chat_agent_ttfb_harness.py`): 6 questions
(factoid, conceptual, summary), per-stage timings. Medians:

| Provider (May 3 run) | Tool decision | Retrieval | TTFB factoid / conceptual / summary |
|---|---|---|---|
| Cerebras gpt-oss | 1,020 ms | 2,616 ms | 5.5 / **16.9** / 3.8 s |
| DeepInfra GLM | 2,200 | 1,490 | 7.7 / 10.4 / 6.4 s |
| DeepInfra MiniMax | 2,880 | 1,306 | 6.7 / 9.1 / 5.6 s |
| Together GLM | 1,950 | 1,536 | 6.5 / 11.8 / 3.4 s |
| Together MiniMax-2.7 | 3,392 | 1,252 | 8.7 / 18.0 / 5.7 s |
| **gpt-4.1-mini, before plumbing fix** | 1,380 | 1,398 | 4.1 / 4.5 / 3.1 s |
| **gpt-4.1-mini, after plumbing fix** | 741 | **792** | **2.1 / 3.0 / 2.1 s** |

The fastest tool-decider (Cerebras) had the slowest conceptual answers,
and Together was no faster than DeepInfra on long-context composition
despite its TTFT claims.

**c) The plumbing audit.** Hours went into model swaps until one question
("how many calls are going each time?") turned the work toward profiling.
Two wedges had nothing to do with the LLM:
1. `get_neo4j_driver()` built a **new driver and ran a health check on
   every retrieval** (475-1,060 ms per call);
2. the user's document list was **fetched from Neo4j twice per turn**.

Caching both took gpt-4.1-mini's median factoid TTFB **4,072 → 2,121 ms**
in the harness (one tracked scenario went 4,664 → 1,996 ms, -57%). **No
model change.**

**d) Retrieval A/B** (`tests/eval/rag_ab_harness.py`, 10 golden queries:
direct and paraphrased; 12 runs, latest shown):

| Variant | Keyword recall | Section recall | p50 |
|---|---|---|---|
| baseline (plain embedding, RRF) | 0.95 | 0.90 | 1,137 ms |
| + Cohere rerank-v3.5 | 0.90 | 0.90 | 1,689 ms |
| context-prefixed embedding | 0.95 | 0.90 | 1,182 ms |
| both | 0.90 | 0.90 | 1,637 ms |

Reranking **cost about 550 ms and lost recall** on a paraphrased query;
it stays off (`RAG_RERANK_ENABLED=0`). The context prefix (a 2-3 sentence LLM-written note situating the chunk
in its document, prepended before embedding, after Anthropic's
"Contextual Retrieval") matched the baseline on this set; it's on by
default at ingest.

**Decision (May 3):** gpt-4.1-mini default, MiniMax-M2.5 fallback,
provider presets switchable by env (decision 0004).

### Phase 5: GraphRAG-lite and persistence (May 14, 2026)
In the bundled commit `fceaa1b`:
- **`search_documents_concept`**: for comparison questions, expand
  through `TEACHES` edges to blocks teaching the related concepts. This
  is exactly the case the Cerebras routing probe got wrong;
- optional rerank in code;
- **`ChatThread` / `ChatMessage`** in Postgres, so threads survive reloads;
  title generation runs in the background.

### Phase 6: Review (Oct 2026)
- `a8690c0`: Text2Cypher ran LLM-written Cypher in a read-write session,
  gated by substring checks (`CREATE(` slipped through). It now runs in a
  **read transaction** with a word-boundary check; 8 tests.
- Found, not yet fixed:
  - **search is post-filtered.** The vector index returns a global top
    `3k` (all users, about 300 CLAT passages, every GK story), and only
    then keeps the user's blocks, so recall drops as the index grows (A8 #1);
  - an injected Text2Cypher query can still add an unscoped second `MATCH` (A8 #2);
  - a missing provider key fails the whole API at import (A8 #3).

---

## 2. v0 vs now
| | v0 (Nov 2025) | Now |
|---|---|---|
| Shape | One LLM node | Tool-calling agent with 5 retrieval/structure tools and 3 UI tools |
| Retrieval | none | Hybrid vector + fulltext, RRF, section siblings, concept expansion via the graph |
| Scope | n/a, then the whole index (Nov 28) | The user's documents via `UPLOADED`, optionally one document |
| Model | gpt-4o-mini | gpt-4.1-mini (6 alternatives measured), MiniMax fallback, env presets |
| Latency | not measured | Median TTFB about 2.1-3.0 s by question type (harness, May 3) |
| Memory | `MemorySaver`, lost on restart | Redis checkpointer + running summary + Postgres threads |
| Frontend | CopilotKit | Custom SSE route and thread UI |
| Safety | n/a | Read-only Text2Cypher with a write gate |
| Testing | none | Routing probe, TTFB harness, retrieval A/B, golden query sets |

## 3. Patterns worth remembering
1. **Profile before you swap models.** The model bake-off moved TTFB by
   seconds between providers, but the best *same-model* improvement was a
   cached driver (decision 0004).
2. **Measure the stage, not the total.** Splitting TTFB into tool
   decision / retrieval / stream showed where each provider was slow.
   "Fast" Cerebras was fast at deciding and slow at answering.
3. **Fancy retrieval has to earn its place.** Reranking lost the A/B and
   stays off; the context prefix tied and stays on only because it's cheap.
4. **Isolation is a property of every query.** v1 searched everyone's
   documents; October still found post-filtering and Text2Cypher paths
   that need anchoring (decision 0009).
5. **Dead code is a design smell.** Concept-boosted retrieval was written
   for personalisation in February and never called; D1 is where it gets used.

## 4. Still weak
Post-filtered vector search (A8 #1, the important one); Text2Cypher could
be replaced by templated structure queries (A8 #2); the summary model needs
a Cerebras/Groq key (A8 #4); retrieval quality evals need a live graph
(A8 #8); chat doesn't feed the student model (D1).

## 4b. Multi-part questions (Dec 2026)
A review on 12-13 Dec found that single-document questions were good and multi-part ones were not (a part missed in
4 of 25 general-chat questions and 4 of 18 document-chat ones on a 44-question set). Causes: the prompt listed 10 of 22 documents,
the search tools could not be pointed at one document, the prompt contradicted itself on multi-document questions, and
document chat answered from one blended search. The old evals missed it because 8 of 249 questions had two gold
documents and the grade was "is the answer right", which a model that knows physics passes without retrieval. Fix and
numbers: decision 0037; working document `docs/topics/chat_agent_issues_2026-12-12.html`.

## 5. Interview talking points
- "I benchmarked six LLMs for routing and latency, then got a bigger win
  by caching a database driver: factoid TTFB 4.1 s → 2.1 s, same model."
- "The fastest model at tool selection was the slowest at answering; I
  measured per stage to see that."
- "Reranking sounded better and lost the A/B, so it's off."
- "My first RAG searched every user's documents. Here's how isolation is
  enforced now, and the recall bug I found doing it."
