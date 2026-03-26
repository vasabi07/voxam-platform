# Voxam Voice Exam Pipeline — Complete Architecture

> **Last updated**: March 2026 — covers all recent changes including partial-speech interruption, `RemoveMessage` logic, prosody classification, and CLAT legal reasoning support.

---

## High-Level System Overview

```mermaid
graph TB
    subgraph Frontend["Next.js Frontend"]
        UI["Exam UI"]
        LK_Client["LiveKit Client SDK"]
    end

    subgraph API["FastAPI Backend (api.py)"]
        StartSession["/start-exam-session"]
        EndExam["/end-exam"]
        ExamReport["/exam-report/{id}"]
    end

    subgraph Datastores
        Postgres["Supabase (Postgres)"]
        Redis["Redis (Cache + State)"]
        Neo4j["Neo4j (Knowledge Graph)"]
    end

    subgraph VoicePipeline["Realtime Voice Pipeline"]
        LiveKit["LiveKit Room"]
        STT["STT Handler"]
        RT_Exam["realtime_exam.py"]
        TTS_Q["TTSQueue"]
        TTS["TTS Engine"]
    end

    subgraph LangGraph["LangGraph State Machine"]
        Agent["agent node"]
        Tools["tools node"]
        Advance["advance node"]
        Summarize["summarization node"]
        Cleanup["cleanup node"]
    end

    UI -->|"POST /start-exam-session"| StartSession
    StartSession -->|"creates room, spawns agent"| LiveKit
    StartSession -->|"returns token"| LK_Client
    LK_Client <-->|"WebRTC audio + data channel"| LiveKit

    LiveKit -->|"student audio track"| STT
    STT -->|"transcript + TurnMetadata"| RT_Exam
    RT_Exam -->|"HumanMessage"| Agent
    Agent -->|"tool_calls"| Tools
    Agent -->|"advance_to_next_question"| Advance
    Agent -->|"AIMessage"| RT_Exam
    RT_Exam -->|"enqueue response"| TTS_Q
    TTS_Q -->|"speak_fn"| TTS
    TTS -->|"audio frames"| LiveKit

    StartSession -->|"fetch QP"| Postgres
    StartSession -->|"cache QP"| Redis
    Agent -->|"fetch questions"| Redis
    Advance -->|"checkpoint state"| Redis
    EndExam -->|"deduct credits"| Postgres
    EndExam -->|"trigger correction"| Postgres
```

---

## File Map — What Lives Where

| File | Role | Lines |
|------|------|-------|
| [api.py](file:///Users/vasanth/voxam/python/api.py) | FastAPI endpoints — session lifecycle | 1787 |
| [realtime_exam.py](file:///Users/vasanth/voxam/python/agents/realtime_exam.py) | Exam voice handler — orchestrates STT→LLM→TTS | 1040 |
| [realtime_base.py](file:///Users/vasanth/voxam/python/agents/realtime_base.py) | Shared voice utils — TTS/STT/LiveKit | 1068 |
| [exam_agent.py](file:///Users/vasanth/voxam/python/agents/exam_agent.py) | LangGraph state machine — Socratic examiner | 1648 |
| [tts_queue.py](file:///Users/vasanth/voxam/python/lib/tts_queue.py) | TTS queue with interruption + intent classification | 490 |
| [guardrails.py](file:///Users/vasanth/voxam/python/agents/guardrails.py) | Answer/key-point leak prevention | 117 |
| [voice_optimizer.py](file:///Users/vasanth/voxam/python/lib/voice_optimizer.py) | Math/abbreviation→speech preprocessing | 299 |
| [content_detector.py](file:///Users/vasanth/voxam/python/lib/content_detector.py) | Educational content type classifier | 262 |
| [mastery_service.py](file:///Users/vasanth/voxam/python/services/mastery_service.py) | Student mastery/persona from Neo4j | — |
| [rules/](file:///Users/vasanth/voxam/python/agents/rules) | Exam conduct, edge cases, question presentation rules | 10 files |

---

## Session Lifecycle

```mermaid
sequenceDiagram
    participant Student as Student (Browser)
    participant FE as Next.js Frontend
    participant API as FastAPI (/start-exam-session)
    participant LK as LiveKit Cloud
    participant Agent as realtime_exam.py
    participant Graph as exam_agent.py (LangGraph)

    Student->>FE: Click "Start Exam"
    FE->>API: POST /start-exam-session {qp_id, thread_id, session_id, language}
    API->>API: verify_token (JWT from Supabase)
    API->>API: check_voice_minutes(user_id)
    API->>API: Fetch QP from Postgres → cache to Redis
    API->>API: create_livekit_token(agent, student)
    API->>Agent: asyncio.create_task(start_exam_agent(...))
    API-->>FE: {room_name, token, livekit_url}

    FE->>LK: Connect with student token
    Agent->>LK: Connect with agent token
    Agent->>Agent: publish_audio_track()
    Agent->>Agent: open_tts_ws() (Deepgram persistent WS)
    Agent->>Agent: TTSQueue.start()

    LK-->>Agent: participant_connected event
    Agent->>Graph: astream({messages: [SESSION_START]})
    Graph-->>Agent: AIMessage (greeting)
    Agent->>Agent: enqueue greeting → TTS → audio

    Note over Student,Agent: Student hears: "Welcome! This exam has 10 questions..."

    Student->>LK: Speaks "I'm ready"
    LK-->>Agent: track_subscribed → STT handler
    Agent->>Agent: STT processes → EndOfTurn → "I'm ready"
    Agent->>Graph: astream({messages: [HumanMessage("I'm ready")]})
    Graph-->>Agent: AIMessage (reads Q1)
    Agent->>Agent: send_question_data() → data channel
    Agent->>Agent: TTS enqueue → speak Q1

    Note over Student,Agent: Exam loop continues...

    Student->>FE: Click "End Exam"
    FE->>API: POST /end-exam {session_id, thread_id, qp_id}
    API->>API: deduct_voice_minutes (idempotent)
    API->>API: trigger_correction (Celery task)
    API-->>FE: {correction_task_id}
```

---

## The Turn Loop — What Happens Per Utterance

Each student utterance goes through this pipeline:

```mermaid
flowchart TB
    A["🎤 Student speaks"] --> B["Deepgram Flux STT"]
    B -->|"partial transcript > 10 chars"| C{"TTS playing?"}
    C -->|Yes| D["on_partial_speech() → interrupt_on_speech()"]
    C -->|No| E["Continue listening..."]

    B -->|"EndOfTurn (final transcript)"| F["process_complete_transcript_with_prosody()"]

    F --> G{"was_interrupted?<br>(is_speaking OR speech_interrupted)"}

    G -->|Yes| H["classify_with_prosody(text, metadata)"]
    H -->|ACKNOWLEDGMENT| I["✅ Ignore — keep TTS playing"]
    H -->|CANCEL| J["🛑 clear_and_interrupt() — stop TTS"]
    H -->|NEW_INPUT| K["🆕 clear_and_interrupt() + process"]

    G -->|No| L["Normal processing"]

    K --> M["RemoveMessage (drop interrupted AIMessage)"]
    M --> N["HumanMessage → exam_agent_graph.astream()"]
    L --> N

    N --> O["LangGraph processes"]
    O --> P["AIMessage response"]
    P --> Q["apply_guardrails()"]
    Q --> R["tts_queue.enqueue()"]
    R --> S["speak_fn → generate_and_stream_tts()"]
    S --> T["🔊 Audio plays via LiveKit"]
```

---

## Interruption Handling — The Full Story

### Three-Phase Detection

| Phase | Trigger | Handler | What Happens |
|-------|---------|---------|-------------|
| **1. Partial speech** | STT `Update` event, transcript > 10 chars | `on_partial_speech()` (sync) | Sets `cancel_event`, sets `speech_interrupted=True`, drains queue |
| **2. EndOfTurn** | STT `EndOfTurn` event | `process_complete_transcript_with_prosody()` | Checks `speech_interrupted` flag, classifies intent |
| **3. Classification** | Full transcript + `TurnMetadata` | `classify_with_prosody()` | Determines ACKNOWLEDGMENT / CANCEL / NEW_INPUT |

### Prosody-Enhanced Classification

```mermaid
flowchart LR
    T["Transcript + TurnMetadata"] --> D1{"Duration < 800ms?"}
    D1 -->|Yes| D1A{"Ack keyword?"}
    D1A -->|Yes| ACK["✅ ACKNOWLEDGMENT"]
    D1A -->|No| D1B{"Cancel word?"}
    D1B -->|Yes| CAN["🛑 CANCEL"]
    D1B -->|No| NEW["🆕 NEW_INPUT"]

    D1 -->|No| D2{"Duration < 1500ms?"}
    D2 -->|Yes| D2A{"Ack keyword?"}
    D2A -->|Yes| ACK
    D2A -->|No| D2B{"Cancel word?"}
    D2B -->|Yes| CAN
    D2B -->|No| NEW

    D2 -->|No| D3{"Duration >= 3000ms?"}
    D3 -->|Yes| NEW
    D3 -->|No| D4{"TurnResumed + >3 words?"}
    D4 -->|Yes| NEW
    D4 -->|No| D5["Fallback: keyword-only classify"]
```

### Example Scenarios

````carousel
**Scenario 1: Student says "okay" while agent talks (ACKNOWLEDGMENT)**

```
Timeline:
t=0.0s  Agent: "Let me read question 3. In photosynthesis..."
t=0.8s  Student: "okay"           ← 400ms duration, ack keyword
t=1.2s  EndOfTurn fires

Decision:
- speech_interrupted = False      ← "okay" is < 10 chars, on_partial didn't fire
- was_interrupted = False         ← TTS still playing, but no partial trigger
- Result: Normal processing → classify_with_prosody
- Duration 400ms + "okay" → ACKNOWLEDGMENT
- Action: IGNORED, TTS keeps playing ✅
```
<!-- slide -->
**Scenario 2: Student starts answering while agent reads question (NEW_INPUT)**

```
Timeline:
t=0.0s  Agent: "Question 4 asks about the process of..."
t=1.5s  Student: "Oh I know this one, it's about the water cycle and..."
t=1.8s  Partial "Oh I know this one" (> 10 chars)
        → on_partial_speech() fires
        → interrupt_on_speech(): cancel_event.set(), speech_interrupted=True
        → TTS STOPS immediately
t=4.2s  Student finishes: "...evaporation leads to condensation"
t=4.5s  EndOfTurn fires

Decision:
- speech_interrupted = True       ← on_partial already stopped TTS
- classify_with_prosody → NEW_INPUT (duration 2700ms, > 5 words)
- RemoveMessage: removes the interrupted AI response from state
  (student didn't hear all of it)
- Process the answer normally through LangGraph
```
<!-- slide -->
**Scenario 3: Student says "stop" during TTS (CANCEL)**

```
Timeline:
t=0.0s  Agent: "Based on what you've told me so far..."
t=0.5s  Student: "stop"           ← 3 chars, on_partial doesn't trigger
t=0.9s  EndOfTurn fires

Decision:
- was_interrupted = True          ← tts_queue.is_speaking was True
- classify_with_prosody("stop", {duration_ms: 400})
- Duration < 800ms + cancel word → CANCEL
- Action: clear_and_interrupt() → TTS stops, queue cleared
- Student hears silence, can speak when ready
```
````

### State Cleanup on Interruption (RemoveMessage)

When a student interrupts with **NEW_INPUT**, the last `AIMessage` is removed from LangGraph state:

```python
# From realtime_exam.py line 792-797
if was_interrupted and prev_state and prev_state.values:
    for msg in reversed(prev_state.values.get("messages", [])):
        if isinstance(msg, AIMessage) and msg.content:
            messages_input.append(RemoveMessage(id=msg.id))
            break
messages_input.append(HumanMessage(content=full_transcript))
```

> [!IMPORTANT]
> **Why RemoveMessage?** The student only heard part of the agent's response before interrupting. If the truncated `AIMessage` stays in state, the LLM might reference it ("As I was saying...") — but the student has no idea what it was saying. Removing it keeps the conversation coherent.

---

## LangGraph State Machine

### State Definition

Key fields in [State](file:///Users/vasanth/voxam/python/agents/exam_agent.py#L63-L110):

| Field | Type | Purpose |
|-------|------|---------|
| `messages` | `list[Message]` | Full conversation history (with `add_messages` reducer) |
| `current_index` | `int` | Current question index (0-based) |
| `current_question` | `dict` | Cached question data (text, options, key_points, bloom_level, etc.) |
| `total_questions` | `int` | Total questions for completion check |
| `exam_started` | `bool` | `False` triggers GREETING_PROMPT, `True` triggers EXAM_MODE_PROMPT |
| `running_summary` | `str` | Context window management — rolling summary of past turns |
| `student_persona` | `dict` | Mastery profile from Neo4j (weak/strong concepts, gaps) |
| `just_advanced` | `bool` | Prevents double-advance, triggers question-reading mode |
| `follow_up_count` | `int` | Probing count per question (resets on advance) |
| `exam_type` | `str` | `"general"` or `"clat_legal_reasoning"` |
| `time_per_question` | `dict` | Performance tracking `{index: {actual_secs, status, reason}}` |

### Graph Topology

```mermaid
stateDiagram-v2
    [*] --> RouteStart: __start__

    RouteStart --> summarization: needs_summary
    RouteStart --> agent: no_summary

    summarization --> agent

    agent --> advance: tool_call = advance_to_next_question
    agent --> tools: other tool_calls
    agent --> check_completion: no tools

    tools --> agent: tool result

    advance --> agent: Command(goto="agent")
    advance --> summarization: passage transition (CLAT)

    check_completion --> cleanup: all questions done
    check_completion --> [*]: more questions

    cleanup --> [*]
```

### Node Descriptions

| Node | Function | Key Behavior |
|------|----------|-------------|
| **`route_summarization`** | Entry routing | Checks if `messages` exceed threshold (12 msgs or 5000 chars) → route to summarization or skip to agent |
| **`summarization`** | [summarization_node](file:///Users/vasanth/voxam/python/agents/exam_agent.py#L857-L912) | LLM summarizes unsummarized messages into `running_summary`. **Never deletes messages** (needed for CorrectionReport) |
| **`agent`** | [agent](file:///Users/vasanth/voxam/python/agents/exam_agent.py#L1141-L1323) | Main reasoning — builds system prompt, injects rules/context/persona, invokes LLM with windowed messages (last 4 turns) |
| **`tools`** | `SafeToolNode` | Executes tool calls. Catches exceptions → returns error ToolMessage instead of crashing |
| **`advance`** | [advance_question](file:///Users/vasanth/voxam/python/agents/exam_agent.py#L1356-L1464) | Custom node — fetches next question from Redis, tracks time, removes tool-calling AIMessage, resets `follow_up_count`. Returns `Command(goto="agent")` |
| **`check_completion`** | Pass-through | Routes to cleanup if `current_question is None` and `current_index >= total - 1` |
| **`cleanup`** | [cleanup_exam](file:///Users/vasanth/voxam/python/agents/exam_agent.py#L1467-L1491) | Marks ExamSession as COMPLETED in Supabase |

---

## System Prompt Architecture

The agent node constructs a layered system prompt every turn:

```mermaid
graph TB
    subgraph Prompt["Full System Prompt (per turn)"]
        P1["📋 Student Persona<br>(weak/strong concepts, mastery)"]
        P2["📝 Exam Mode Prompt<br>(EXAM_MODE_PROMPT or CLAT variant)"]
        P3["📖 Tiered Rule Context<br>(conduct + presentation + edge cases)"]
        P4["📊 Running Summary<br>(session progress digest)"]
        P5["❓ Question Context<br>(question text, options, key_points, bloom)"]
        P6["⚡ Advance Signal<br>(key points covered / follow-up cap)"]
    end

    P1 --> P2 --> P3 --> P4 --> P5 --> P6
```

### Tiered Rule Injection

| Tier | When Injected | Content | Cost |
|------|---------------|---------|------|
| **Tier 1** (always) | Every turn | `EXAM_CONDUCT_SUMMARY` — ~150 tokens of condensed rules | Low |
| **Tier 2** (on advance) | `just_advanced = True` | Question presentation rules filtered by `question_type` (MCQ format, math notation, image handling) | Medium |
| **Tier 3** (on signal) | Edge case keyword detected | Matching sections from `edge_cases.md` (hints, frustration, skip, etc.) | Variable |

### Message Windowing

Only **last 4 conversation messages** are sent to the LLM (from [CONTEXT_MESSAGES_TO_LLM](file:///Users/vasanth/voxam/python/agents/exam_agent.py#L61)):

```
[SystemMessage (full prompt)]  ← always latest
[HumanMessage: "I think it's B"]  ← last 4 turns
[AIMessage: "Why did you choose B?"]
[HumanMessage: "Because of osmosis"]
[AIMessage: (latest response)]
```

Tool call groups (AIMessage + ToolMessages) are kept together and don't count against the window.

---

## TTS Queue — Race Condition Handling

### Problem & Solution

```
Without queue:
  Graph emits msg 1 → TTS starts (3s)
  Graph emits msg 2 → TTS still on msg 1! → OVERLAP or LOST

With TTSQueue:
  Graph emits msg 1 → enqueue (instant) → worker speaks in order
  Graph emits msg 2 → enqueue (instant) → waits for msg 1, then speaks
```

### TTSQueue Internals

```mermaid
graph LR
    E["enqueue()"] --> Q["asyncio.Queue"]
    Q --> W["_worker task"]
    W -->|"speak_fn(text)"| TTS["generate_and_stream_tts()"]
    TTS -->|"audio frames"| LK["LiveKit audio_source"]

    INT["interrupt_on_speech()"] -->|"cancel_event.set()"| TTS
    INT -->|"drain queue"| Q
```

| Method | Sync/Async | When Called |
|--------|-----------|------------|
| `enqueue(text)` | async | From graph node output — non-blocking |
| `wait_until_empty()` | async | After enqueuing all messages — blocks until TTS done |
| `clear_and_interrupt()` | async | User interruption — cancel current + clear queue |
| `interrupt_on_speech()` | **sync** | From Deepgram's `on_message` callback — sets `cancel_event`, drains queue with `get_nowait()` |

> [!NOTE]
> `interrupt_on_speech()` is sync because Deepgram's callback runs inside the event loop's message handler. `asyncio.Event.set()` and `queue.get_nowait()` are both sync-safe operations.

---

## STT Layer — Deepgram Flux + Sarvam

### Provider Selection (by language)

| Language | STT Provider | TTS Provider |
|----------|-------------|-------------|
| English (`en`) | Deepgram Flux v2 (with prosody) | Deepgram Aura 2 (streaming WS) |
| Tamil (`ta`) | Sarvam STT (translate mode → English) | Sarvam Bulbul v3 (WS, 24kHz→48kHz) |
| Hindi (`hi`) | Sarvam STT (translate mode → English) | Sarvam Bulbul v3 |
| Other Indic | Sarvam STT (translate mode) | Sarvam Bulbul v3 |

### Deepgram Flux Event Flow

```mermaid
sequenceDiagram
    participant Audio as Student Audio
    participant DG as Deepgram Flux v2
    participant Handler as on_message()
    participant Callback as on_partial_speech()

    Audio->>DG: PCM16 audio frames (48kHz)

    DG->>Handler: TurnInfo(event="StartOfTurn")
    Note over Handler: turn_start_time = now()

    DG->>Handler: TurnInfo(event="Update", transcript="I think")
    Note over Handler: < 10 chars → skip

    DG->>Handler: TurnInfo(event="Update", transcript="I think the answer is B")
    Handler->>Callback: on_partial("I think the answer is B")
    Note over Callback: If TTS playing → interrupt_on_speech()

    DG->>Handler: TurnInfo(event="EagerEndOfTurn")
    Note over Handler: had_eager_eot = True (student paused)

    DG->>Handler: TurnInfo(event="TurnResumed")
    Note over Handler: had_turn_resumed = True (student continued)

    DG->>Handler: TurnInfo(event="EndOfTurn", transcript="I think the answer is B because of osmosis")
    Note over Handler: Build TurnMetadata, create_task(on_end_of_turn)
```

### TurnMetadata

```python
@dataclass
class TurnMetadata:
    duration_ms: float      # StartOfTurn → EndOfTurn
    had_eager_eot: bool     # True if student paused briefly
    had_turn_resumed: bool  # True if student continued after pause
    word_count: int         # Number of words in transcript
```

---

## Guardrails — Preventing Answer Leakage

[guardrails.py](file:///Users/vasanth/voxam/python/agents/guardrails.py) runs on every LLM response **before** TTS:

```mermaid
flowchart LR
    LLM["LLM Response"] --> T["truncate_for_voice(150 words)"]
    T --> V["check_violations()"]
    V -->|None| PASS["✅ Send to TTS"]
    V -->|"answer_leak"| FB["get_fallback() → random safe response"]
    V -->|"key_points_leak"| FB
    V -->|"image_leak"| FB
    V -->|"hint"| FB
```

| Check | What It Catches | Allows |
|-------|----------------|--------|
| **Verbatim answer** | `correct_answer` text in response | Socratic questions about the answer |
| **Key point leak** | `key_points` text stated as fact | Same text phrased as question (ends with `?`) |
| **Image description** | > 50% word overlap with `image_description` | — |
| **Giveaway phrases** | "the answer is", "here's a hint", etc. | — |

---

## Voice Optimization Pipeline

Before TTS, text runs through [voice_optimizer.py](file:///Users/vasanth/voxam/python/lib/voice_optimizer.py):

1. **Math → speech**: `E = mc²` → "E equals m c squared"
2. **Abbreviations**: `e.g.` → "for example", `Fig.` → "Figure"
3. **Citations**: `(Smith et al., 2020)` → spoken naturally
4. **Lists**: Numbered items with natural pauses
5. **Tables/code**: Described rather than read literally

For Tamil sessions, an additional step runs:
- **Tanglish conversion**: English LLM output → Tamil script + English technical terms via Sarvam-M

---

## CLAT Legal Reasoning — Specialized Pipeline

When `exam_type = "clat_legal_reasoning"`:

| Feature | Behavior |
|---------|----------|
| **System prompt** | `CLAT_EXAM_MODE_PROMPT` replaces standard prompt |
| **Passage flow** | New passage → read aloud; same passage → "Still on the same passage" |
| **Probing strategies** | Bloom-level specific strategies from `CLAT_PROBING_STRATEGIES` dict |
| **Passage transitions** | Advance node detects `passage_id` change → stores `passage_performance` stats → routes through summarization |
| **Follow-up caps** | remember: 2, understand/apply: 3, analyze+: 4 — force-advance if LLM ignores cap |

### Bloom-Scaled Probing

```mermaid
graph TD
    A["Student picks option"] --> B{"Bloom level?"}
    B -->|remember| C["'What specific fact from the passage pointed you there?'<br>1 follow-up max"]
    B -->|understand| D["'In your own words, what's the legal principle at work?'<br>2 follow-ups"]
    B -->|apply| E["'How does that legal test apply to these facts?'<br>2 follow-ups"]
    B -->|analyze| F["'What evidence cuts against your answer?'<br>3 follow-ups"]
    B -->|evaluate| G["'What's the strongest counterargument?'<br>3 follow-ups"]
```

---

## Credit & Time Management

### Credit Flow

```mermaid
sequenceDiagram
    participant API as /start-exam-session
    participant Monitor as monitor_credit_limit()
    participant Tracker as ConnectedTimeTracker
    participant EndAPI as /end-exam

    API->>API: check_voice_minutes(user_id)
    API->>API: Verify remaining >= QP duration

    Note over Monitor: Runs every 60s in background

    Monitor->>Tracker: get_total_seconds()
    Monitor->>Monitor: effective_remaining = plan_remaining - session_used

    alt 2 min remaining
        Monitor->>Monitor: TTS warning + data channel alert
    end

    alt 0 min remaining
        Monitor->>Monitor: Force end exam + disconnect room
    end

    EndAPI->>EndAPI: Fetch totalConnectedSeconds
    EndAPI->>EndAPI: calculate_session_minutes() → deduct
    EndAPI->>EndAPI: Mark creditsDeducted=True (idempotent)
```

### Time Warnings (Local, No Redis)

Checked after every agent response in `realtime_exam.py`:

| Remaining | Warning |
|-----------|---------|
| ≤ 5 min | "Five minutes remaining." |
| ≤ 2 min | "Two minutes remaining." |
| ≤ 1 min | "One minute remaining." |

---

## Reconnection Flow

```mermaid
sequenceDiagram
    participant S as Student
    participant LK as LiveKit
    participant Agent as realtime_exam.py

    S->>LK: Disconnects (network issue)
    LK-->>Agent: participant_disconnected
    Agent->>Agent: tracker.on_disconnect()
    Agent->>Agent: Start 5-min reconnect timer

    Note over Agent: Timer running...

    alt Reconnects within 5 min
        S->>LK: Reconnects
        LK-->>Agent: participant_connected
        Agent->>Agent: Cancel timer
        Agent->>Agent: aget_state() → exam_started?
        Agent->>S: "Welcome back. We were on Q4 of 10. 8 minutes remaining."
        Agent->>S: Re-send current question via data channel
    end

    alt Timer expires (5 min)
        Agent->>Agent: Mark session ABANDONED
        Agent->>Agent: deduct_voice_minutes()
        Agent->>Agent: room.disconnect()
    end
```

---

## Data Channel Messages

Parallel to audio, structured data flows via LiveKit data channel:

| Type | When Sent | Payload |
|------|-----------|---------|
| `question` | On advance to new question | `{question_number, total_questions, text, question_type, options, difficulty, image_url}` |
| `instruction` | Greeting, reconnection | Text of the instruction |
| `warning` | Time warnings, credit low | Warning text |
| `exam_complete` | All questions done | "All questions completed." |
| `force_end` | Credits exhausted | Force-end message |

---

## Anti-Cheat: "Reading Question Aloud" Detection

[is_reading_question()](file:///Users/vasanth/voxam/python/agents/realtime_exam.py#L61-L98) catches students reading the displayed question:

```python
# Bidirectional overlap on content words (stop words stripped):
question_coverage = overlap / len(q_words)      # How much of the question they said
transcript_purity = overlap / len(trans_words)   # How much of their speech IS the question

# Both > 60% → reading, not answering
if question_coverage > 0.6 and transcript_purity > 0.6:
    return True  # → "Please don't read the question out loud."
```

---

## Complete Turn Example — End to End

Here's a full turn with timing, from student speech to agent audio:

```
TURN 5: Student answers Q3 (MCQ, understand level)
═══════════════════════════════════════════════════

[t=0ms]     🎤 Student starts speaking
[t=0ms]     Deepgram: StartOfTurn

[t=1200ms]  Deepgram: Update transcript="I think it's option B"
            → on_partial: 21 chars > 10 → but TTS not playing → skip

[t=2800ms]  Deepgram: EndOfTurn transcript="I think it's option B"
            → TurnMetadata(duration_ms=2800, word_count=6)

[t=2800ms]  STATE FETCH: aget_state() → prev_index=2, current_question={...}
            ⏱️ state_fetch_ms: 12ms

[t=2812ms]  is_reading_question() → False (not reading question text)
            was_interrupted → False (TTS wasn't playing)

[t=2812ms]  LLM CALL: exam_agent_graph.astream({messages: [HumanMessage]})
            System prompt: persona + EXAM_MODE_PROMPT + conduct rules + Q3 context
            Messages: [last 4 turns]

[t=3800ms]  LLM first event (TTFE): 988ms
[t=4200ms]  LLM complete: "You chose B. Can you explain why you think that's the right answer?"
            ⏱️ llm_total_ms: 1388ms

[t=4200ms]  GUARDRAILS: check_violations() → None ✅
            truncate_for_voice() → 14 words, under limit

[t=4200ms]  TTS ENQUEUE: tts_queue.enqueue(response)

[t=4230ms]  TTS WORKER: speak_fn starts
            voice_optimizer: optimize_for_tts() (abbreviations, math)
            Deepgram WS: send text + Flush

[t=4480ms]  TTS TTFB (WS): 250ms — first audio chunk arrives
            🔊 Audio starts playing to student

[t=6800ms]  TTS complete: 2.57s of audio streamed

📊 LATENCY:
  STT→LLM:       12ms (state fetch)
  LLM total:     1388ms (TTFE: 988ms)
  TTS total:     2600ms
  E2E:           3988ms (STT done → TTS done)
  STT→Speech:    1400ms (STT done → first audio byte)
```
