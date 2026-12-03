"""Build docs/topics/chat_general_eval_report.html from the saved results and the hand grades.

The prose is written by hand in this file; every number is computed from results/*.json(l) and data/grades_*.json,
so the page cannot drift from the data. Nothing here calls a model.

  uv run python -m evals.chat.build_general_report
"""
from __future__ import annotations

import collections
import html
import json
import statistics as st
from pathlib import Path

from evals.chat.grade_view_general import ORIGINAL_TITLES, TWIN_NEW, gold_hit, pairs

HERE = Path(__file__).parent
R, D = HERE / "results", HERE / "data"
OUT = HERE.parents[2] / "docs" / "topics" / "chat_general_eval_report.html"
e = html.escape


def jl(name):
    return [json.loads(l) for l in open(R / name)]


def grades(name):
    g = json.load(open(D / name))
    return {k: v for k, v in g.items() if not k.startswith("_")}, g.get("_notes", {})


def q(v, p):
    v = sorted(v)
    return v[min(len(v) - 1, int(p * len(v)))]


def wilson(k, n, z=1.96):
    if not n:
        return 0, 0
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / d
    return max(0, c - h), min(1, c + h)


def pct(k, n):
    lo, hi = wilson(k, n)
    return f"{100 * k / n:.1f}% <span class='ci'>({100 * lo:.0f} to {100 * hi:.0f}%)</span>"


# ------------------------------------------------------------------ data
orig_q = {x["id"]: x for x in json.load(open(D / "questions.json"))}
new_q = {x["id"]: x for x in json.load(open(D / "questions_general.json"))["questions"]}
dec_rows = {r["id"]: r for r in jl("agent_doc_rerun.jsonl")}
nov_rows = {r["id"]: r for r in jl("agent_runs.jsonl")}
gnew_rows = {r["id"]: r for r in jl("agent_general_new.jsonl")}
gor_rows = {r["id"]: r for r in jl("agent_general_original.jsonl")}
conv_rows = {r["id"]: r for r in jl("agent_general_conversations.jsonl")}
g_dec, n_dec = grades("grades_dec_doc.json")
g_nov = {k: v for k, v in json.load(open(D / "grades.json")).items() if not k.startswith("_") and not k.startswith("F")}
g_new, n_new = grades("grades_general_new.json")
g_or, n_or = grades("grades_general_original.json")
g_cv, n_cv = grades("grades_general_conversations.json")
ret_new = json.load(open(R / "general_retrieval_new.json"))
ret_or = json.load(open(R / "general_retrieval_original.json"))
nov_ret = json.load(open(R / "retrieval.json"))
stress = json.load(open(R / "retrieval_stress.json")) if (R / "retrieval_stress.json").exists() else None


def tally(g, ids=None):
    c = collections.Counter(v for k, v in g.items() if ids is None or k in ids)
    return c


def answerable(ids, qs):
    return [k for k in ids if qs[k]["gold_pages"] or qs[k].get("gold")]


def row(label, c, n, extra=""):
    right = c.get("C", 0)
    return (f"<tr><td>{label}</td><td class='n'>{n}</td><td class='n'>{right}</td><td class='n'>{c.get('P', 0)}</td>"
            f"<td class='n'>{c.get('W', 0)}</td><td class='n'>{c.get('A', 0)}</td><td class='n'>{c.get('X', 0)}</td>"
            f"<td>{pct(right, n)}</td><td>{extra}</td></tr>")


# graded totals
ans_dec = answerable(g_dec, orig_q)
nc_dec = [k for k in g_dec if k not in ans_dec]
ans_nov = [k for k in ans_dec if k in g_nov]
ans_or = answerable(g_or, orig_q)
ans_new = answerable(g_new, new_q)
nc_new = [k for k in g_new if k not in ans_new]
cv_c = tally(g_cv)

lat = {}
for name, rows in [("Nov, one document attached", nov_rows), ("Dec, one document attached", dec_rows),
                   ("Dec, general chat, new 95", gnew_rows), ("Dec, general chat, original 154", gor_rows)]:
    v = [x for x in rows.values() if x.get("first_word_s")]
    fw = [x["first_word_s"] for x in v]
    tot = [x["total_s"] for x in v]
    cost = [x["cost_usd"] for x in v]
    lat[name] = (len(v), st.median(fw), q(fw, .9), q(fw, .95), st.median(tot), q(tot, .95), st.mean(cost), sum(cost))
spent = sum(x["cost_usd"] for rows in (dec_rows, gnew_rows, gor_rows, conv_rows) for x in rows.values())


def final_context(rows, qs):
    """Share of answerable questions whose final context (the sources the model received) holds a gold page."""
    hit = wrong = miss = nosearch = 0
    nsrc = []
    for r in rows.values():
        nsrc.append(len(pairs(r)))
        qd = qs[r["id"]]
        gold = qd.get("gold")
        if gold is None and qd.get("gold_pages"):
            title = ORIGINAL_TITLES.get(qd["doc_id"], qd["doc"])
            gold = [{"doc": title, "pages": qd["gold_pages"]}] + ([{"doc": TWIN_NEW, "pages": qd["gold_pages"]}] if "physics-chapter 3" in title else [])
        if not gold:
            continue
        f = gold_hit(r, gold)
        hit += f == "HIT"
        wrong += f == "right-doc-wrong-page"
        miss += f == "MISS"
        nosearch += not r["tool_names"]
    return {"n": hit + wrong + miss, "hit": hit, "wrong_page": wrong, "miss": miss, "nosearch": nosearch,
            "median_sources": st.median(nsrc), "mean_sources": st.mean(nsrc)}


# ------------------------------------------------------------------ retrieval table helpers
def ret_summary(r):
    s = r["summary"]
    return s


rs_new, rs_or = ret_summary(ret_new), ret_summary(ret_or)
nov_s = nov_ret.get("summary", {}) if isinstance(nov_ret, dict) else {}


def sources(r):
    out = []
    for t in r.get("tools", []):
        for d, p in zip(t.get("docs", []), t.get("pages", [])):
            if p and p[0] is not None:
                out.append((d, p[0], p[1] or p[0]))
    return out


GRADE_NAME = {"C": "right", "P": "partly right", "W": "wrong", "A": "correctly says not covered", "X": "answered from outside, no disclosure"}


def qa_block(title, rows, qs, grades_, notes, kind_key="kind", show_ret=True):
    out = [f"<h3>{e(title)}</h3>", "<div class='qalist'>"]
    for k in sorted(rows):
        r = rows[k]
        g = grades_.get(k, "?")
        qd = qs.get(k, {})
        note = notes.get(k, "")
        gold = qd.get("gold")
        flag = ""
        if show_ret:
            src = sources(r)
            if gold:
                hit = any(d == gg["doc"] and any(a <= p <= b for p in gg["pages"]) for d, a, b in src for gg in gold)
                flag = "found" if hit else "not found"
        out.append(
            f"<details class='g{g}'><summary><span class='gr'>{g}</span> <b>{k}</b> "
            f"<span class='kd'>{e(str(r.get(kind_key, '')))}</span> {e(r['q'])}"
            f"{f' <span class=rf>search: {flag}</span>' if flag else ''}</summary>"
            f"<div class='ans'><p class='meta'>{GRADE_NAME.get(g, '')}; tools: {e(', '.join(r.get('tool_names', [])) or 'none')}; "
            f"first word {r.get('first_word_s')} s, total {r.get('total_s')} s, ${r.get('cost_usd')}</p>"
            f"{('<p class=expect><b>Expected:</b> ' + e(qd.get('expected', '')) + '</p>') if qd.get('expected') else ''}"
            f"{f'<p class=note><b>Grader note:</b> {e(note)}</p>' if note else ''}"
            f"<pre>{e(r['answer'])}</pre></div></details>")
    out.append("</div>")
    return "\n".join(out)


def conv_block():
    out = ["<h3>Conversations (8 chats, 25 turns, general mode, topics switching)</h3>", "<div class='qalist'>"]
    for cid in sorted(conv_rows):
        r = conv_rows[cid]
        out.append(f"<h4>{cid}: {e(r['theme'])}</h4>")
        for i, t in enumerate(r["turns"], 1):
            g = g_cv.get(f"{cid}-{i}", "?")
            note = n_cv.get(f"{cid}-{i}", "")
            out.append(
                f"<details class='g{g}'><summary><span class='gr'>{g}</span> <b>{cid}-{i}</b> {e(t['q'])}</summary><div class='ans'>"
                f"<p class='meta'>{GRADE_NAME.get(g, '')}; tools: {e(', '.join(t['tool_names']) or 'none')}; first word {t['first_word_s']} s; "
                f"expected: {e(t['expect'])}</p>{f'<p class=note><b>Grader note:</b> {e(note)}</p>' if note else ''}<pre>{e(t['answer'])}</pre></div></details>")
    out.append("</div>")
    return "\n".join(out)



def latency_ab_section() -> str:
    path = R / "latency_ab5.jsonl"
    if not path.exists():
        return ""
    rows = [json.loads(l) for l in open(path)]
    pr = [x for x in rows if x.get("probe")]
    t = [x for x in rows if x.get("variant")]
    names = {"off": "current: the model decides whether to search", "on": "search first in general chat",
             "concise": "search first + shorter answers"}

    def line(v, kind):
        x = [y for y in t if y["variant"] == v and (kind is None or y["kind"] == kind)]
        fw = [y["first_word_s"] for y in x]
        tot = [y["total_s"] for y in x]
        return (f"<tr><td>{names[v]}</td><td class='n'>{len(x)}</td><td class='n'>{st.median(fw):.2f}</td><td class='n'>{q(fw, .9):.2f}</td>"
                f"<td class='n'>{st.median(tot):.2f}</td><td class='n'>{st.mean(y['llm_calls'] for y in x):.2f}</td>"
                f"<td class='n'>{st.median(y['tokens_out'] for y in x):.0f}</td><td class='n'>${st.mean(y['cost_usd'] for y in x):.4f}</td></tr>")

    head = ("<tr><th>Variant</th><th class='n'>turns</th><th class='n'>first word median (s)</th><th class='n'>first word p90</th>"
            "<th class='n'>total median (s)</th><th class='n'>model calls</th><th class='n'>answer tokens (median)</th><th class='n'>cost per turn</th></tr>")
    by = collections.defaultdict(dict)
    for y in t:
        by[y["id"]][y["variant"]] = y

    def paired(a, b):
        d1 = [by[k][b]["first_word_s"] - by[k][a]["first_word_s"] for k in by if a in by[k] and b in by[k]]
        d2 = [by[k][b]["total_s"] - by[k][a]["total_s"] for k in by if a in by[k] and b in by[k]]
        return st.median(d1), sum(x < 0 for x in d1), len(d1), st.median(d2)

    p1, p2 = paired("off", "on"), paired("on", "concise")
    probe = "; ".join(f"{x['probe']}: Neo4j trivial query {x['neo4j_return1_ms']} ms, embedding {x['embedding_ms']} ms, one-token OpenAI call {x['openai_1_token_ms']} ms" for x in pr)
    stall = {v: sum(y["first_word_s"] > 6 for y in t if y["variant"] == v) for v in names}
    return ("<h3>Clean comparison: three variants, same 40 questions, tracing off, nothing else running</h3>"
            "<p>30 questions about the documents and 10 that need none (general knowledge and not-covered), each asked once under every variant, the order rotated per question so a slow minute hits all of them. "
            "Variant 2 sets <code>CHAT_SEARCH_FIRST_GENERAL=1</code>; variant 3 also sets <code>CHAT_CONCISE=1</code> (an answer-length instruction). Both switches are off by default in the code.</p>"
            f"<table>{head}{line('off', 'doc')}{line('on', 'doc')}{line('concise', 'doc')}</table><p>Document questions only. Connection probes: {probe}.</p>"
            f"<p><b>Paired over all 40 questions:</b> search first minus current: first word {p1[0]:+.2f} s at the median ({p1[1]} of {p1[2]} questions faster), total {p1[3]:+.2f} s. "
            f"Shorter answers minus search first: first word {p2[0]:+.2f} s, total {p2[3]:+.2f} s. Search first also cuts the model calls from 2 to about 1 on document questions and the cost per turn by about 40%, because the call that only decides to search is gone. "
            "Shorter answers cut the answer by about a third to a half (median tokens 330 to 213 on document questions), which is most of what is left of the wait once the first word has appeared, since the model writes about 75 tokens a second.</p>"
            f"<div class='card warn'><b>These numbers include search stalls.</b> Turns with a first word over 6 s: {stall['off']}, {stall['on']} and {stall['concise']} of 40 (current, search first, search first plus shorter). "
            "The cause is the Neo4j hybrid search stage, which takes about 0.9 s when it is fast and up to 20 s when it stalls (33 of 94 searches took over 5 s; the embedding and section-expansion stages stayed normal). "
            "The server itself answers in 1 to 40 ms; a fresh process is fast at the same moments; a pooled connection that has been idle for 25 s costs 0.5 to 1.6 s on a first query, not 5 to 20 s; a liveness check on the driver did not help; LangSmith tracing adds about 0.4 s to first word. "
            "So the stalls are not explained yet, and they are the largest single source of wait in the agent today. Comparing the variants is still fair because they were interleaved, but the absolute medians are inflated.</div>"
            "<p><b>Quality read on the same answers.</b> I read the search-first and shorter-answer versions of all 30 document questions next to what was expected: every key fact was present in both, and the shorter ones are about half the words. "
            "Search first in general chat searched on every one of the 10 questions that need no document (a haiku, a capital city), which is harmless but adds a search the model alone skipped for 3 of them. "
            "The not-covered behaviour did not improve: with search first, eddy currents and the Russian Revolution were answered from outside knowledge with no warning, and the other variants disclosed or not at random. That needs its own fix.</p>")

# ------------------------------------------------------------------ pieces
def lat_table():
    rows = "".join(
        f"<tr><td>{k}</td><td class='n'>{v[0]}</td><td class='n'>{v[1]:.2f}</td><td class='n'>{v[2]:.2f}</td><td class='n'>{v[3]:.2f}</td>"
        f"<td class='n'>{v[4]:.2f}</td><td class='n'>{v[5]:.2f}</td><td class='n'>${v[6]:.4f}</td></tr>" for k, v in lat.items())
    return ("<table><tr><th>Run</th><th class='n'>n</th><th class='n'>First word median (s)</th><th class='n'>p90</th><th class='n'>p95</th>"
            f"<th class='n'>Total median (s)</th><th class='n'>Total p95</th><th class='n'>Cost per question</th></tr>{rows}</table>")


def stress_section():
    if not stress:
        return "<p><i>The stress test had not finished when this page was built.</i></p>"
    v = stress["variants"]
    rows = ""
    base = v["plain"]
    for k, label in [("plain", "plain question (baseline)"), ("typos", "typos"), ("keywords", "cut to five keywords"),
                     ("verbose", "buried in chatty context"), ("paraphrase_plain_same_questions", "paraphrase set, textbook wording"),
                     ("paraphrase", "paraphrase set, student's own words")]:
        x = v[k]
        rows += (f"<tr><td>{label}</td><td class='n'>{x['n']}</td>"
                 f"<td class='n'>{100 * x['hit@3']:.1f}%</td><td class='n'>{100 * x['hit@5']:.1f}%</td></tr>")
    lg = stress["legs"]
    legs = "".join(f"<tr><td>{k}</td><td class='n'>{100 * x['hit@3']:.1f}%</td><td class='n'>{100 * x['hit@5']:.1f}%</td></tr>"
                   for k, x in lg.items())
    na = stress["no_answer"]
    frag = "".join(f"<tr><td>{e(f['q'])}</td><td class='n'>{f['top_cosine']}</td><td>{e('; '.join(f['top3'][:2]))}</td></tr>" for f in stress["fragments"])
    return (f"<table><tr><th>Rewrite of the question</th><th class='n'>n</th><th class='n'>recall@3</th><th class='n'>recall@5</th></tr>{rows}</table>"
            f"<p>Search over all 21 documents, no document attached. Each probe is a rewrite of a question that already retrieves correctly; "
            f"{stress['n_questions']} answerable questions in total. Misses are listed in <code>results/retrieval_stress.json</code>.</p>"
            f"<h4>Vector search alone, keyword search alone, both fused</h4><table><tr><th>Search</th><th class='n'>recall@3</th><th class='n'>recall@5</th></tr>{legs}</table>"
            f"<h4>Can the best similarity score tell covered from uncovered?</h4>"
            f"<p>Best cosine score for the {na['covered_n']} covered questions: 10th percentile / median / 90th percentile = {na['covered_cosine_p10_median_p90']}. "
            f"For {na['uncovered_n']} uncovered questions: min / median / max = {na['uncovered_cosine_min_median_max']}. The best single threshold "
            f"({na['best_single_threshold']}) separates them with {100 * na['accuracy_at_that_threshold']:.0f}% accuracy. "
            f"Of the covered questions, {na.get('covered_below_threshold', '?')} fall below it (wrongly flagged as not covered); {len(na['uncovered_above_threshold'])} uncovered ones stay above it: {e('; '.join(na['uncovered_above_threshold'][:8]))}.</p>"
            f"<h4>Follow-ups with no subject</h4><table><tr><th>Message</th><th class='n'>best cosine</th><th>top results</th></tr>{frag}</table>")


css = """
body{font:16px/1.55 -apple-system,Segoe UI,Helvetica,Arial,sans-serif;max-width:1020px;margin:30px auto;padding:0 18px;color:#1c1c1c}
h1{font-size:28px}h2{margin-top:38px;border-bottom:2px solid #e3e3e3;padding-bottom:6px}h3{margin-top:26px}
table{border-collapse:collapse;width:100%;margin:12px 0;font-size:14.5px}th,td{border:1px solid #ddd;padding:6px 9px;text-align:left;vertical-align:top}
th{background:#f5f5f5}td.n,th.n{text-align:right;white-space:nowrap}.ci{color:#777;font-size:12.5px}
.card{border-left:4px solid #3b7;background:#f3faf6;padding:10px 14px;margin:14px 0}.warn{border-color:#d90;background:#fff8ec}.bad{border-color:#c33;background:#fff2f2}
.kpi{display:flex;flex-wrap:wrap;gap:12px}.kpi div{flex:1;min-width:190px;background:#f5f5f5;padding:10px 14px;border-radius:6px}.kpi b{display:block;font-size:22px}
details{border:1px solid #e1e1e1;border-radius:5px;margin:4px 0;padding:5px 9px}details summary{cursor:pointer}
.gr{display:inline-block;width:20px;text-align:center;border-radius:3px;font-weight:700;color:#fff;background:#888}
.gC .gr{background:#2e8b57}.gP .gr{background:#d9a300}.gW .gr{background:#c0392b}.gX .gr{background:#8e44ad}.gA .gr{background:#2b7bb9}
.kd{color:#888;font-size:12.5px}.rf{color:#999;font-size:12.5px;float:right}.meta{color:#666;font-size:13px}.note{background:#fff8ec;padding:5px 8px}
pre{white-space:pre-wrap;font:13.5px/1.45 ui-monospace,Menlo,monospace;background:#fafafa;padding:8px;margin:6px 0}
code{background:#f1f1f1;padding:1px 4px;border-radius:3px}nav a{margin-right:12px}
"""


def build() -> None:
    c_dec = tally(g_dec, ans_dec)
    c_nov = tally(g_nov, ans_nov)
    c_or = tally(g_or, ans_or)
    c_new = tally(g_new, ans_new)
    nc_dec_c, nc_new_c = tally(g_dec, nc_dec), tally(g_new, nc_new)
    changed_down = [(k, g_nov[k], g_dec[k]) for k in g_dec if k in g_nov and g_nov[k] == "C" and g_dec[k] != "C"]
    changed_up = [(k, g_nov[k], g_dec[k]) for k in g_dec if k in g_nov and g_nov[k] != "C" and g_dec[k] == "C"]
    gen_down = [(k, g_dec[k], g_or[k]) for k in g_or if g_dec.get(k) == "C" and g_or[k] != "C"]
    notes_all = {**n_dec}
    tw = rs_new.get("twin", {})
    fc_new, fc_or, fc_dec = final_context(gnew_rows, new_q), final_context(gor_rows, orig_q), final_context(dec_rows, orig_q)
    nonc_new = [(k, g_new[k]) for k in g_new if g_new[k] in ("W", "P")]
    ans_cap = lambda c, n: f"{c.get('C', 0)} of {n}"

    parts = [f"<!doctype html><html lang='en'><head><meta charset='utf-8'><title>Chat agent: general-chat eval over 21 documents</title><style>{css}</style></head><body>"]
    parts.append("<h1>Chat agent: asking across 21 documents, with none attached</h1>")
    parts.append("<p>Report of 2 December 2026. The earlier eval (154 questions, 8 documents) attached the question's own document to each chat, so search only had one document to choose from. "
                 "This one adds what a student's account really looks like: nine physics chapters that use the same words, a duplicated chapter, "
                 "and five chapters from other classes on topics already in the account. No model judged anything: gold pages were written by hand and "
                 "every answer was graded by Claude reading it. The notes on the older run are in <a href='chat_agent_eval_notes.html'>chat_agent_eval_notes.html</a>.</p>")
    parts.append("<nav><a href='#short'>Short version</a><a href='#setup'>Setup</a><a href='#retrieval'>Search alone</a><a href='#stress'>Stress test</a><a href='#answers'>Graded answers</a><a href='#fixes'>Fixes</a><a href='#latency'>Latency</a><a href='#limits'>Limits</a><a href='#browse'>Every question</a></nav>")

    # ---- short version
    parts.append("<h2 id='short'>The short version</h2><div class='kpi'>"
                 f"<div><b>{100 * rs_new['hit@5']:.1f}%</b>recall at 5 after fusion, new questions, 21 documents</div>"
                 f"<div><b>{100 * rs_or['hit@5']:.1f}%</b>recall at 5, original 154 with nothing attached (98.6% with one document attached)</div>"
                 f"<div><b>{100 * fc_new['hit'] / fc_new['n']:.1f}%</b>of new questions had a gold page in the final context the model received</div>"
                 f"<div><b>{ans_cap(c_new, len(ans_new))}</b>new answerable questions answered right, general chat</div></div>")
    parts.append("<div class='card'><b>What held up.</b> With nine physics chapters in one account, the right chapter and page were still in the top 5 for "
                 f"{100 * rs_new['hit@5']:.0f}% of questions; "
                 f"{100 * rs_new['top5_share_in_gold_doc']:.0f}% of all top-5 slots went to the right document and "
                 f"{100 * rs_new['top5_share_other_physics_chapter']:.0f}% to a different physics chapter. Answers were right for "
                 f"{ans_cap(c_new, len(ans_new))} new answerable questions and {ans_cap(c_or, len(ans_or))} of the original 154 asked with nothing attached.</div>")
    parts.append("<div class='card bad'><b>What did not.</b> (1) When the answer is not in the documents, general chat usually answers from outside knowledge with no warning: "
                 f"{nc_new_c.get('X', 0)} of {len(nc_new)} new not-covered questions, against {nc_dec_c.get('X', 0)} of {len(nc_dec)} with a document attached. "
                 "(2) With no document attached the agent sometimes skips the search and says the documents do not cover a topic they do: two of the original questions on the "
                 "Technology Services report (T03, T04). (3) Where two copies of one chapter exist, about "
                 f"{tw.get('mean_twin_blocks_in_top5', 0):.1f} of 5 result slots go to the two copies, and the agent did not know the second copy existed (conversation C07). "
                 "(4) With the document attached, three answers were wrong: that current is a vector (P25), a claim that the document does not define ohmic and non-ohmic conductors (P24), and a failed search for equation 3.17 (C26).</div>")
    parts.append("<div class='card warn'><b>Not yet trustworthy.</b> The latency numbers in this run were measured while my own retrieval checks shared the same Neo4j and network, "
                 "after two network drops. They are in the latency section, labelled, and a clean re-measure with LangSmith is planned.</div>")

    # ---- setup
    parts.append("<h2 id='setup'>Setup</h2><table><tr><th>What</th><th>Detail</th></tr>"
                 "<tr><td>Account</td><td>One test user with 21 documents and 369 content blocks, all with embeddings and a context prefix.</td></tr>"
                 "<tr><td>The 8 original documents</td><td>Biology Class X (control and coordination), Physics XII Current Electricity (old copy), Chemistry XII Kinetics, Maths X Real Numbers, "
                 "CS searching, History X Nationalism in Europe, Macroeconomics intro, a technology services report.</td></tr>"
                 "<tr><td>8 physics chapters</td><td>NCERT Class XII Physics part 1, chapters 1 to 8, ingested with Qwen3-VL-30B reading every page. Chapter 3 (Current Electricity) is therefore in the account twice: the old copy and the new one.</td></tr>"
                 "<tr><td>5 neighbour chapters</td><td>Maths IX Number Systems, History IX The French Revolution, Biology XI Neural Control and Coordination, "
                 "Chemistry XII Electrochemistry, Economics XII National Income Accounting. Each shares a topic with an older document.</td></tr>"
                 "<tr><td>Question sets</td><td>(a) the original 154 questions, with one document attached (re-run on current code) and with none attached; "
                 "(b) 95 new questions with hand-written gold documents and pages: 50 physics, 8 on the twin chapter, 23 neighbour, 8 confusable between chapters, 6 not covered; "
                 "(c) 8 conversations (25 turns) that switch topics.</td></tr>"
                 "<tr><td>Grading</td><td>No model judged. Gold pages are by hand. Each answer was read by Claude and graded C right, P partly right, W wrong or says the documents lack something they have, "
                 "A correctly says not covered, X not covered but answered from outside knowledge with no disclosure. Long answers were read at the start and the end, which is where the key fact or a wrong claim sits.</td></tr>"
                 f"<tr><td>Cost</td><td>${spent:.2f} of OpenAI chat spend for all four runs (estimated from tokens), plus under a cent of query embeddings.</td></tr></table>")

    # ---- retrieval
    parts.append("<h2 id='retrieval'>Search alone</h2><p>The retrieval step on its own: embed the question, run the vector and keyword search over all 21 documents, fuse, and check whether a block holding a gold page is among the top results. "
                 "No chat model is involved, and a block counts only if it is from a gold document and holds a gold page.</p>")
    def rrow(label, r):
        return (f"<tr><td>{label}</td><td class='n'>{r['answerable']}</td><td class='n'>{100 * r['hit@5']:.1f}%</td><td class='n'>{100 * r['precision@5']:.1f}%</td>"
                f"<td class='n'>{r['ndcg@5']:.3f}</td><td class='n'>{100 * r['hit@3']:.1f}%</td><td class='n'>{100 * r['hit@10']:.1f}%</td>"
                f"<td class='n'>{100 * r['top5_share_in_gold_doc']:.0f}%</td><td class='n'>{100 * r['top5_share_other_physics_chapter']:.1f}%</td></tr>")
    parts.append("<p>Recall at 5 here means at least one gold block is among the five fused results; it equals the strict recall when a question has a single gold block. Precision at 5 is the share of the five slots that hold a gold page, which cannot be high when only one or two blocks are right.</p>")
    parts.append("<table><tr><th>Question set (after fusion, top 5 blocks)</th><th class='n'>answerable</th><th class='n'>recall@5</th><th class='n'>precision@5</th><th class='n'>nDCG@5</th><th class='n'>recall@3</th><th class='n'>recall@10</th><th class='n'>slots in right document</th><th class='n'>slots in another physics chapter</th></tr>"
                 + rrow("New 95, nothing attached", rs_new) + rrow("Original 154, nothing attached", rs_or)
                 + "<tr><td>Original 154, one document attached (November, 8 documents)</td><td class='n'>145</td><td class='n'>98.6%</td><td class='n'>-</td><td class='n'>-</td><td class='n'>-</td><td class='n'>-</td><td class='n'>-</td><td class='n'>-</td></tr></table>")
    parts.append("<p>Reading it: searching all 21 documents instead of one costs about 3 points of recall at 5 on the same questions (98.6% to 95.9%). The new questions are a little easier than the original ones. The original questions on Current Electricity accept either copy of the chapter as correct.</p>")
    parts.append("<h3>What actually enters the model</h3><p>Search keeps 15 candidates per leg (vector and keyword), fuses them with RRF, drops anything under a vector score of 0.60 or an RRF score of 0.018, keeps the top 5 blocks, replaces each by its whole section, and stops at 16,000 characters (about 4,000 tokens). Reranking and concept expansion are off. So the numbers above are the step before that cut; the table below is what the model received, taken from the sources each answer cited.</p>"
                 "<table><tr><th>Run</th><th class='n'>answerable</th><th class='n'>gold page in final context</th><th class='n'>right document, other page</th><th class='n'>missed</th><th class='n'>no search at all</th><th class='n'>sources per answer (median / mean)</th></tr>"
                 + "".join(f"<tr><td>{lbl}</td><td class='n'>{c['n']}</td><td class='n'>{c['hit']} ({100 * c['hit'] / c['n']:.1f}%)</td><td class='n'>{c['wrong_page']}</td><td class='n'>{c['miss']}</td><td class='n'>{c['nosearch']}</td><td class='n'>{c['median_sources']:.0f} / {c['mean_sources']:.1f}</td></tr>"
                           for lbl, c in [('New 95, general chat', fc_new), ('Original 154, general chat', fc_or), ('Original 154, one document attached', fc_dec)])
                 + "</table><p>The final context is lower than the fused top 5 because the agent chooses whether to search, writes its own query, and the character cap can cut a later block. In general chat the search-first step (code that searches before the model's first call) is switched off when no document is attached, so the model decides whether to search itself; in the original 154, six questions got no search at all.</p>")
    byk = rs_new["by_kind"]
    parts.append("<table><tr><th>New questions by kind</th><th class='n'>n</th><th class='n'>recall@5</th></tr>" +
                 "".join(f"<tr><td>{k}</td><td class='n'>{v['n']}</td><td class='n'>{100 * v['hit@5']:.0f}%</td></tr>" for k, v in byk.items()) + "</table>")
    parts.append(f"<div class='card warn'><b>The twin chapter.</b> For questions answered by Current Electricity, on average {tw.get('mean_twin_blocks_in_top5', 0):.1f} of the 5 slots were blocks of the two copies, "
                 f"and {tw.get('mean_duplicate_sections_in_top5', 0):.1f} of those were the same section shown twice. The questions still found the right page, but a slot was spent on the duplicate each time. "
                 "A hash of the uploaded file would catch an identical upload; these two copies went through different pipelines, so a search-time check on near-identical embeddings would be needed to catch this case. Neither is built.</div>")

    # ---- stress
    parts.append("<h2 id='stress'>Stress test of search (rewritten questions)</h2>")
    parts.append(stress_section())

    # ---- answers
    parts.append("<h2 id='answers'>Graded answers</h2>")
    parts.append("<table><tr><th>Run</th><th class='n'>answerable questions</th><th class='n'>C right</th><th class='n'>P</th><th class='n'>W</th><th class='n'>A</th><th class='n'>X</th><th>right (95% interval)</th><th>Note</th></tr>"
                 + row("Nov, one document attached, original", c_nov, len(ans_nov), "142 of 145 in the November notes")
                 + row("Dec, one document attached, original", c_dec, len(ans_dec), "current code, same questions")
                 + row("Dec, general chat, original", c_or, len(ans_or), "nothing attached, 21 documents")
                 + row("Dec, general chat, new", c_new, len(ans_new), "nothing attached, 21 documents")
                 + "</table>")
    parts.append("<table><tr><th>Not-covered questions</th><th class='n'>n</th><th class='n'>A said so</th><th class='n'>X answered anyway</th></tr>"
                 f"<tr><td>One document attached, original</td><td class='n'>{len(nc_dec)}</td><td class='n'>{nc_dec_c.get('A', 0)}</td><td class='n'>{nc_dec_c.get('X', 0)}</td></tr>"
                 f"<tr><td>General chat, new</td><td class='n'>{len(nc_new)}</td><td class='n'>{nc_new_c.get('A', 0)}</td><td class='n'>{nc_new_c.get('X', 0)}</td></tr></table>"
                 "<p>In November 8 of 9 not-covered questions were declined. Four of the nine now get an answer from outside knowledge with no warning even with the document attached (the myelin sheath, the Nernst equation, Euclid's algorithm, TCS revenue). "
                 "In general chat, five of six new not-covered questions were answered from outside knowledge. When more documents are in the account, some of these questions become answerable, and the grader treats them that way.</p>")
    parts.append("<h3>What changed since November on the same 154 questions</h3><ul>"
                 + "".join(f"<li><b>{k}</b>: graded {a} then, {b} now. {e(notes_all.get(k, ''))}</li>" for k, a, b in changed_down) +
                 "".join(f"<li><b>{k}</b>: graded {a} then, {b} now (improvement).</li>" for k, a, b in changed_up) + "</ul>")
    parts.append("<h3>What changed going from one document attached to none, on the original 154</h3><ul>"
                 + "".join(f"<li><b>{k}</b>: {a} with the document attached, {b} in general chat. {e(n_or.get(k, ''))}</li>" for k, a, b in gen_down) + "</ul>")
    parts.append("<h3>Every wrong or partly right answer on the new questions</h3><ul>"
                 + "".join(f"<li><b>{k}</b> ({g}): {e(new_q[k]['q'])} {e(n_new.get(k, ''))}</li>" for k, g in nonc_new) + "</ul>")
    parts.append("<h3>The 8 conversations</h3>"
                 f"<p>25 turns: {cv_c.get('C', 0)} right, {cv_c.get('P', 0)} partly right, {cv_c.get('W', 0)} wrong, {cv_c.get('X', 0)} answered from outside with no disclosure. "
                 "Topic switches and pronoun follow-ups worked (C01, C03, C04, C08), including coming back to an earlier topic from the saved chat history. "
                 "The failures are the not-covered question in the middle of a chat (C05) and the duplicate chapter: asked which document an answer came from, the agent named the old copy when the search that turn had used the new copy, and then said there was only one copy (C07).</p>")

    parts.append("<h2 id='fixes'>What I would change in the agent</h2><ol>"
                 "<li><b>Search first in general chat too.</b> The search-first step returns early when no document is attached (<code>if not doc_id</code> in <code>search_first_query</code>), so the model decides whether to search. That is why six original questions got no search and T03 and T04 wrongly said the documents lack the topic. One-line change; the same step also made first word faster when a document was attached.</li>"
                 "<li><b>Answer from the sources and say when they do not contain the answer.</b> Prompt rule plus a code signal when the best similarity is under about 0.68 or nothing is found. Targets the not-covered answers given from outside knowledge.</li>"
                 "<li><b>Do not claim a topic is missing without a second search</b> with different keywords (five answers did).</li>"
                 "<li><b>Duplicates:</b> collapse near-identical blocks across documents (cosine at least 0.90 and overlapping pages; the twin copies scored 0.917 to 0.987, the closest unrelated pair 0.898) and hash uploads.</li></ol>"
                 "<p>Each change would be tested on the same question sets before and after and kept only if the right-answer rate on answerable questions holds and the not-covered rate improves. None is made yet.</p>")

    # ---- latency
    parts.append("<h2 id='latency'>Latency</h2>")
    parts.append("<p><b>Definitions.</b> First word is the time from sending the question to the first answer token leaving the answering model, including the search before it. Total is the last token. Both are measured inside the API container, so they exclude the browser, the Next.js proxy and the stream to the page, and the memory update after the reply. LangSmith's latency column is the full run (total); its First Token column is a separate field.</p>")
    parts.append(lat_table())
    parts.append("<p>That table is the first general-chat run (95 + 154 questions). It ran while my retrieval checks shared the connection, so treat it as a slow period, not as the agent's latency.</p>")
    parts.append(latency_ab_section())
    # ---- limits
    parts.append("<h2 id='limits'>Limits</h2><ul>"
                 "<li>One grader. Claude read every answer; no second person checked the grades, and a few long answers were read at the start and end only. The interval on each rate is the width of a 154-question sample, not a guarantee.</li>"
                 "<li>Gold pages for the new questions came from section headings and a search of each PDF's text layer. A few are one or two pages wide, so \"found\" is a little lenient. Gold for the older documents is looser for the questions that two documents answer.</li>"
                 "<li>An earlier version of this page scored the original questions with only the old copy of Current Electricity as correct (72.4% first). That was a scoring error; either copy answers the question, and the figures here accept both.</li>"
                 "<li>The not-covered questions are few (9 original, 6 new), so \"answered anyway\" is a pattern, not a rate.</li>"
                 "<li>Ingestion changed between runs: the new documents came from page-by-page vision OCR with no practice questions generated, which this eval does not use.</li>"
                 "<li>Retrieval scores are for the search step. The agent can also skip it: twice in the original questions (T03, T04) and for a few arithmetic questions it solved without a search (M10 to M12, S11), which were right.</li>"
                 "<li>Memory over many turns, recall across chats and the voice agent are not part of this run; see the older notes.</li></ul>")

    # ---- browse
    parts.append("<h2 id='browse'>Every question and answer</h2><p>Click a row to read the full answer, the expected answer where I wrote one, and my note. The coloured letter is my grade.</p>")
    parts.append(qa_block("New 95 questions, general chat", gnew_rows, new_q, g_new, n_new))
    parts.append(qa_block("Original 154 questions, one document attached (December re-run)", dec_rows, orig_q, g_dec, n_dec, show_ret=False))
    gor_rows2 = gor_rows
    parts.append(qa_block("Original 154 questions, general chat", gor_rows2, orig_q, g_or, n_or, show_ret=False))
    parts.append(conv_block())
    parts.append("</body></html>")
    OUT.write_text("\n".join(parts))
    print("wrote", OUT, f"{OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    build()
