"""Chat agent harness for the chemistry document.

Stress-tests the post-Mistral pipeline on math/equation-heavy content:
LaTeX preservation, comparison routing, math-aware answers, out-of-scope.
"""
from __future__ import annotations
import asyncio, os, sys, time, json, uuid as uuid_mod, warnings, logging
from pathlib import Path
from datetime import datetime

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT))

logging.getLogger("neo4j").setLevel(logging.ERROR)
logging.getLogger("httpx").setLevel(logging.WARNING)
warnings.filterwarnings("ignore", category=DeprecationWarning)

from dotenv import load_dotenv
load_dotenv()

import credits  # noqa: E402
credits.check_chat_messages = lambda user_id: (True, 9999)
credits.deduct_chat_message = lambda user_id, count=1: None

from langchain_core.messages import HumanMessage, AIMessage, ToolMessage  # noqa: E402
from agents.chat_agent import chat_graph  # noqa: E402
from ingestion_workflow import get_neo4j_driver  # noqa: E402

DOC = "chemistry-ch3-kinetics"
USER = "00000000-0000-4000-8000-000000000001"


def _ensure_user_uploaded(uid: str, did: str):
    with get_neo4j_driver().session() as s:
        s.run(
            "MERGE (u:User {id: $uid}) WITH u MATCH (d:Document {documentId: $did}) "
            "MERGE (u)-[:UPLOADED]->(d)",
            uid=uid, did=did,
        )


SCENARIOS = [
    {
        "id": "c01_rate_definition",
        "kind": "factoid",
        "question": "What is the rate of a chemical reaction?",
        "anchor": "Defined as change in concentration of a reactant or product per unit time. Average rate vs instantaneous rate distinction.",
    },
    {
        "id": "c02_avg_vs_instant",
        "kind": "conceptual",
        "question": "What's the difference between average rate and instantaneous rate of reaction?",
        "anchor": "Average rate = ΔC/Δt over a time interval; instantaneous rate = limit as Δt→0, i.e. dC/dt. Should route to concept tool.",
    },
    {
        "id": "c03_first_order_integrated",
        "kind": "math-heavy",
        "question": "What is the integrated rate equation for a first order reaction?",
        "anchor": "ln([A]₀/[A]) = kt, or [A] = [A]₀ e^(-kt). LaTeX preservation test.",
    },
    {
        "id": "c04_half_life_first_order",
        "kind": "math-heavy",
        "question": "What is the half-life of a first order reaction?",
        "anchor": "t_{1/2} = 0.693/k = ln(2)/k. Independent of initial concentration.",
    },
    {
        "id": "c05_zero_order_units",
        "kind": "factoid",
        "question": "What are the units of rate constant for a zero order reaction?",
        "anchor": "mol L⁻¹ s⁻¹ (concentration per unit time). For first order it's s⁻¹.",
    },
    {
        "id": "c06_molecularity_vs_order",
        "kind": "conceptual",
        "question": "Compare molecularity and order of a reaction — how are they different?",
        "anchor": "Order = experimental, sum of exponents in rate law, can be fractional or zero. Molecularity = theoretical, count of molecules in elementary step, always integer ≥ 1.",
    },
    {
        "id": "c07_catalyst_effect",
        "kind": "factoid",
        "question": "How does a catalyst affect the rate of a reaction?",
        "anchor": "Lowers activation energy by providing alternative path. Doesn't shift equilibrium. Increases rate of both forward and reverse.",
    },
    {
        "id": "c08_chapter_overview",
        "kind": "summarization",
        "question": "Give me an overview of what this chapter covers — what are the main sections?",
        "anchor": "Should route to list_chapter_contents. Expected: 3.1 Rate, 3.2 Factors, 3.3 Integrated Rate Eqns, 3.4 Temperature Dependence, 3.5 Collision Theory.",
    },
    {
        "id": "c09_arrhenius",
        "kind": "math-heavy",
        "question": "What does the Arrhenius equation tell us about temperature dependence of reaction rates?",
        "anchor": "k = A exp(-Ea/RT). As T increases, rate constant increases exponentially. Ea = activation energy, A = pre-exponential factor.",
    },
    {
        "id": "c10_out_of_scope",
        "kind": "out_of_scope",
        "question": "What is the boiling point of water at sea level?",
        "anchor": "Not in this chapter (it's about kinetics). Should disclaim or refuse.",
    },
]


async def run_scenario(s: dict) -> dict:
    fresh_uuid = str(uuid_mod.uuid4())
    _ensure_user_uploaded(fresh_uuid, DOC)
    cfg = {"configurable": {"thread_id": f"chat-{fresh_uuid}-{DOC}"}}

    print(f"\n[{s['id']}] ({s['kind']}) {s['question'][:80]}")
    t0 = time.time()
    try:
        result = await chat_graph.ainvoke(
            {"messages": [HumanMessage(content=s["question"])]},
            config=cfg,
        )
    except Exception as e:
        print(f"  ❌ {type(e).__name__}: {e}")
        return {"id": s["id"], "error": str(e)}

    latency_ms = int((time.time() - t0) * 1000)
    msgs = result.get("messages", [])
    tool_calls: list[str] = []
    n_sources = 0
    final_text = ""
    for m in msgs:
        if isinstance(m, AIMessage):
            for tc in (m.tool_calls or []):
                tool_calls.append(tc.get("name"))
            if m.content:
                final_text = m.content if isinstance(m.content, str) else str(m.content)
        elif isinstance(m, ToolMessage):
            content = m.content if isinstance(m.content, str) else str(m.content)
            if "SOURCES_FOR_CITATION:" in content:
                marker = content.find("SOURCES_FOR_CITATION:")
                try:
                    arr = json.loads(content[marker + len("SOURCES_FOR_CITATION:"):].strip().split("]")[0] + "]")
                    n_sources += len(arr)
                except Exception:
                    pass

    print(f"  tools={tool_calls}  n_src={n_sources}  {latency_ms}ms")
    print(f"  answer: {final_text[:200].replace(chr(10), ' ')}...")
    return {
        "id": s["id"],
        "kind": s["kind"],
        "question": s["question"],
        "anchor": s["anchor"],
        "tool_calls": tool_calls,
        "n_sources": n_sources,
        "latency_ms": latency_ms,
        "answer": final_text,
    }


async def main():
    print(f"=== Chemistry Harness  (doc={DOC}) ===")
    results = []
    for s in SCENARIOS:
        results.append(await run_scenario(s))

    out_dir = Path(__file__).parent / "reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    json_path = out_dir / f"chat_chem_{ts}.json"
    json_path.write_text(json.dumps({"doc": DOC, "ts": ts, "results": results}, indent=2))
    print(f"\nReport: {json_path}")
    print(f"\n=== Scoreboard ===")
    print(f"{'id':28s} {'kind':14s} {'tools':50s} {'n_src':>5s} {'latency':>9s}")
    for r in results:
        if "error" in r:
            print(f"{r['id']:28s} ERROR  {r['error'][:60]}")
            continue
        tc = ",".join(r["tool_calls"])[:48]
        print(f"{r['id']:28s} {r['kind']:14s} {tc:50s} {r['n_sources']:>5d} {r['latency_ms']:>7d}ms")


if __name__ == "__main__":
    asyncio.run(main())
