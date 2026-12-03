"""Does recall find the right chat? Old way (search every message) against the two-stage way (pick chats by
their summary, then search their messages). docs/decisions/0030-recall-routes-through-thread-summaries.md

It builds 12 short study chats for one student, with distinct topics and one specific detail each (a date, a
number, a wrong answer, a list). The chat memory is written by the real memory update, the summaries are
embedded by the real code, and the messages are embedded like production. Then 12 questions about earlier chats
are asked from a 13th chat, once with the old whole-scan recall and once with the two-stage recall.

Nothing is judged by a model: for each question the script records whether the right chat was searched and the
answer the reader model gave, and the answers are graded afterwards by a person (here: Claude, reading each one
against the fact the question is about). The test chats are deleted when it finishes.

  docker cp python/evals/. python-api-1:/app/evals/ && docker cp python/services/. python-api-1:/app/services/
  docker exec -e EVAL_USER_ID=$EVAL_USER_ID -w /app python-api-1 /app/.venv/bin/python -m evals.chat.recall_eval

Cost: about 12 memory updates and 30 small reader calls, a few cents.
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1]))

from psycopg.types.json import Jsonb  # noqa: E402

from agents import chat_agent as ca  # noqa: E402
from agents import thread_memory as tm  # noqa: E402
from evals.chat.retrieval_eval import USER_ID  # noqa: E402
from langchain_core.messages import AIMessage, HumanMessage  # noqa: E402
from services import chat_recall as cr  # noqa: E402

OUT = HERE / "results" / "recall_eval.jsonl"
NS = uuid.UUID("8c1d2e3f-4a5b-4c6d-8e7f-9a0b1c2d3e4f")


def tid(i) -> str:
    return str(uuid.uuid5(NS, f"recall-eval-thread-{i}"))


# (title, [(student, assistant), ...]) from the oldest chat to the newest. Each chat has one specific detail.
CHATS = [
    ("Reflex arc and the spinal cord", [
        ("What is a reflex arc?", "A reflex arc is the pathway of a quick automatic response. The signal goes from a receptor along a sensory neuron to the spinal cord, then back along a motor neuron to a muscle or gland."),
        ("Why does my hand pull back before I feel the pain?", "The spinal cord handles the response without waiting for the brain, so the muscle acts first and the brain is told afterwards."),
        ("My biology test is on 14 January. Can you list the parts of the arc for me?", "Good luck on 14 January. The five parts are: receptor, sensory neuron, relay neuron in the spinal cord, motor neuron, and effector (the muscle or gland)."),
    ]),
    ("Ohm's law practice", [
        ("State Ohm's law.", "Ohm's law says the current through a conductor is proportional to the voltage across it: V = I x R."),
        ("A 12 V battery is connected across a 4 ohm resistor. What is the current?", "Rearrange V = IR to I = V / R. So I = 12 / 4 = 3 amperes."),
        ("I calculated 48 amperes. Is that right?", "No, that is not right. You multiplied 12 by 4 instead of dividing. The current is 12 divided by 4, which is 3 amperes."),
    ]),
    ("Unification of Germany", [
        ("Who led the unification of Germany?", "Otto von Bismarck, the Prussian chancellor, led it, with the support of King Wilhelm I."),
        ("Which wars did Prussia fight to unify Germany?", "Three wars: against Denmark in 1864, against Austria in 1866, and against France in 1870 to 1871."),
        ("When was the German Empire proclaimed?", "On 18 January 1871 in the Hall of Mirrors at Versailles, with Wilhelm I as emperor."),
    ]),
    ("Factors that change reaction rate", [
        ("What affects the rate of a chemical reaction?", "Four main things: concentration of reactants, temperature, surface area of solids, and the presence of a catalyst."),
        ("What does a catalyst do?", "A catalyst provides an alternative path with lower activation energy, so more collisions succeed, and it is not used up."),
        ("My chemistry practical is on Friday and I will use magnesium ribbon with dilute acid. What should I watch for?", "Watch the bubbling of hydrogen gas and time how long the ribbon takes to disappear. Warmer or more concentrated acid will speed it up."),
    ]),
    ("Solving quadratic equations", [
        ("Solve x squared minus 5x plus 6 equals 0.", "Factorise it as (x - 2)(x - 3) = 0, so x = 2 or x = 3."),
        ("What is the discriminant?", "The discriminant is b squared minus 4ac. It tells you how many real roots there are."),
        ("I always forget the quadratic formula.", "The formula is x = (-b plus or minus the square root of (b squared minus 4ac)) divided by 2a."),
    ]),
    ("Inflation and the RBI", [
        ("What causes inflation?", "Three common causes: demand-pull (too much demand), cost-push (rising costs of production) and growth in the money supply."),
        ("What is the difference between CPI and WPI?", "CPI measures the prices consumers pay for a basket of goods; WPI measures prices at the wholesale level."),
        ("Which one does the RBI target?", "The RBI uses CPI inflation for its target, set at 4 percent with a tolerance band of 2 percentage points either side."),
    ]),
    ("Photosynthesis in the leaf", [
        ("What is the equation for photosynthesis?", "Carbon dioxide plus water, in the presence of light and chlorophyll, gives glucose and oxygen: 6CO2 + 6H2O -> C6H12O6 + 6O2."),
        ("Where in the cell does it happen?", "In the chloroplasts: the light reactions happen on the thylakoid membranes and the sugar-making cycle happens in the stroma."),
        ("Why are leaves green?", "Chlorophyll absorbs red and blue light and reflects green light, which is why leaves look green."),
    ]),
    ("Mitosis and meiosis", [
        ("What is the difference between mitosis and meiosis?", "Mitosis makes two identical body cells; meiosis makes four cells with half the chromosomes, used for gametes."),
        ("How many chromosomes does a human gamete have?", "A human gamete has 23 chromosomes, half of the 46 in a body cell."),
        ("I mix up prophase and metaphase.", "In prophase the chromosomes condense and the spindle forms; in metaphase they line up along the middle of the cell."),
    ]),
    ("Newton's laws of motion", [
        ("State Newton's first law.", "An object stays at rest or keeps moving at constant velocity unless a net force acts on it."),
        ("A 5 kg object accelerates at 2 metres per second squared. What is the force?", "Use F = m x a: 5 x 2 = 10 newtons."),
        ("Give a real-life example of the third law.", "A swimmer pushes the water backwards and the water pushes the swimmer forwards with an equal and opposite force."),
    ]),
    ("Causes of the French Revolution", [
        ("What caused the French Revolution?", "Three main causes: unequal taxation of the three estates, a financial crisis after costly wars, and new ideas from the Enlightenment."),
        ("When was the Bastille stormed?", "The Bastille was stormed on 14 July 1789."),
        ("Who was the finance minister at the time?", "Jacques Necker was the finance minister who tried to fix the crisis."),
    ]),
    ("Ionic and covalent bonds", [
        ("What is the difference between ionic and covalent bonds?", "Ionic bonds transfer electrons, as in sodium chloride. Covalent bonds share electrons, as in water."),
        ("Why does carbon form four bonds?", "Carbon has four valence electrons, so it shares four pairs to complete its outer shell."),
        ("Is water ionic or covalent?", "Water is covalent: oxygen shares electrons with two hydrogen atoms."),
    ]),
    ("Supply and demand", [
        ("What is the law of demand?", "When the price of a good rises, the quantity demanded falls, if other things stay the same."),
        ("What is market equilibrium?", "The price where the quantity supplied equals the quantity demanded."),
        ("What happens with a price ceiling below equilibrium?", "Demand exceeds supply, so there is a shortage."),
    ]),
]

# (question, gold chat index or None, fact a correct answer must contain)
QUESTIONS = [
    ("Which chat did we talk about the Bastille in, and what was the date?", 9, "14 July 1789"),
    ("When did I say my biology test is?", 0, "14 January"),
    ("What did I get wrong when I calculated the current in the battery problem?", 1, "48 / multiplied instead of divided"),
    ("What were the three wars you listed for the German unification?", 2, "Denmark, Austria, France"),
    ("What inflation target did you mention for the RBI?", 5, "4 percent, 2 point band, CPI"),
    ("What did we discuss about chloroplasts?", 6, "thylakoid / stroma"),
    ("How many chromosomes did you say a human gamete has?", 7, "23"),
    ("What force did we find for the 5 kg object?", 8, "10 newtons"),
    ("What did I say I would use in my chemistry practical on Friday?", 3, "magnesium ribbon with dilute acid"),
    ("What was the formula I kept forgetting for quadratics?", 4, "the quadratic formula"),
    ("In which chat did we cover covalent bonds and water?", 10, "Ionic and covalent bonds"),
    ("What did I ask you about black holes?", None, "NOT_FOUND (never discussed)"),
]


async def build(cur, days_back: int = 14) -> str:
    """Create the 12 chats plus the current chat. Returns the current chat's id."""
    now = datetime.utcnow()
    for i, (title, turns) in enumerate(CHATS):
        start = now - timedelta(days=days_back - i)
        msgs, rows = [], []
        for j, (q, a) in enumerate(turns):
            h = HumanMessage(content=q, id=str(uuid.uuid4()))
            ai = AIMessage(content=a, id=str(uuid.uuid4()))
            msgs += [h, ai]
            rows += [(h.id, "user", q, start + timedelta(minutes=10 * j)),
                     (ai.id, "assistant", a, start + timedelta(minutes=10 * j + 1))]
        mem, _, err = await tm.update_memory(ca.summarization_llm, tm.empty_memory(), tm.pending_turns(msgs, None))
        if err:
            raise RuntimeError(f"memory update failed for {title}: {err}")
        cur.execute('INSERT INTO "ChatThread" (id, "userId", title, memory, summary, "lastMessageAt", "createdAt", "updatedAt") '
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,now())",
                    (tid(i), USER_ID, title, Jsonb(mem), mem.get("narrative"), rows[-1][3], start))
        for mid, role, content, at in rows:
            cur.execute('INSERT INTO "ChatMessage" (id, "threadId", role, content, "createdAt") VALUES (%s,%s,%s,%s,%s)',
                        (mid, tid(i), role, content, at))
        cr.embed_messages_sync([{"id": mid, "role": role, "content": content} for mid, role, content, _ in rows])
        cr.embed_threads_sync([{"id": tid(i), "title": title, "memory": mem, "summary": mem.get("narrative")}])
        print(f"  built chat {i:2d}: {title}", flush=True)
    cur_id = tid("current")
    cur.execute('INSERT INTO "ChatThread" (id, "userId", title, "lastMessageAt", "createdAt", "updatedAt") VALUES (%s,%s,%s,now(),now(),now())',
                (cur_id, USER_ID, "Planning my study week"))
    for k, (role, text) in enumerate([("user", "I want to study three hours every day this week."),
                                      ("assistant", "Three hours a day is a good target. Split it into focused 45 minute blocks with short breaks.")]):
        mid = str(uuid.uuid4())
        cur.execute('INSERT INTO "ChatMessage" (id, "threadId", role, content, "createdAt") VALUES (%s,%s,%s,%s,now())', (mid, cur_id, role, text))
        cr.embed_messages_sync([{"id": mid, "role": role, "content": text}])
    return cur_id


def cleanup(cur) -> None:
    ids = [tid(i) for i in range(len(CHATS))] + [tid("current")]
    cur.execute('DELETE FROM "ChatThread" WHERE id = ANY(%s)', (ids,))     # messages go with them (cascade)


AGENT_QUESTIONS = [
    "When did I say my biology test is?",
    "What did I get wrong when I calculated the current in the battery problem?",
    "What inflation target did you mention for the RBI?",
    "Which chat did we talk about the Bastille in?",
    "What was the formula I kept forgetting for quadratics?",
    "How many chromosomes did you say a human gamete has?",
]


def with_old_memory_rule() -> None:
    """Swap the prompt's memory rule back to the wording before ADR 0030, for the comparison."""
    before = json.load(open(HERE / "data" / "recall_rule7_before.json"))
    start = ca.AGENT_PROMPT_STATIC.index("7. MEMORY: THREAD MEMORY (when present)")
    end = ca.AGENT_PROMPT_STATIC.index("8. Earlier assistant messages end with a line")
    ca.AGENT_PROMPT_STATIC = ca.AGENT_PROMPT_STATIC[:start] + before + ca.AGENT_PROMPT_STATIC[end:]


async def agent_check(current: str) -> None:
    """The same questions asked of the whole chat agent, so the model chooses the tool and its arguments:
    first with the memory rule as it was, then with the rule as it is now."""
    from evals.chat.agent_eval import ask
    graph = ca.get_chat_graph()
    new_static = ca.AGENT_PROMPT_STATIC
    with open(OUT, "a") as f:
        for label in ("old rule", "new rule"):
            ca.AGENT_PROMPT_STATIC = new_static
            if label == "old rule":
                with_old_memory_rule()
            print(f"\nThrough the chat agent, {label} (the model picks the tool):")
            for q in AGENT_QUESTIONS:
                r = await ask(graph, f"recall-agent-{uuid.uuid4().hex[:8]}", None, q, chat_thread_id=current)
                tools = [(t["name"], t.get("input", "")[:150]) for t in r["tools"]]
                print(f"  Q: {q}\n     tools: {[t[0] for t in tools]}\n     A: {r['answer'][:230]}", flush=True)
                f.write(json.dumps({"prompt": label, "agent_question": q, "tools": tools, "answer": r["answer"],
                                    "first_word_s": r["first_word_s"], "total_s": r["total_s"]}) + "\n")
    ca.AGENT_PROMPT_STATIC = new_static


async def main() -> None:
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text("")
    with cr._connect() as conn:
        cur = conn.cursor()
        cleanup(cur)
        try:
            print("Building the test chats (real memory update, real embeddings):")
            current = await build(cur)
            print(f"\n{'#':>2} {'gold':>4} {'old: chat searched':>19} {'new: chat searched':>19}  threads  question")
            for n, (q, gold, fact) in enumerate(QUESTIONS, 1):
                rec = {"n": n, "question": q, "gold_chat": gold, "gold_title": CHATS[gold][0] if gold is not None else None, "fact": fact}
                for label, scope in (("old", "all_chats"), ("new", "auto")):
                    t0 = time.time()
                    res = await cr.recall(ca.summarization_llm, user_id=USER_ID, question=q,
                                          current_thread_id=current, scope=scope, current_title="Planning my study week")
                    searched = res.get("threads") or None
                    hit_threads = {g["thread_id"] for g in res["hits"]}
                    rec[label] = {"answer": res["answer"], "found": res["found"], "seconds": round(time.time() - t0, 2),
                                  "chats_searched": len(searched) if searched else "all",
                                  "gold_in_hits": gold is not None and tid(gold) in hit_threads,
                                  "gold_selected": (tid(gold) in searched) if (searched and gold is not None) else None}
                o, w = rec["old"], rec["new"]
                print(f"{n:2d} {str(gold):>4} {str(o['gold_in_hits']):>19} {str(w['gold_in_hits']):>19}  {str(w['chats_searched']):>7}  {q[:60]}", flush=True)
                with open(OUT, "a") as f:
                    f.write(json.dumps(rec) + "\n")
            if "--agent" in sys.argv:
                await agent_check(current)
        finally:
            cleanup(cur)
            print("\nTest chats deleted.")


if __name__ == "__main__":
    asyncio.run(main())
