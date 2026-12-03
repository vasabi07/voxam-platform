# 0031 - Thread memory records who made a claim; single-thread memory measured

- **Status:** Accepted
- **Date:** 2026-12-02
- **Area:** chat agent, thread memory
- **Builds on:** 0023 (structured thread memory)

## Context
There was no measurement of how well one chat remembers. `python/evals/chat/memory_eval.py` runs a scripted study chat
through the production path (a real thread, the real graph and Redis checkpoint, the real memory update after each reply,
messages saved and embedded; gpt-4.1-mini for the agent and the memory) and asks the agent about earlier turns. Each answer
was graded by reading it against the transcript. The model is shown the last 8 turns, so a probe more than 8 turns after its
source has to be answered from thread memory or the recall tool.

Run 1 (31 turns, 12 probes): 11 right. The miss: "What was my friend wrong about?" was answered with the student's own
earlier mistake. The memory held both wrong claims, but a check recorded only the claim and the verdict, so a claim the
student was repeating from a friend looked like any other.

## Options considered
| Option | Verdict |
|---|---|
| Leave it; rely on the model to infer who said what from the claim text | Rejected: it picked the wrong claim |
| **Add `by` to a check (who made the claim; default "student"), show it when it is not the student, and tell the memory model to fill it for relayed claims** | **Chosen** |
| Store every message verbatim in memory | Rejected: unbounded; that is what the message history and recall are for |

## Decision
`Check.by` in `agents/thread_memory.py`. It is stored only when it is not "student", so existing memories are unchanged and
still render. The rendered line reads `WRONG (said by the student's friend, not the student): "..."`.

## Evidence
| Run | Turns | Probes | Right | In the last 8 turns | Older |
|---|---|---|---|---|---|
| 1, before the fix | 31 | 12 | 11 | 3 of 3 | 8 of 9 |
| 2, after the fix | 43 | 15 | 15 | 3 of 3 | 12 of 12 |

- Run 2 repeats run 1's 12 probes and adds 3, so there are **15 different probes**, not 27. Run 2 was also measured after
  fixing run 1's one miss, so it is not an unbiased result for that probe. Counting the first-run miss as a miss and adding
  the 3 new probes (all right), 14 of 15 were right: about 93%, with a 95% range of about 70% to 99%. "Above 90%" is plausible,
  not shown.
- No probe needed `recall_history`: the memory held every fact, including a quiz score and a mnemonic mentioned in passing.
- One chat, one topic, one author of both the chat and the probes. Not tested: hundreds of turns, details the memory does
  not keep, vague or contradictory statements, facts that change, things never said, a different memory model. A broader run
  is needed before a number goes in a claim: about 6 chats and 70 probes would narrow the range to roughly plus or minus 8 points.

## Files
`python/agents/thread_memory.py`, `python/tests/agents/test_thread_memory.py`, `python/evals/chat/memory_eval.py`,
`python/evals/chat/results/memory_eval_before.jsonl`, `python/evals/chat/results/memory_eval_after.jsonl`.
