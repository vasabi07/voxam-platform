"""Tests for the legacy agents/realtime_learn.py (archived 2026-10-22).

Moved out of tests/behavior/test_state_restoration.py with the module they
test. The live learn agent is agents/realtime_learn_streaming.py, which
greets from its participant_connected handler and has no trigger_greeting.
Not collected by pytest (testpaths = ["tests"]).
"""


class TestRealtimeLearnIntegration:
    """Integration tests for realtime_learn.py state handling."""

    def test_process_transcript_restores_state(self):
        """Test that process_complete_transcript uses restored state."""
        import inspect
        from agents import realtime_learn

        source = inspect.getsource(realtime_learn)

        # Check for state restoration code
        assert "get_state(config)" in source, "Missing get_state call in realtime_learn.py"
        assert "current_topic_index = saved_state.values.get" in source or \
               'current_topic_index = saved_state.values.get("current_topic_index"' in source, \
               "Missing current_topic_index restoration"

        print("✅ realtime_learn.py contains state restoration code")

    def test_trigger_greeting_exists(self):
        """Test that trigger_greeting function exists."""
        from agents import realtime_learn
        import inspect

        source = inspect.getsource(realtime_learn)

        assert "async def trigger_greeting" in source, "Missing trigger_greeting function"
        assert "[SESSION_START]" in source, "Missing SESSION_START marker"
        assert "greeting_sent = True" in source, "Missing greeting_sent flag"

        print("✅ realtime_learn.py contains greeting fix")


class TestParticipantConnectedHandlerLegacy:
    def test_learn_has_participant_connected_handler(self):
        """Verify learn agent triggers greeting on participant connect."""
        import inspect
        from agents import realtime_learn

        source = inspect.getsource(realtime_learn)

        assert "@room.on(\"participant_connected\")" in source or \
               '@room.on("participant_connected")' in source, \
               "Missing participant_connected handler"
        assert "trigger_greeting()" in source, "Missing trigger_greeting call"

        print("✅ realtime_learn.py triggers greeting on participant connect")
