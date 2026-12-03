"""Unit tests for agents/thread_memory.py: delta merge, rendering, the id boundary, and the update
call with a stub model (no API calls)."""

from datetime import date

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from agents import thread_memory as tm
from agents.thread_memory import Check, Fact, KeyPoint, MemoryDelta


def turn(n: int) -> list:
    return [HumanMessage(content=f"q{n}", id=f"h{n}"), AIMessage(content=f"a{n}", id=f"a{n}")]


class TestMerge:
    def test_first_merge(self):
        d = MemoryDelta(student_facts=[Fact(key="name", value="Priya", msg_id="h1")],
                        checks=[Check(claim="medulla controls balance", verdict="wrong",
                                      correction="cerebellum does; medulla controls involuntary actions", msg_id="h3")],
                        key_points=[KeyPoint(key="plant responses (list)", value="1) without growth 2) growth")],
                        topics=["cerebellum", "medulla"], narrative="Priya is revising.")
        m = tm.merge_memory(None, d, source_ids=["h1", "h3"], day="2026-11-27")
        assert m["student_facts"][0] == {"key": "name", "value": "Priya", "msg": "h1", "date": "2026-11-27"}
        assert m["checks"][0]["verdict"] == "wrong" and m["checks"][0]["msg"] == "h3"
        assert m["key_points"][0]["msg"] == "h3"  # unknown msg_id falls back to the last folded turn
        assert m["narrative"] == "Priya is revising."

    def test_fact_updates_by_key_not_duplicated(self):
        m = tm.merge_memory(None, MemoryDelta(student_facts=[Fact(key="Exam date", value="12 March")], narrative="x"),
                            source_ids=["h1"], day="d1")
        m = tm.merge_memory(m, MemoryDelta(student_facts=[Fact(key="exam  date", value="14 March")], narrative="y"),
                            source_ids=["h5"], day="d2")
        assert len(m["student_facts"]) == 1
        assert m["student_facts"][0]["value"] == "14 March" and m["student_facts"][0]["date"] == "d2"

    def test_model_cannot_drop_old_items(self):
        m = tm.merge_memory(None, MemoryDelta(checks=[Check(claim="a", verdict="wrong")], narrative="x"),
                            source_ids=["h1"], day="d")
        m = tm.merge_memory(m, MemoryDelta(narrative="new summary"), source_ids=["h2"], day="d")
        assert len(m["checks"]) == 1  # an empty delta keeps everything

    def test_duplicate_check_ignored(self):
        d = MemoryDelta(checks=[Check(claim="Hormones are faster", verdict="wrong")], narrative="x")
        m = tm.merge_memory(None, d, source_ids=["h1"], day="d")
        m = tm.merge_memory(m, d, source_ids=["h2"], day="d")
        assert len(m["checks"]) == 1

    def test_pending_resolved_by_name(self):
        m = tm.merge_memory(None, MemoryDelta(pending=["Offered a quiz on hormones"], narrative="x"),
                            source_ids=["h1"], day="d")
        m = tm.merge_memory(m, MemoryDelta(resolved=["offered a quiz on hormones."], narrative="y"),
                            source_ids=["h2"], day="d")
        assert m["pending"] == []

    def test_empty_narrative_keeps_old(self):
        m = tm.merge_memory(None, MemoryDelta(narrative="old"), source_ids=["h1"], day="d")
        m = tm.merge_memory(m, MemoryDelta(narrative="  "), source_ids=["h2"], day="d")
        assert m["narrative"] == "old"

    def test_caps_drop_oldest(self):
        m = None
        for i in range(tm.CAPS["checks"] + 5):
            m = tm.merge_memory(m, MemoryDelta(checks=[Check(claim=f"c{i}", verdict="correct")], narrative="n"),
                                source_ids=[f"h{i}"], day="d")
        assert len(m["checks"]) == tm.CAPS["checks"]
        assert m["checks"][-1]["claim"] == f"c{tm.CAPS['checks'] + 4}"


class TestRender:
    def test_render(self):
        m = tm.merge_memory(None, MemoryDelta(
            goal="Board exam revision", student_facts=[Fact(key="exam", value="12 March")],
            checks=[Check(claim="medulla controls balance", verdict="wrong", correction="cerebellum")],
            key_points=[KeyPoint(key="plant responses", value="1) a 2) b")], pending=["quiz offered"],
            narrative="Summary text."), source_ids=["h1"], day="2026-11-27")
        out = tm.render_memory(m)
        assert "About the student: exam: 12 March" in out
        assert '- WRONG: "medulla controls balance" -> cerebellum (2026-11-27)' in out
        assert "plant responses: 1) a 2) b" in out
        assert "Open items: quiz offered" in out
        assert out.endswith("Summary: Summary text.")

    def test_a_relayed_claim_keeps_who_said_it(self):
        d = MemoryDelta(checks=[Check(claim="insulin is made by the thyroid", verdict="wrong", correction="the pancreas",
                                      by="the student's friend"),
                                Check(claim="medulla controls balance", verdict="wrong", correction="the cerebellum")],
                        narrative="x")
        m = tm.merge_memory(None, d, source_ids=["h1"], day="d")
        assert m["checks"][0]["by"] == "the student's friend"
        assert "by" not in m["checks"][1]                         # the student's own claim stays as before
        text = tm.render_memory(m)
        assert "WRONG (said by the student's friend, not the student): \"insulin is made by the thyroid\"" in text
        assert 'WRONG: "medulla controls balance"' in text

    def test_old_memory_without_by_still_renders(self):
        old = {**tm.empty_memory(), "checks": [{"claim": "a", "verdict": "wrong", "correction": "b", "topic": "", "date": "d"}]}
        assert 'WRONG: "a" -> b' in tm.render_memory(old)

    def test_render_empty(self):
        assert tm.render_memory(None) == ""
        assert tm.render_memory(tm.empty_memory()) == ""

    def test_legacy_summary(self):
        assert tm.render_memory(tm.legacy_memory("Old free-text summary.")) == "Summary: Old free-text summary."
        assert tm.legacy_memory(None) is None


class TestBoundary:
    def test_pending_turns_after_id(self):
        msgs = turn(1) + turn(2) + turn(3)
        assert [t[0].id for t in tm.pending_turns(msgs, "h1")] == ["h2", "h3"]
        assert [t[0].id for t in tm.pending_turns(msgs, None)] == ["h1", "h2", "h3"]

    def test_unknown_boundary_refolds_everything(self):
        # e.g. a legacy thread; duplicates are absorbed by the merge
        assert len(tm.pending_turns(turn(1) + turn(2), "missing")) == 2

    def test_should_update_every_two_turns(self):
        assert not tm.should_update_memory(turn(1), None)
        assert tm.should_update_memory(turn(1) + turn(2), None)
        assert not tm.should_update_memory(turn(1) + turn(2) + turn(3), "h2")


class _StubStructured:
    def __init__(self, result=None, exc=None):
        self.result, self.exc, self.prompt = result, exc, None

    async def ainvoke(self, msgs):
        self.prompt = msgs[0].content
        if self.exc:
            raise self.exc
        return self.result


class _StubLLM:
    def __init__(self, structured):
        self.structured = structured

    def with_structured_output(self, schema, method=None):
        assert schema is MemoryDelta and method == "json_schema"
        return self.structured


class TestUpdate:
    @pytest.mark.asyncio
    async def test_update_success_moves_boundary(self):
        s = _StubStructured(MemoryDelta(student_facts=[Fact(key="name", value="Priya", msg_id="h1")], narrative="n"))
        mem, boundary, err = await tm.update_memory(_StubLLM(s), None, [turn(1), turn(2)], today=date(2026, 11, 27))
        assert err is None and boundary == "h2"
        assert mem["turns_folded"] == 2
        assert "[h1] Student: q1" in s.prompt and "Today is 2026-11-27" in s.prompt

    @pytest.mark.asyncio
    async def test_update_failure_keeps_state(self):
        old = tm.legacy_memory("kept")
        s = _StubStructured(exc=RuntimeError("boom"))
        mem, boundary, err = await tm.update_memory(_StubLLM(s), old, [turn(1), turn(2)])
        assert mem is old and boundary is None and "boom" in err

    @pytest.mark.asyncio
    async def test_backlog_is_chunked(self):
        s = _StubStructured(MemoryDelta(narrative="n"))
        turns = [turn(i) for i in range(tm.MAX_TURNS_PER_UPDATE + 5)]
        _, boundary, _ = await tm.update_memory(_StubLLM(s), None, turns)
        assert boundary == f"h{tm.MAX_TURNS_PER_UPDATE - 1}"


def test_key_point_is_capped():
    d = MemoryDelta(key_points=[KeyPoint(key="long", value="x" * 900)], narrative="n")
    m = tm.merge_memory(None, d, source_ids=["h1"], day="d")
    assert len(m["key_points"][0]["value"]) == tm.KEY_POINT_MAX_CHARS
