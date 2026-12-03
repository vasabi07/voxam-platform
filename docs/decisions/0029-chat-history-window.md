# 0029 - Chat prompt: changing part after the history (adopted); token-budget window (not adopted yet)

- **Status:** Accepted for the prompt order; Proposed for the token budget and anchoring (needs a longer test)
- **Date:** 2026-12-02
- **Area:** chat agent, cost, prompt cache
- **Builds on:** 0023 (the 8-turn window), 0025 (after-reply work)

## Context
The chat model sees the last 8 earlier turns as conversation only (0023). The number was a first cut and
was never tuned. Measured on the eval answers (median 205 tokens, p95 411), 8 turns are about 2,100 tokens,
roughly a quarter of the 9,000 input tokens a turn sends. A token budget, with older turns folded into thread
memory, is the usual alternative. A second question came with it: does a more stable history help OpenAI's
prompt cache?

The system prompt already puts its static text first (about 3,000 tokens, after about 2,400 tokens of tool
definitions) and the parts that change per turn (date, document list, active document, thread memory, working
context) last, but those still sit **before** the history. The cached prefix therefore ends at the changing
part, and the history can never be in it.

## Options considered
One scripted 10-turn conversation on one document, run through the real chat graph under three settings,
one run each (30 turns plus one warm-up, about $0.09). Turns 3 to 10 shown, because turns 1 and 2 of B repeat the
beginning of prompts A had just sent (turn 1 of B was a full cache hit, which says nothing about the setting).

| Setting | Cached input tokens | Input tokens | Cost per turn | Verdict |
|---|---|---|---|---|
| A. Last 8 turns; changing part inside the system prompt (the old behaviour) | 25.4% | 77,543 | $0.0035 | baseline |
| B. Token budget (2,500, 2 to 12 turns) with the window start moving in steps of 3 turns | 29.5% | 76,399 | $0.0034 (-4%) | not adopted yet: input volume barely changed |
| C. B, and the changing part moved after the history | 53.6% | 76,350 | $0.0026 (-24% against A) | the reorder is adopted |

- In A (nine of ten turns; one miss) and in B (turns 3 to 10) the cache served exactly 2,816 tokens. In C, from turn 3 on, it served 4,864 to 5,888.
  The tools plus the static prompt are about 5,400 tokens, so only C reached them, and in its later turns it
  reached into the history as well.
- The token budget did shrink the window when answers were long (5 to 6 earlier turns against 8 at turns 9 and
  10). Everything it dropped was still recalled: at turn 10 all three settings repeated the reflex-arc steps they
  had given at turn 2 word for word, B from thread memory, since turn 2 was outside its window.
- The test did not separate the reorder from the anchoring, and a 10-turn conversation never gets long enough
  for an 8-turn window to slide, which is where anchoring should matter. Not run: reorder with the 8-turn
  window, and a 30-turn conversation.

## Decision
- `CHAT_DYNAMIC_AFTER_HISTORY` is on by default for OpenAI models: the static system prompt, then the earlier
  turns, then the changing part as a second system message, then the current turn. Off for other providers,
  which may not accept a system message after the history.
- `CHAT_HISTORY_TOKEN_BUDGET`, `CHAT_HISTORY_MAX_TURNS` and `CHAT_HISTORY_ANCHOR_TURNS` stay available and
  off. The window is still the last 8 turns. Revisit with a 30-turn conversation and a reorder-only setting.

## Consequences
- About 24% lower cost per turn on the measured conversation, from cached input tokens. This is a cost result
  only: **first-word latency did not improve** (medians 2.21, 2.26 and 2.40 s for A, B and C; C had slow turns
  of 4.9 s (turn 4) and 3.8 s (turn 1)). Ten turns cannot separate that from provider noise, so no latency claim is made.
- Recall at turn 9 ("which of my questions was about the brain?"): A answered correctly. B and C found the right
  question but each added something the student had not said (B "related queries", C a second invented
  question). One sample each; sampling noise cannot be told apart from an effect of the order.
- The fallback model (DeepInfra) receives the same messages if the primary fails. A system message after the
  history is untested there. DeepInfra credits were already exhausted at the time of writing.
- The cache is not guaranteed even for an identical prefix, so the cached share is a rough signal from one run
  per setting.

## Evidence
`python/evals/chat/history_eval.py`, `python/evals/chat/results/history_eval.jsonl`,
`docs/topics/chat_history_window_report.html`, `python/tests/agents/test_chat_history_window.py`,
`python/agents/chat_history.py` (`select_earlier_turns`), `python/agents/chat_agent.py` (`assemble_llm_messages`).
