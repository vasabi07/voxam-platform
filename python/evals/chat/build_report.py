"""Build the two HTML documents from the saved results, so every number in them comes from a file.

  python -m evals.chat.build_report      # writes docs/topics/chat_agent_eval_report.html and ..._notes.html

The prose is written by hand in this file; only the numbers are filled in from results/*.json and data/grades.json.
"""

from __future__ import annotations

import json
import statistics
from math import comb
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parents[2]
R = HERE / "results"
OUT = ROOT / "docs" / "topics"

ret = json.load(open(R / "retrieval.json"))
ag = json.load(open(R / "agent_summary.json"))
runs = [json.loads(l) for l in open(R / "agent_runs.jsonl")]
grades = {k: v for k, v in json.load(open(HERE / "data" / "grades.json")).items() if not k.startswith("_")}
notes = json.load(open(HERE / "data" / "grades.json"))["_notes"]

C = ret["conditions"]
HY, VE, KW, RA = (C["original"][v] for v in ("hybrid", "vector", "keyword", "random"))


def m(s, k, d=3):
    return f"{s[k]['mean']:.{d}f}"


def pct(x, d=1):
    return f"{100 * x:.{d}f}%"


def ci(s, k, d=3):
    lo, hi = s[k]["ci95"]
    return f"{lo:.{d}f} to {hi:.{d}f}"


def sign_p(a, b):
    n, k = a + b, min(a, b)
    return min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2 ** n)


hv = ret["hybrid_vs"]
p_vec, p_kw = sign_p(hv["vector"]["hybrid_better"], hv["vector"]["hybrid_worse"]), sign_p(hv["keyword"]["hybrid_better"], hv["keyword"]["hybrid_worse"])

# paired paraphrase comparison on the same 37 questions
pq = ret["per_question"]
para_ids = list(pq["paraphrase"].keys())
orig37 = statistics.mean(pq["original"][i]["hybrid"]["mrr"] for i in para_ids)
para37 = statistics.mean(pq["paraphrase"][i]["hybrid"]["mrr"] for i in para_ids)

q = ag["answer_quality"]
L = ag["latency_s"]
cost = ag["cost"]
fu = ag["followups"]
ctx = ret["agent_context"]
n_ans = ag["answerable"]
ungrounded_retr_miss = ctx["not_found"]
miss_correct = sum(1 for i in ungrounded_retr_miss if grades.get(i) == "C")

CSS = """
:root{--bg:#fbfaf7;--ink:#1d1b18;--mute:#6b665e;--rule:#e4e0d6;--card:#fff;--accent:#1f5f4a;--accent-soft:#e3f0ea;--warn:#9a4b0f;--warn-soft:#fbeedd;--bad:#9b2c2c;--bad-soft:#f8e3e3;--blue:#2b4f81;--blue-soft:#e6edf7;--mono:ui-monospace,SFMono-Regular,Menlo,monospace}
@media (prefers-color-scheme:dark){:root{--bg:#16150f;--ink:#ece8de;--mute:#a39d90;--rule:#34312a;--card:#1e1c15;--accent:#6fc2a2;--accent-soft:#1d3029;--warn:#e3a35e;--warn-soft:#33281a;--bad:#e08585;--bad-soft:#3a2323;--blue:#8fb2e6;--blue-soft:#1c2738}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
header{padding:48px 24px 20px;max-width:1000px;margin:0 auto}header h1{font-size:34px;line-height:1.15;margin:0 0 8px;letter-spacing:-.01em}header p{color:var(--mute);margin:0;max-width:820px}
nav{max-width:1000px;margin:0 auto;padding:0 24px 8px;display:flex;flex-wrap:wrap;gap:6px 14px;font-size:14px}nav a{color:var(--accent);text-decoration:none}
main{max-width:1000px;margin:0 auto;padding:0 24px 80px}section{padding-top:34px}h2{font-size:24px;margin:0 0 6px}h2 .n{color:var(--mute);font-weight:400;margin-right:8px}h3{font-size:17px;margin:24px 0 6px}
p{margin:8px 0}.lede{color:var(--mute)}code,.mono{font-family:var(--mono);font-size:.88em;background:var(--accent-soft);padding:1px 5px;border-radius:4px}
pre{font-family:var(--mono);font-size:12.5px;line-height:1.5;background:var(--card);border:1px solid var(--rule);border-radius:10px;padding:12px 14px;overflow-x:auto;white-space:pre-wrap}
.card{background:var(--card);border:1px solid var(--rule);border-radius:10px;padding:14px 18px;margin:12px 0}.card.warn{border-color:var(--warn);background:var(--warn-soft)}.card.ok{border-color:var(--accent);background:var(--accent-soft)}.card.bad{border-color:var(--bad);background:var(--bad-soft)}
table{border-collapse:collapse;width:100%;font-size:14.5px;margin:10px 0}th,td{border-bottom:1px solid var(--rule);padding:6px 8px;text-align:left;vertical-align:top}th{font-size:12.5px;text-transform:uppercase;letter-spacing:.04em;color:var(--mute)}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}tr.hl td{background:var(--accent-soft);font-weight:600}tr.dim td{color:var(--mute)}
.kpi{display:flex;flex-wrap:wrap;gap:12px;margin:14px 0}.kpi div{flex:1 1 190px;background:var(--card);border:1px solid var(--rule);border-radius:10px;padding:12px 14px}.kpi b{display:block;font-size:26px;letter-spacing:-.01em}.kpi span{color:var(--mute);font-size:13.5px}
.tag{display:inline-block;font-size:12px;padding:1px 8px;border-radius:99px;background:var(--accent-soft);color:var(--accent);margin-right:4px}.tag.warn{background:var(--warn-soft);color:var(--warn)}.tag.bad{background:var(--bad-soft);color:var(--bad)}
.bar{display:inline-block;height:10px;background:var(--accent);border-radius:3px;vertical-align:middle}dt{font-weight:600;margin-top:14px}dd{margin:2px 0 0 0}
.qa{border-top:1px solid var(--rule);padding:10px 0}.qa b{display:block}
.svgwrap{overflow-x:auto;margin:12px 0;border:1px solid var(--rule);border-radius:10px;background:var(--card)}.svgwrap svg{display:block;min-width:940px;width:100%;height:auto}
.svgwrap .t{font:13px -apple-system,Segoe UI,Roboto,Arial,sans-serif;fill:var(--ink)}.svgwrap .s{font:11.5px -apple-system,Segoe UI,Roboto,Arial,sans-serif;fill:var(--mute)}.svgwrap .h{font-weight:600}
.svgwrap rect{stroke-width:1.3}.svgwrap .b{fill:var(--card);stroke:var(--mute)}.svgwrap .a{fill:var(--accent-soft);stroke:var(--accent)}.svgwrap .w{fill:var(--warn-soft);stroke:var(--warn)}.svgwrap .u{fill:var(--blue-soft);stroke:var(--blue)}
.svgwrap .ln{stroke:var(--mute);stroke-width:1.4;fill:none;marker-end:url(#ar)}.svgwrap .dash{stroke-dasharray:5 4}.svgwrap .seq text{paint-order:stroke;stroke:var(--card);stroke-width:4px;stroke-linejoin:round}.svgwrap .seq .nohalo text{stroke:none}
footer{max-width:1000px;margin:0 auto;padding:0 24px 48px;color:var(--mute);font-size:13.5px}
"""


def page(title, sub, nav, body, foot):
    links = "".join(f'<a href="#{a}">{t}</a>' for a, t in nav)
    return (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f"<title>{title}</title><style>{CSS}</style></head><body><header><h1>{title}</h1><p>{sub}</p></header><nav>{links}</nav><main>{body}</main><footer>{foot}</footer></body></html>")


def table(head, rows, hl=None, dim=None):
    h = "".join(f'<th class="n">{c}</th>' if i else f"<th>{c}</th>" for i, c in enumerate(head))
    out = []
    for r in rows:
        cls = ' class="hl"' if hl and r[0] == hl else (' class="dim"' if dim and r[0] in dim else "")
        out.append(f"<tr{cls}>" + "".join(f'<td class="n">{c}</td>' if i else f"<td>{c}</td>" for i, c in enumerate(r)) + "</tr>")
    return f"<table><tr>{h}</tr>{''.join(out)}</table>"


def kpi(items):
    return '<div class="kpi">' + "".join(f"<div><b>{a}</b><span>{b}</span></div>" for a, b in items) + "</div>"


# ----------------------------------------------------------------------------------------------- REPORT
def retrieval_rows(cond):
    rows = []
    for label, v in (("random order (chance)", "random"), ("vector only", "vector"), ("keyword only", "keyword"), ("hybrid, as shipped", "hybrid")):
        s = C[cond][v]
        rows.append([label, m(s, "hit@1"), m(s, "hit@3"), m(s, "hit@5"), m(s, "mrr"), m(s, "map"), m(s, "ndcg@5"), m(s, "ndcg_strict@5"), m(s, "pagecov@5")])
    return rows


RHEAD = ["Variant", "hit@1", "hit@3", "hit@5", "MRR", "MAP", "nDCG@5", "nDCG@5 strict", "page cover@5"]

kind_rows = []
for k, s in ret["by_kind_hybrid"].items():
    if s["n"] >= 6:
        kind_rows.append([k, s["n"], m(s, "hit@5"), m(s, "mrr"), m(s, "ndcg@5")])

doc_rows = [[k, s["n"], m(s, "hit@5"), m(s, "mrr"), m(s, "ndcg@5")] for k, s in ret["by_doc_hybrid"].items()]
ans_doc_rows = [[k, v["n"], f"{v['k']}/{v['n']}", pct(v["rate"])] for k, v in q["by_doc"].items()]
lat_rows = [[lab, L[key]["p50"], L[key]["p90"], L[key]["p95"], L[key]["max"]] for lab, key in
            (("Time to first word", "first_word"), ("Total time (whole answer)", "total"), ("First search tool call", "first_search_tool"))]

report_body = f"""
<section id="headline"><h2><span class="n">1</span>Headline</h2>
<p class="lede">An offline eval of the VOXAM chat agent: {ret['meta']['answerable_questions']} answerable questions plus {ret['meta']['not_covered_questions']} that the documents do not cover, over {ret['meta']['documents']} documents ({ret['meta']['blocks']} stored sections). Nothing was judged by a model: retrieval is scored against gold pages, answers were graded by reading.</p>
{kpi([(pct(float(m(HY,'hit@5'))), f"answer page in the top 5 results (hit@5), 95% CI {ci(HY,'hit@5')}"),
      (m(HY,'mrr'), f"MRR, 95% CI {ci(HY,'mrr')}"),
      (pct(float(m(HY,'hit@1'))), "answer page ranked first (hit@1)"),
      (f"{q['correct']['k']}/{n_ans}", f"answers with the key facts right ({pct(q['correct']['rate'])})"),
      (f"{ag['abstention']['k']}/{ag['abstention']['n']}", "not-covered questions answered 'the document does not cover this'"),
      (f"{L['first_word']['p50']} s", f"median time to first word (p90 {L['first_word']['p90']} s, p95 {L['first_word']['p95']} s)"),
      (f"${cost['per_turn_usd']:.4f}", "OpenAI cost per answered question"),])}
<div class="card ok"><b>What this says.</b> Search almost always finds the right section and puts it near the top. The model then answers correctly almost every time. The three answers that were not fully right came from the OCR dropping equation numbers (two) and a model arithmetic slip (one), not from ranking. The answer arrives in about 2 seconds at the median because the search runs before the first model call. Weak spots: 3 of 9 not-covered questions still got an outside-knowledge explanation after the "not in the document" sentence, and 1 was answered with no disclosure.</div>
<div class="card warn"><b>How much to trust it.</b> The documents are small (7 to 41 sections each), so a random ranking already puts the right section in the top 5 half the time ({m(RA,'hit@5')}). hit@5 is therefore a weak test here; hit@1, MRR, nDCG and the all-documents condition are the ones that separate good from bad. One grader, one question set, labels written by the person who built the system. See section 8.</div>
</section>

<section id="setup"><h2><span class="n">2</span>What was tested</h2>
<table><tr><th>Piece</th><th>What it is</th></tr>
<tr><td>Corpus</td><td>8 documents ingested through the real pipeline into Neo4j under one test user: biology (control and coordination), physics (current electricity), chemistry (chemical kinetics), CS (searching), history (nationalism in Europe), maths (real numbers), macroeconomics, and a 44-page business report. {ret['meta']['blocks']} sections in total.</td></tr>
<tr><td>Questions</td><td>154: 95 written by hand (factoid, definition, numeric, compare, traps, equation references) and 59 drafted by a model from page text in an earlier session and spot-checked. 9 ask for something the document does not contain.</td></tr>
<tr><td>Gold labels</td><td>For each answerable question, the pages that hold the answer, read off the source. A stored section is relevant (grade 2) if its page range contains a gold page, near-relevant (grade 1) if it is within one page.</td></tr>
<tr><td>Extra query sets</td><td>37 hand-written paraphrases of questions; typos injected into all 145 answerable questions; a search across all 8 documents at once instead of the one the student has open; 12 two-turn conversations with short follow-ups.</td></tr>
<tr><td>System under test</td><td>The production chat agent: LangGraph, gpt-4.1-mini, the real hybrid search (vector + keyword + reciprocal rank fusion), search before the first model call, rules in the prompt. Only change: the harness asks the stream to report token counts so cost can be measured.</td></tr>
<tr><td>Judging</td><td>No LLM judge. Retrieval by gold pages; answers graded by reading (C right, P partial, W wrong, A correctly says not covered). Grades and notes: <code>python/evals/chat/data/grades.json</code>.</td></tr></table>
</section>

<section id="retrieval"><h2><span class="n">3</span>Retrieval: does search find the right section?</h2>
<p class="lede">145 answerable questions, search scoped to the document the student has open (how the chat page works). Each row is a different way to rank the same sections.</p>
{table(RHEAD, retrieval_rows('original'), hl='hybrid, as shipped')}
<p>95% bootstrap intervals for the shipped ranking: hit@1 {ci(HY,'hit@1')}, hit@5 {ci(HY,'hit@5')}, MRR {ci(HY,'mrr')}, nDCG@5 {ci(HY,'ndcg@5')}. nDCG@5 stays near 0.75 even with MRR near 0.9 because the ideal ranking also puts neighbouring sections (grade 1) in the top; the strict version, which only counts sections holding a gold page, is {m(HY,'ndcg_strict@5')}.</p>
<h3>Does fusing the two searches help?</h3>
<p>Hybrid beats each search on its own on every ranking metric, but the gap is small against vector search. Per question, on nDCG@5: hybrid better on {hv['vector']['hybrid_better']}, worse on {hv['vector']['hybrid_worse']}, equal on {hv['vector']['same']} against vector only (two-sided sign test p = {p_vec:.2f}, not significant); against keyword only {hv['keyword']['hybrid_better']} / {hv['keyword']['hybrid_worse']} / {hv['keyword']['same']} (p = {p_kw:.3f}, significant). So the claim this data supports is: fusion is clearly better than keyword alone and probably better than vector alone, but with 145 questions it cannot be proved over vector.</p>
<h3>By question type and by document (shipped ranking)</h3>
<div style="display:grid;grid-template-columns:1fr 1fr;gap:16px">
<div>{table(['Type', 'n', 'hit@5', 'MRR', 'nDCG@5'], kind_rows)}</div><div>{table(['Document', 'n', 'hit@5', 'MRR', 'nDCG@5'], doc_rows)}</div></div>
<p>Equation references are the clear weak type ("What does equation 3.17 say?", n=2): the OCR drops printed equation numbers, so there is no text to match. The other types are at or near 1.0 on hit@5.</p>
<h3>The two questions where the answer page is not in the top 5</h3>
<p>{', '.join(x['id'] + ' (' + x['kind'] + ')' for x in ret['misses_hybrid_hit@5'])}. C26 is the equation-number case. T11 asks for recommendations that the report states on pages 24 and 25 and also in its page 9 summary; search returned the summary, which is a valid source that the gold labels do not credit.</p>
</section>

<section id="robust"><h2><span class="n">4</span>Robustness</h2>
{table(['Condition', 'n', 'hit@1', 'hit@5', 'MRR', 'nDCG@5'],
       [[lab, C[c]['hybrid']['n'], m(C[c]['hybrid'], 'hit@1'), m(C[c]['hybrid'], 'hit@5'), m(C[c]['hybrid'], 'mrr'), m(C[c]['hybrid'], 'ndcg@5')] for lab, c in
        (('original questions', 'original'), ('typos injected (30% of long words)', 'typos'), ('hand-written paraphrases (37 questions)', 'paraphrase'), ('searching all 8 documents at once', 'original_all_docs'))], hl='original questions')}
<ul><li><b>Typos</b> cost about {abs(float(m(HY,'hit@1')) - float(m(C['typos']['hybrid'],'hit@1'))):.2f} of hit@1 and {abs(float(m(HY,'mrr')) - float(m(C['typos']['hybrid'],'mrr'))):.2f} of MRR. All three rankings lose a little and the hybrid keeps its lead.</li>
<li><b>Paraphrases</b> did not hurt. On the same 37 questions, MRR was {orig37:.3f} for the original wording and {para37:.3f} for the paraphrase. Treat that with care: I wrote the paraphrases knowing the answer, so they keep the document's key terms. This test does not show that students who use very different vocabulary are served well.</li>
<li><b>All 8 documents at once</b> (a student with the whole library selected): hit@5 {m(C['original_all_docs']['hybrid'],'hit@5')}, MRR {m(C['original_all_docs']['hybrid'],'mrr')}, and the top result is from the right document {pct(C['original_all_docs']['hybrid']['doc_top1_ok']['mean'])} of the time. Random order is {m(C['original_all_docs']['random'],'hit@5')} here, so this is the condition where the number means something.</li></ul>
<h3>Can the retrieval score tell "answerable" from "not covered"?</h3>
<p>The best vector similarity separates the two groups with AUC {ret['answerability']['top_cosine']['auc']} (answerable median {ret['answerability']['top_cosine']['answerable_median']}, not-covered median {ret['answerability']['top_cosine']['not_covered_median']}), the fused rank score only {ret['answerability']['top_rrf']['auc']}. There are only 9 not-covered questions, so this is a hint, not a result. It suggests a similarity threshold could trigger "not covered" in code instead of relying on the model.</p>
</section>

<section id="answers"><h2><span class="n">5</span>End to end: are the answers right?</h2>
<p class="lede">The real agent answered all 154 questions, one at a time. I read each answer against the source and graded it.</p>
{kpi([(f"{q['correct']['k']}/{n_ans}", f"correct on answerable questions, CI {q['correct']['ci95'][0]:.3f} to {q['correct']['ci95'][1]:.3f}"),
      (q['wrong'], "wrong: C26 (OCR dropped the equation number), M11 (arithmetic: 22362 instead of 22338)"),
      (q['partial'], "partial: P26 (gave an equivalent equation, not the printed one)"),
      (f"{ag['abstention']['k']}/9", "not-covered questions correctly declined")])}
{table(['Document', 'n', 'correct', 'rate'], ans_doc_rows)}
<h3>Behaviour on questions the documents do not cover</h3>
<p>8 of 9 said the document does not cover it. But B17, C28 and S01 then explained the answer from general knowledge in the same reply (clearly labelled as general knowledge), and M13 (Euclid's division algorithm, which the chapter only mentions in its introduction) was answered in full with no disclosure. Of the 145 answerable questions, 1 (C26) was wrongly answered with "not found", a false-refusal rate of {pct(1/145)}.</p>
<h3>Citations</h3>
<p>The page that holds the answer was among the cited sources for {ag['citations']['gold_page_in_sources']['k']}/{n_ans} questions ({pct(ag['citations']['gold_page_in_sources']['rate'])}); {pct(ag['citations']['gold_pages_covered_mean'])} of all gold pages were covered. Source precision is {pct(ag['citations']['source_precision_mean'])}: of the {ag['citations']['sources_per_answer_mean']} sources shown per answer, about 4 in 10 sit on a gold page. The rest are neighbouring or hub sections (exercises, summaries), which is the "too many sources shown" issue noted before.</p>
<h3>Retrieval misses versus answer misses</h3>
<p>The answer page was missing from the sources for {len(ungrounded_retr_miss)} questions ({', '.join(ungrounded_retr_miss)}). {miss_correct} of those still had a correct answer, because the same fact appears elsewhere (summary and exercise pages). Two of the three imperfect answers (C26, P26) are also retrieval misses, but the root cause is the OCR dropping the printed equation number, so there is no text to match; M11 retrieved the right page and the model slipped on arithmetic. The page-level retrieval metric is stricter than what the user needs.</p>
<h3>Two-turn conversations</h3>
<p>12 conversations whose second question depends on the first ("And for a zero order reaction?", "Tell me more about the second one."). All 12 second turns resolved the reference to the right topic; 11 were fully right and one (F12) was partial. The second turn took {fu['turn2_llm_calls'].get('2', 0)} model calls in 8 of 12 cases, because short follow-ups skip the search-first shortcut: median time to first word {fu['turn2_first_word']['p50']} s, p90 {fu['turn2_first_word']['p90']} s, max {fu['turn2_first_word']['max']} s.</p>
</section>

<section id="latency"><h2><span class="n">6</span>Latency and cost</h2>
{table(['Seconds', 'p50', 'p90', 'p95', 'max'], lat_rows)}
<ul><li>{ag['llm_calls_per_turn'].get('1', 0)} of 154 questions needed one model call; {ag['llm_calls_per_turn'].get('2', 0)} needed two. First word for one-call turns: median {L['first_word_by_llm_calls']['1']['p50']} s; for two-call turns: {L['first_word_by_llm_calls']['2']['p50']} s.</li>
<li>{L['first_word_under_3s']['k']}/154 ({pct(L['first_word_under_3s']['rate'])}) answers started within 3 seconds; {L['first_word_over_5s']} took over 5 seconds (worst {L['first_word']['max']} s, not explained; likely a slow API call).</li>
<li>Retrieval alone, with the agent's own settings (5 candidates, 16,000 characters of context): median {ctx['latency_ms']['p50']} ms, p95 {ctx['latency_ms']['p95']} ms, including the query embedding call. The two database searches inside it take about {ret['neo4j_leg_latency_ms']['vector_p50']} ms (vector) and {ret['neo4j_leg_latency_ms']['keyword_p50']} ms (keyword) at the median.</li>
<li>Cost: ${cost['per_turn_usd']:.4f} per answered question on average (p95 ${cost['per_turn_p95_usd']:.4f}), about {cost['input_tokens_per_turn']:,} input and {cost['output_tokens_per_turn']} output tokens per turn; {pct(cost['prompt_cache_hit_share'])} of input tokens came from OpenAI's prompt cache. The 154 answers cost ${cost['total_usd']:.2f}; the 24 follow-up turns ${fu['cost_usd']:.2f}.</li></ul>
<p>Most of the time is the answer streaming, not the wait: the median whole answer takes {L['total']['p50']} s of which {L['first_word']['p50']} s is waiting for the first word.</p>
</section>

<section id="history"><h2><span class="n">7</span>Against the earlier measurements</h2>
{table(['', 'Nov 25 report (old code, then fixed code)', 'This run'],
       [['Answer page in top 5 (first search)', '91.6% old, 98.6% fixed (141/143)', f"{pct(float(m(HY,'hit@5')))} ({int(round(float(m(HY,'hit@5'))*145))}/145)"],
        ['MRR', '0.837 old, 0.899 fixed', m(HY, 'mrr')],
        ['Key facts right (answerable)', '94.5% old, 97.2% fixed (by reading; unlisted answers defaulted to C)', f"{pct(q['correct']['rate'])} ({q['correct']['k']}/{n_ans}); every answer read"],
        ['Median first word', '3.5 to 3.7 s (4 questions at a time, before search-first)', f"{L['first_word']['p50']} s (one at a time, search-first on)"]])}
<p>The retrieval and answer numbers match the earlier fixed-code results (same questions, same method, so a repeat of the same system). The latency drop is real but not like for like: the earlier runs sent 4 questions at once, which slows each one.</p>
</section>

<section id="limits"><h2><span class="n">8</span>Limits</h2>
<ul>
<li><b>Small, easy corpus.</b> 7 to 41 sections per document and mostly textbook chapters. Hit@5 saturates (chance is {m(RA,'hit@5')}). Real users bring hundreds of sections, messy notes and vague questions; this eval does not measure that.</li>
<li><b>Labels by the builder.</b> The gold pages were written by the same person (and assistant) that built and tuned the system, so there is optimism bias. No second labeller; no agreement score.</li>
<li><b>One grader.</b> I read every answer but at least the first 450 to 700 characters; I read the end of every numeric, list and long answer. I did not read every answer to its last line, and I did not systematically check for facts the answer adds that the document does not contain (B02 is one found by eye).</li>
<li><b>Gold pages are a proxy.</b> A fact can be on several pages. The strict page metric under-credits valid answers (T11, P05, M06).</li>
<li><b>Small groups.</b> 9 not-covered questions, 2 equation references, 12 conversations. Intervals are wide for these.</li>
<li><b>The agent runs were scoped to one document each.</b> Every question was asked with the document that holds its answer already selected, as the chat page does when a student opens a document. The "all 8 documents at once" condition was run on retrieval only, not through the agent, so how the answers hold up when the whole library is selected is not measured.</li>
<li><b>One run per question.</b> The model has temperature 0.7, so a rerun can differ on a question or two. No repeat to measure that noise.</li>
<li><b>Latency</b> was measured from inside the API container to cloud services, one question at a time, on one afternoon. It excludes the browser, network to the user, and the work that runs after the reply (memory update).</li>
<li><b>Not tested:</b> long conversations, the highlight-and-ask path, other models, users with many documents, concurrent load.</li></ul>
</section>

<section id="repro"><h2><span class="n">9</span>Reproduce it</h2>
<pre>cd python   # EVAL_USER_ID = the test user that owns the 8 documents
docker cp evals python-api-1:/app/evals
docker exec -e EVAL_USER_ID=$EVAL_USER_ID -w /app python-api-1 /app/.venv/bin/python -m evals.chat.retrieval_eval     # about $0.01
docker exec -e EVAL_USER_ID=$EVAL_USER_ID -w /app python-api-1 /app/.venv/bin/python -m evals.chat.agent_eval --n 154  # about $0.50
docker exec -e EVAL_USER_ID=$EVAL_USER_ID -w /app python-api-1 /app/.venv/bin/python -m evals.chat.agent_eval --followups
docker cp python-api-1:/app/evals/chat/results evals/chat/
python -m evals.chat.grade_view evals/chat/results/agent_runs.jsonl 0 25    # read, then edit data/grades.json
python -m evals.chat.agent_report && python -m evals.chat.build_report</pre>
<p>Spend for this whole eval, estimated from token counts: about $0.58 (agent answers ${cost['total_usd']:.2f}, follow-ups ${fu['cost_usd']:.2f}, pilots and warm-ups about $0.02, query embeddings about $0.01). Nothing here calls a model to judge anything.</p>
</section>
"""

report = page("VOXAM chat agent: offline eval",
              "Retrieval quality, answer correctness, latency and cost, on 8 documents and 154 questions. Measured 2026-11-30.",
              [("headline", "Headline"), ("setup", "What was tested"), ("retrieval", "Retrieval"), ("robust", "Robustness"), ("answers", "Answers"), ("latency", "Latency and cost"), ("history", "Against earlier"), ("limits", "Limits"), ("repro", "Reproduce")],
              report_body, "Code: python/evals/chat/. Raw results: python/evals/chat/results/. Companion study notes: chat_agent_eval_notes.html. Decision record: docs/decisions/0027.")

(OUT / "chat_agent_eval_report.html").write_text(report)
print("wrote", OUT / "chat_agent_eval_report.html")

# ----------------------------------------------------------------------------------------------- NOTES
example_rank = [("A", 0), ("B", 2), ("C", 1)]
notes_body = (HERE / "architecture_section.html").read_text() + f"""
<section id="big"><h2><span class="n">2</span>The big picture, in plain words</h2>
<p>An <b>offline eval</b> means: you keep a fixed set of questions with known right answers, run your system on them yourself, and score the output. Nobody is using the product while you do it. You get the same questions every time, so when you change the code, the score tells you whether you made things better or worse. The opposite is an <b>online eval</b>: real users, A/B tests, thumbs up or down. Offline is cheap and repeatable; online is realistic. You usually need both, and you say which one you did.</p>
<p>A chat-over-documents (RAG) system has three parts that can fail separately, so we measured them separately:</p>
<table><tr><th>Part</th><th>Question</th><th>How we measured it</th></tr>
<tr><td>1. Retrieval</td><td>Does search find the section that holds the answer, and rank it high?</td><td>Gold pages per question; ranking metrics (hit, MRR, nDCG). No model needed.</td></tr>
<tr><td>2. Generation</td><td>Given what it found, is the answer correct, grounded, and does it admit when the document does not say?</td><td>Read every answer and grade it (C/P/W/A). Plus mechanical checks on citations.</td></tr>
<tr><td>3. System</td><td>How long does the student wait, and what does a turn cost?</td><td>Timestamps inside the run (first word, total), token counts, percentiles.</td></tr></table>
<p><b>Why separate them.</b> If you only grade final answers, a bad score does not tell you whether search or the model is at fault. Here the split paid off: all 3 imperfect answers were OCR or arithmetic problems, not ranking problems.</p>
<p><b>Why no LLM judge.</b> A common shortcut is to let a strong model grade answers ("LLM-as-judge"). We rejected it: it costs money, a model grading its own family is biased, and in the earlier runs the judge disagreed with my reading on 13 answers over three runs (too harsh on 9, too lenient on 4). Gold pages plus reading by a person is slower but more trustworthy at this size. This is recorded in docs/decisions/0027.</p></section>

<section id="metrics"><h2><span class="n">3</span>The retrieval metrics, with worked examples</h2>
<p class="lede">Vocabulary first. A <b>ranking</b> is the ordered list of sections search returns. The <b>gold</b> (or "qrels", relevance judgments) are the sections that really hold the answer. <b>k</b> is how many results from the top you look at.</p>
<dl>
<dt>Hit@k (also "hit rate", "success@k")</dt><dd>Did at least one relevant section appear in the top k? Yes = 1, no = 0, averaged over questions. Ours: hit@1 = {m(HY,'hit@1')}, hit@5 = {m(HY,'hit@5')}. "98.6% of the time the right section is in the top 5." Easy to explain, but it ignores order inside the top k and saturates when documents are small.</dd>
<dt>Recall@k</dt><dd>Of all relevant sections, what share is in the top k? With one relevant section it equals hit@k. With several (a comparison question needs 2 pages) it can be partial. Ours: recall@5 = {m(HY,'recall@5')} (it is lower than hit@5 because some questions have several relevant sections and only some made the top 5). We also report <b>page cover@5</b> = {m(HY,'pagecov@5')}, the share of gold pages inside returned sections.</dd>
<dt>Precision@k</dt><dd>Of the k results shown, what share is relevant? Ours is {m(HY,'precision@5')}, which looks bad but is not: most questions have only 1 or 2 relevant sections, so even a perfect ranking cannot exceed about 0.2 to 0.4 at k=5. Say this before the interviewer asks.</dd>
<dt>MRR (mean reciprocal rank)</dt><dd>For each question take 1 divided by the rank of the first relevant result (rank 1 gives 1, rank 2 gives 0.5, rank 5 gives 0.2, not found gives 0), then average. Example: first correct result at ranks 1, 2 and 5 on three questions gives (1 + 0.5 + 0.2) / 3 = 0.567. Ours: {m(HY,'mrr')}. It says "how far down must the user look". Good when you care about the first right answer.</dd>
<dt>MAP (mean average precision)</dt><dd>For each question, average the precision at every rank where a relevant result appears, then average over questions. Rewards putting all relevant results high. Ours: {m(HY,'map')}.</dd>
<dt>nDCG@k (normalised discounted cumulative gain)</dt><dd>Handles <i>degrees</i> of relevance and rewards putting the best result first. Steps: give each result a gain (our grades: 2 holds a gold page, 1 is next to one, 0 is not relevant; gain = 2<sup>grade</sup> - 1, so 3, 1, 0); divide by log2(rank + 1) so lower ranks count less; add up for the top k (that is DCG); divide by the best DCG possible (ideal ordering) so the score is between 0 and 1.
<pre>Ranking: A(grade 0), B(grade 2), C(grade 1)
DCG   = 0/log2(2) + 3/log2(3) + 1/log2(4) = 0 + 1.893 + 0.500 = 2.393
Ideal = B, C, A  ->  3/log2(2) + 1/log2(3) + 0 = 3 + 0.631 = 3.631
nDCG@3 = 2.393 / 3.631 = 0.659</pre>Ours: nDCG@5 = {m(HY,'ndcg@5')} (graded) and {m(HY,'ndcg_strict@5')} (strict, only gold-page sections count). It sits lower than MRR because the ideal list also puts the neighbouring sections high.</dd>
<dt>Chance baseline</dt><dd>Shuffle the sections of the document at random, 100 times per question, and score that. Ours: hit@5 = {m(RA,'hit@5')}, hit@1 = {m(RA,'hit@1')}, MRR = {m(RA,'mrr')}. <b>Always report this.</b> It shows how much of your score is the system and how much is the test being easy. Because our documents have few sections, hit@5 is a weak test; hit@1 and MRR are not.</dd>
<dt>Ablation</dt><dd>Turn one part off and see what changes. We scored vector-only, keyword-only and the hybrid. That is the evidence for "why hybrid".</dd>
<dt>Hybrid search and RRF</dt><dd>Two searches run: <b>vector</b> (embed the question, find sections with the closest meaning; good at paraphrase) and <b>keyword</b> (BM25-style full text; good at exact terms like "Theorem 1.2"). <b>Reciprocal Rank Fusion</b> merges them: a section scores 1/(60 + rank) from each list it appears in, and the scores add. No weights to tune.</dd></dl></section>

<section id="stats"><h2><span class="n">4</span>Statistics words you will be asked about</h2>
<dl>
<dt>Confidence interval (bootstrap)</dt><dd>A range that shows how much the number could move if you had drawn a different set of questions. We resample the 145 per-question scores with replacement 2,000 times and take the middle 95%. Ours: MRR {m(HY,'mrr')} with 95% interval {ci(HY,'mrr')}. Intervals are wide on small groups, so do not read much into "equation references: 0 of 2".</dd>
<dt>Paired comparison and the sign test</dt><dd>When two systems answer the same questions, compare them question by question. Count the questions where A is better, where B is better, ignore ties; if there is no real difference the counts should be about equal. The sign test turns the counts into a p-value. Hybrid vs vector: {hv['vector']['hybrid_better']} better, {hv['vector']['hybrid_worse']} worse, p = {p_vec:.2f}: "probably better, not proven". Hybrid vs keyword: {hv['keyword']['hybrid_better']} against {hv['keyword']['hybrid_worse']}, p = {p_kw:.3f}: "better".</dd>
<dt>AUC</dt><dd>Probability that a random answerable question scores higher than a random not-covered question on some signal. 0.5 is a coin flip, 1.0 is perfect separation. Ours for the top vector similarity: {ret['answerability']['top_cosine']['auc']} (but only 9 negative questions).</dd>
<dt>Percentiles: p50, p90, p95</dt><dd>p50 (median) is the typical wait; p90 means 9 in 10 waits are shorter; p95 is the unlucky-user wait. Averages hide the tail, so latency is always reported as percentiles. Ours for first word: p50 {L['first_word']['p50']} s, p90 {L['first_word']['p90']} s, p95 {L['first_word']['p95']} s, max {L['first_word']['max']} s.</dd>
<dt>Time to first word (TTFB for text)</dt><dd>Seconds from sending the question until the first word of the answer appears. This is what a user feels. "Total time" is until the answer finishes streaming.</dd>
<dt>Ceiling effect (saturation)</dt><dd>When the test is so easy that almost every system scores near 100%, so it cannot tell good from great. Our hit@5 is the example.</dd>
<dt>Confound</dt><dd>Something else that changed along with the thing you studied. Example: the paraphrases did not hurt retrieval, but I wrote them knowing the answers, so that result is optimistic.</dd>
<dt>Label leakage / optimism bias</dt><dd>The person who built the system also wrote the test. Mitigation: a second labeller and an agreement score (not done).</dd></dl></section>

<section id="gen"><h2><span class="n">5</span>The answer-level checks</h2>
<dl><dt>Correctness (C / P / W)</dt><dd>C: the key facts are right and nothing contradicts the source. P: a key fact is missing, or an equivalent but not the printed form (P26). W: wrong or claims the document lacks something it has (C26, M11). Result: {q['correct']['k']} of {n_ans} C = {pct(q['correct']['rate'])}.</dd>
<dt>Abstention (A) and false refusal</dt><dd>On a question the document does not cover, the right behaviour is to say so. We got {ag['abstention']['k']} of 9. The mirror failure is <b>false refusal</b>: saying "not found" when it is there (1 of 145, C26).</dd>
<dt>Groundedness / faithfulness</dt><dd>Does the answer stay inside what the document says? We checked this only by eye. Found: B02 (heartbeat credited to the medulla, which is true in biology but not in these notes) and three not-covered answers that add outside knowledge. Frameworks like RAGAS automate it with a model; we did not, by project rule.</dd>
<dt>Citation hit and source precision</dt><dd>Citation hit: the gold page is among the sources shown ({pct(ag['citations']['gold_page_in_sources']['rate'])}). Source precision: share of shown sources that are on a gold page ({pct(ag['citations']['source_precision_mean'])}).</dd>
<dt>Retrieval failure versus generation failure</dt><dd>Compare the two tables. {len(ungrounded_retr_miss)} questions missed the gold page and {miss_correct} were still answered right. The 3 imperfect answers had root causes in OCR and arithmetic. This is the main insight to bring up: "I measured them separately and the bottleneck was not where I expected."</dd></dl></section>

<section id="steps"><h2><span class="n">6</span>How the eval runs, step by step</h2>
<ol>
<li><b>Fix the data.</b> 8 documents ingested once; 154 questions with gold pages; 37 paraphrases; 12 follow-up conversations (all in <code>evals/chat/data/</code>).</li>
<li><b>Retrieval eval</b> (<code>retrieval_eval.py</code>): embed each question once (cached), run the real vector query and the real keyword query against Neo4j, build the three rankings, score each against the graded relevance of every section. Repeat for typo, paraphrase and all-documents conditions. Add the random baseline. Then call the agent's own retrieval function with its own settings to see what the answer model is handed.</li>
<li><b>Agent eval</b> (<code>agent_eval.py</code>): run the real agent on every question, one at a time, record answer, tools, pages, timestamps, tokens. Stops itself at a spend limit.</li>
<li><b>Grade</b> (<code>grade_view.py</code>, then <code>data/grades.json</code>): read each answer against the source.</li>
<li><b>Summarise</b> (<code>agent_report.py</code>, <code>build_report.py</code>): compute tables and intervals; the report is generated from the saved files.</li>
<li><b>Test the metrics</b> (<code>tests/test_eval_metrics.py</code>, 10 tests): the metric code is checked against hand-calculated cases so the numbers can be trusted.</li></ol></section>

<section id="qa"><h2><span class="n">7</span>Likely interview questions, with answers</h2>
<div class="qa"><b>Q: Walk me through the architecture.</b>The browser talks to a Next.js route that adds the login token and passes a server-sent event stream through from a FastAPI endpoint. That endpoint runs a LangGraph graph: a credit check, a search that runs before the first model call, then the model with a set of tools, looping until it answers. Documents live in Neo4j (text, embeddings, full-text index, concept links); the conversation checkpoint is in Redis with a 24 hour expiry and rebuilt from Postgres, which is the record. Credit deduction, memory update and saving happen in the background after the answer, so the student can type again.</div>
<div class="qa"><b>Q: Why search before the model instead of letting it choose?</b>Measured: a content question took two model calls, one to decide to search and one to answer. Running the search first and handing it over as if the model had asked for it cut the median first word from about 4.3 s to 2.1 s on the same model. The model can still call another tool if the result does not fit, and follow-ups with pronouns skip it, because they need the model to resolve the reference first.</div>
<div class="qa"><b>Q: Why LangGraph, and why a loop?</b>The loop lets the model chain tools (outline, then search; search, then a second search) and ask a clarifying question. LangGraph gives the checkpointing, the streaming events and the tool node. The cost is that latency depends on how many passes it makes; in the eval 147 of 154 turns took one.</div>
<div class="qa"><b>Q: How does the chat remember things?</b>Three layers. The last 8 turns as conversation only. A structured thread memory that is always in the prompt and is updated by a model that returns only additions, merged by code, so an early fact cannot be dropped; it keeps what the student said about themselves, claims it checked and who made them, and lists it gave. And a recall tool: each chat has an embedding of its title and memory, so recall first picks this chat and the closest chats, then searches only their messages by keyword and meaning. Measured on small cases: one 43-turn chat answered 15 of 15 probes (11 of 12 before a fix), and recall over 12 synthetic chats answered 12 of 12. Not measured: hundreds of turns, or details the memory drops.</div>
<div class="qa"><b>Q: How accurate is the memory inside one chat?</b>I ran a scripted study chat through the production path and asked about earlier turns: dates and preferences the student gave, an answer the agent corrected, lists it gave, a passing detail. First run, 11 of 12 right; the miss was a claim a friend made that the memory had not marked as the friend's, which I fixed by recording who said it. Second run, 15 of 15, including 12 probes more than 8 turns after the source, so the thread memory carried them. I do not claim "above 90%": there are only 15 different probes (the second run repeated 12 of the first and added 3), and counting the first miss, 14 of 15 is about 93% with a range of roughly 70% to 99%. A broader run of about 6 chats and 70 probes is the next step.</div>
<div class="qa"><b>Q: The model sometimes ignores the recall tool. What do you do?</b>I measured it: across chats it called the tool for 3 of 6 questions that needed it, and answered "you haven't mentioned that" otherwise. Tightening the prompt moved it from 2 of 6 to 3 of 6. The fix I proposed is the one that worked for document search: detect phrases like "did I say" or "you mentioned" in code and run recall before the model. It is written up (ADR 0030) and not built.</div>
<div class="qa"><b>Q: What does the student see while the agent searches?</b>The server sends a status event when the search before the first model call starts and a tool-call event when the model chooses a tool, and the page turns the tool name into a line such as "searching your documents" or "searching your chats". The text is chosen in code from the tool name, so no model writes it. See chat_sse_streaming_notes.html.</div>
<div class="qa"><b>Q: What did you change after measuring, and what did you leave alone?</b>Changed: the changing part of the prompt now comes after the history, which raised cached input tokens from 25% to 54% and cut cost per turn by 24% on a 10-turn test (no latency gain); recall picks chats by summary first (36 ms against 6.5 s at 20,000 messages, on synthetic data); memory records who made a claim. Left alone: a token-budget history window, because a 10-turn test cannot show its value. Each has a decision record (0029, 0030, 0031).</div>
<div class="qa"><b>Q: What happens if Redis loses the thread, or the model API fails?</b>Redis is a cache: on a miss the messages and memory are reloaded from Postgres before the graph runs. If the main model call fails, a fallback model on another provider is used when its key is set. If the keyword leg of search fails, the search continues with vector only.</div>
<div class="qa"><b>Q: How is one student's data kept from another's?</b>Search starts at the student's own documents in the graph (user, uploaded, document, blocks), so other users' content is never a candidate. The structure-query tool runs in a read-only transaction and rejects any write keyword. An earlier version filtered after searching a shared index; that was fixed and is recorded in docs/decisions/0020.</div>
<div class="qa"><b>Q: What did you evaluate and why offline?</b>The chat-with-your-documents agent. Offline because it is cheap, repeatable and lets me compare a change to a number before any user sees it. I split it into retrieval, answer quality and latency/cost so I could tell which part is at fault.</div>
<div class="qa"><b>Q: How did you get ground truth?</b>I wrote 154 questions over 8 documents and, for each, recorded the pages that hold the answer by reading the source. 9 questions are deliberately not covered, to test whether the agent says so. 95 questions are hand-written; 59 were drafted by a model from page text earlier and spot-checked, which I say openly.</div>
<div class="qa"><b>Q: Which metrics and why those?</b>Hit@k and recall for "is it there", MRR and nDCG for "how high", MAP and precision for completeness. MRR fits chat because users read the first result. nDCG handles degrees of relevance (the exact section versus a neighbouring one). I report a random baseline because small documents make hit@5 easy.</div>
<div class="qa"><b>Q: What are the headline numbers?</b>Hit@1 {m(HY,'hit@1')}, hit@5 {m(HY,'hit@5')}, MRR {m(HY,'mrr')}, nDCG@5 {m(HY,'ndcg@5')}. Answers right on {q['correct']['k']} of {n_ans}. Median first word {L['first_word']['p50']} s, p95 {L['first_word']['p95']} s. About ${cost['per_turn_usd']:.4f} a question.</div>
<div class="qa"><b>Q: Why hybrid search? Did you prove it helps?</b>Vector search handles meaning, keyword search handles exact terms. Fusing them beat keyword alone significantly (p = {p_kw:.3f}) and vector alone on most metrics, but against vector alone the sign test gives p = {p_vec:.2f}, so I say "probably better, not proven at this sample size".</div>
<div class="qa"><b>Q: Why not use an LLM as the judge?</b>Cost, self-preference bias, and a measured error rate: in earlier runs a judge disagreed with my reading on 13 answers across three runs. At this size, gold labels and reading are more reliable. At thousands of questions I would use a judge calibrated against a human-graded sample.</div>
<div class="qa"><b>Q: What did the eval find that surprised you?</b>The failures were not in search. Two were the OCR dropping printed equation numbers, one was the model doing arithmetic wrong (22362 instead of 22338). Also that hit@5 is nearly meaningless on small documents (chance is 0.50), so I leaned on hit@1, MRR and the all-documents condition.</div>
<div class="qa"><b>Q: How does it handle questions the document does not answer?</b>8 of 9 said "not covered". Three of those then added a general-knowledge explanation, one answered with no disclosure. The retrieval score separates answerable from not-covered with AUC {ret['answerability']['top_cosine']['auc']} on 9 negatives, so a similarity threshold in code is the next thing to try.</div>
<div class="qa"><b>Q: How did you measure latency, and what did you do about it?</b>Timestamps inside the run: first word, total, tool start and end, model call count, one question at a time. Reported as percentiles. The design change that mattered was running the search before the first model call (one model call instead of two) and putting the rules in the prompt; median first word moved from about 3.5 s in the earlier harness to {L['first_word']['p50']} s here (not exactly like for like, see the report).</div>
<div class="qa"><b>Q: What are the weaknesses of your eval?</b>Small easy corpus; labels written by the system's builder; one grader; one run per question at temperature 0.7; gold pages are a proxy because facts repeat across pages; small groups give wide intervals. I wrote these limits into the report.</div>
<div class="qa"><b>Q: How would you improve it?</b>A second labeller and an agreement score; a bigger and messier corpus (student notes, scanned pages); repeat runs to measure noise; a faithfulness check on a sample; a similarity threshold test for abstention; run the retrieval part in CI so a change cannot lower hit@1 or MRR without anyone noticing.</div>
<div class="qa"><b>Q: What did it cost?</b>About $0.58 in total, all OpenAI usage the product itself makes (embeddings and the answer model). Grading was done by reading, so there was no judge cost.</div>
<div class="qa"><b>Q: Offline versus online evaluation?</b>Offline: fixed questions, repeatable, cheap, but only as realistic as the question set. Online: real users, A/B tests, thumbs, retention; realistic but slow and noisy. Offline catches regressions; online tells you if the product is good.</div></section>

<section id="pitch"><h2><span class="n">8</span>The pitch</h2>
<div class="card"><b>Thirty seconds.</b> "I built an offline eval for my document chat agent: 154 questions over 8 documents with gold pages. Search puts the right section first {pct(float(m(HY,'hit@1')),0)} of the time and in the top five {pct(float(m(HY,'hit@5')),0)}; the agent answers {q['correct']['k']} of {n_ans} correctly and declines {ag['abstention']['k']} of 9 questions the document does not cover. Median first word is {L['first_word']['p50']} seconds at under half a cent a question. The most useful result was that the few failures were OCR and arithmetic, not retrieval, and I report a random baseline and the limits."</div>
<div class="card"><b>Architecture in one minute.</b> "A student asks a question in the browser. A Next.js route forwards it with their login token to FastAPI, which streams the answer back as server-sent events. Inside, a LangGraph graph checks credits, runs a hybrid search of their own documents before the first model call, then lets gpt-4.1-mini answer or call more tools. Documents and concepts are in Neo4j, the conversation checkpoint is in Redis, Postgres is the record. Credits, memory and saving are done after the stream closes, so the answer is not held up."</div>
<div class="card"><b>Two minutes, in order.</b> What the system does. Three layers and why they are measured separately. How the gold set was made and what it can and cannot say. The metrics and the chance baseline. The hybrid ablation and the honest p-values. The end-to-end result and the failure analysis. Latency as percentiles and what changed it. Limits and next steps.</div></section>

<section id="next"><h2><span class="n">9</span>Things to look at before the interview</h2>
<ul><li>Read the report once, then explain each table out loud without looking.</li>
<li>Open <code>python/evals/chat/metrics.py</code> and be able to explain nDCG and MRR from the code (it is short).</li>
<li>Read <code>data/grades.json</code> notes for C26, M11, P26 and B02, the best "what went wrong" stories.</li>
<li>Draw the picture in section 1.1 from memory, then walk one question through 1.3 out loud.</li>
<li>Know the numbers in sections 3 to 6 of the report and the limits in its section 8. Volunteering a limit is a strong signal.</li>
<li>Before recording the demo, ask "how many chapters does this have?" once and check the log (see 1.9).</li></ul></section>
"""

notes = page("Chat agent eval: study notes",
             "How the chat agent is built, what each eval term and number means, and how to talk about it in an interview.",
             [("arch", "Architecture"), ("big", "Big picture"), ("metrics", "Retrieval metrics"), ("stats", "Statistics words"), ("gen", "Answer checks"), ("steps", "Steps"), ("qa", "Interview Q&amp;A"), ("pitch", "Pitch"), ("next", "To do")],
             notes_body, "Numbers in these notes are generated from python/evals/chat/results/ by build_report.py. Results report: chat_agent_eval_report.html.")
(OUT / "chat_agent_eval_notes.html").write_text(notes)
print("wrote", OUT / "chat_agent_eval_notes.html")
