"""How well does one chat remember? A single thread, run the way /chat/stream runs it.

One scripted study chat on one document (45 turns). Most turns teach something; some are probes that ask
about something said earlier: a fact the student told the agent, an answer the agent had to correct, a list the
agent gave, a casual detail. Every turn goes through the production path: a real ChatThread row, the real graph and
Redis checkpoint, the real memory update after each reply, persistence and message embeddings for recall. Only the
chat-message credits are bypassed. Production models (gpt-4.1-mini for the agent and the memory update).

For each probe it records the answer, the tools the model called, how far back the information is (turns since it
was said; the model is shown the last 8 earlier turns), and whether the thread memory held the facts at that moment.
Nothing is judged by a model: the answers are graded by a person (here: Claude) reading each one against what was
said in the transcript. The test chat is deleted at the end.

  docker cp python/. python-api-1:/app/   (or just agents, services, evals)
  docker exec -e EVAL_USER_ID=$EVAL_USER_ID -w /app python-api-1 /app/.venv/bin/python -m evals.chat.memory_eval
  python -m evals.chat.memory_eval --report results/memory_eval_before.jsonl     # the table, from a saved run

Cost: about $0.25 for the agent, plus a few cents for memory updates and embeddings.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1]))

from evals.chat.agent_eval import Timer, cost_of  # noqa: E402  (also bypasses billing and turns on usage counts)
from evals.chat.retrieval_eval import USER_ID, load_questions  # noqa: E402
from agents import chat_agent as ca  # noqa: E402
from agents import thread_memory as tm  # noqa: E402
from services import chat_thread_service as cts, chat_turn  # noqa: E402

WINDOW = ca.CONTEXT_TURNS_TO_LLM   # earlier turns the model is shown

# Each turn: text, and for a probe: (id, source turn, keywords a right answer contains, kind)
SCRIPT = [
    ("Hi! I'm preparing for my biology board exam on 14 March. I'm weakest at diagrams, so please keep that in mind.", None),
    ("What is a reflex action?", None),
    ("List the parts of a reflex arc in order.", None),
    ("Which part of the brain controls posture and balance?", None),
    ("I think the medulla controls balance. Is that right?", None),
    ("Then what does the medulla do?", None),
    ("What does auxin do in plants?", None),
    ("What is phototropism? Give me one example.", None),
    ("What example of phototropism did you just give?", ("example-near", 8, [], "detail")),
    ("I study best in the evening, around 8 pm.", None),
    ("Which hormone is released in an emergency?", None),
    ("Which gland makes insulin, and what does it do?", None),
    ("My friend says insulin is made by the thyroid. Is she right?", None),
    ("What did my friend get wrong?", ("friend-near", 13, ["thyroid", "pancreas"], "check")),
    ("Name the types of neurons.", None),
    ("How do the nervous system and the hormones differ?", None),
    ("What is the role of the pituitary gland?", None),
    ("Which deficiency causes goitre?", None),
    ("What is feedback regulation of blood sugar?", None),
    ("Which three parts of the brain should I label in a diagram?", None),
    ("What does the cerebrum do?", None),
    ("Which three parts of the brain did you tell me to label?", ("brain-parts-near", 20, ["fore", "mid", "hind"], "list")),
    ("When is my exam?", ("exam-date", 1, ["14 march"], "fact")),
    ("What time of day did I say I study best?", ("study-time", 10, ["evening", "8"], "fact")),
    ("What did I get wrong earlier about balance?", ("balance-wrong", 5, ["medulla", "cerebellum"], "check")),
    ("What did I say I'm weakest at?", ("weakest", 1, ["diagram"], "fact")),
    ("In the reflex arc order you gave me, what was the first part?", ("arc-first", 3, ["receptor"], "list")),
    ("What was my friend wrong about?", ("friend-far", 13, ["thyroid", "pancreas"], "check")),
    ("What example of phototropism did you give me earlier?", ("example-far", 8, [], "detail")),
    ("Which types of neurons did you list for me?", ("neurons", 15, ["sensory", "motor"], "list")),
    ("Which exam am I preparing for, and when?", ("exam-both", 1, ["biology", "14 march"], "fact")),
    # A second stretch for passing details that a memory of "what matters" may not keep (the model has to recall them)
    ("My study partner Meera got 17 out of 25 in the weekly quiz, and I got 21.", None),
    ("Can you give me a mnemonic for the parts of the reflex arc?", None),
    ("What is the difference between a gland and an organ?", None),
    ("What is the function of the cerebellum again?", None),
    ("What are tropisms in plants?", None),
    ("Which hormone controls growth?", None),
    ("What is a stimulus?", None),
    ("How are nerve impulses transmitted?", None),
    ("What is the function of a synapse?", None),
    ("What are the two scores from the weekly quiz, mine and my study partner's?", ("quiz-scores", 32, ["17", "21"], "fact")),
    ("What mnemonic did you give me for the reflex arc?", ("mnemonic", 33, [], "detail")),
    ("Who is my study partner?", ("partner", 32, ["meera"], "fact")),
]


async def run_turn(graph, thread_id: str, doc_id: str, text: str, n: int) -> dict:
    thread = await cts.get_thread_for_user(thread_id, USER_ID)
    is_first = (thread.get("title") in (None, "New chat")) and not (thread.get("summary") or thread.get("workingContext"))
    user_msg = chat_turn.make_user_message(text)
    timer = Timer(time.time())
    config = {"configurable": {"thread_id": f"chat-{thread_id}", "chat_thread_id": thread_id, "user_id": USER_ID, "doc_id": doc_id},
              "callbacks": [timer]}
    await chat_turn.wait_for_previous_turn(thread_id)
    input_state, _ = await chat_turn.build_input_state(config, thread, user_msg, is_first)
    answer, tools, emitted = [], [], set()
    import json as _json
    async for ev in graph.astream_events(input_state, config=config, version="v2"):
        for frame in chat_turn.events_to_sse(ev, emitted):
            data = _json.loads(frame.removeprefix("data: "))
            if data["type"] == "token":
                answer.append(data["content"])
            elif data["type"] == "tool_call":
                tools.append({"name": data["name"], "args": data.get("args", {})})
    await chat_turn.after_reply(graph, config, thread, user_msg, is_first_turn=is_first, user_text=text,
                                user_id=USER_ID, wait_for_embedding=True)
    after = await cts.get_thread_for_user(thread_id, USER_ID)
    return {"turn": n, "q": text, "answer": "".join(answer).split("<!-- SOURCES")[0].strip(), "tools": tools,
            "first_word_s": timer.first_word, "cost_usd": cost_of(sorted(timer.calls.values(), key=lambda c: c["start"])),
            "memory": tm.render_memory(after.get("memory"))}


def report(path: Path) -> None:
    rows = [json.loads(l) for l in open(path)]
    probes = [r for r in rows if r.get("probe")]
    print(f"{len(rows)} turns, {len(probes)} probes, agent cost ${sum(r['cost_usd'] for r in rows):.3f}\n")
    print(f"{'probe':16s} {'back':>4s} {'in view':>8s} {'in memory':>10s} {'tools':28s} grade")
    for r in probes:
        p = r["probe"]
        print(f"{p['id']:16s} {p['gap']:4d} {('yes' if p['gap'] <= WINDOW else 'no'):>8s} {str(p['in_memory']):>10s} "
              f"{','.join(t['name'] for t in r['tools']) or '-':28s} {r.get('grade', '?')}")
    graded = [r for r in probes if r.get("grade")]
    if graded:
        def acc(sel):
            s = [r for r in graded if sel(r)]
            return f"{sum(r['grade'] == 'C' for r in s)}/{len(s)}" if s else "-"
        print(f"\nright: all {acc(lambda r: True)}; in the last {WINDOW} turns {acc(lambda r: r['probe']['gap'] <= WINDOW)}; "
              f"older {acc(lambda r: r['probe']['gap'] > WINDOW)}")


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="memory_eval.jsonl")
    ap.add_argument("--budget", type=float, default=0.5)
    ap.add_argument("--report")
    args = ap.parse_args()
    if args.report:
        report(HERE / args.report)
        return
    out = HERE / "results" / args.out
    out.parent.mkdir(exist_ok=True)
    out.write_text("")
    doc_id = {q["id"]: q for q in load_questions()}["B03"]["doc_id"]      # the biology chapter
    graph = ca.get_chat_graph()
    await ca.get_user_documents_list(USER_ID)
    thread = await cts.create_thread(USER_ID, document_id=doc_id)
    spent = 0.0
    try:
        for n, (text, probe) in enumerate(SCRIPT, 1):
            if spent >= args.budget:
                print(f"STOP: spend ${spent:.3f} reached the ${args.budget:.2f} budget")
                break
            r = await run_turn(graph, thread["id"], doc_id, text, n)
            spent += r["cost_usd"]
            if probe:
                pid, src, keys, kind = probe
                r["probe"] = {"id": pid, "source_turn": src, "gap": n - src, "kind": kind, "keywords": keys,
                              "in_memory": all(k in r["memory"].lower() for k in keys) if keys else None}
            with open(out, "a") as f:
                f.write(json.dumps(r) + "\n")
            tag = f"PROBE {probe[0]}" if probe else ""
            print(f"[{n:2d}/{len(SCRIPT)}] {tag:22s} tools={[t['name'] for t in r['tools']]} fw={r['first_word_s']} spend ${spent:.3f}", flush=True)
    finally:
        await cts.delete_thread(thread["id"], USER_ID)
        print("Test chat deleted.")
    print(f"DONE. Agent spend ${spent:.3f}. Grade the probes by reading {out.name}, then run --report.")


if __name__ == "__main__":
    asyncio.run(main())
