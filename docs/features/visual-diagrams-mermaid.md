# Feature: Visual Diagrams (Mermaid) — v1

## Overview

Add Mermaid diagram support across the Voxam platform. Diagrams are generated during ingestion, stored on question nodes in Neo4j, sent via data channel during exams, and available as a tool for the learn agent to generate on-the-fly.

**Inspiration:** FeynmanAI (Anthropic hackathon) — AI that draws on a whiteboard while teaching. We achieve a similar effect using Mermaid syntax (text → SVG) instead of a full canvas SDK, keeping complexity low.

---

## Architecture

```
┌─────────────────────────────────────────────────────┐
│                  INGESTION PIPELINE                 │
│                                                     │
│  Content Block → LLM generates questions            │
│                  ↓                                  │
│  For each question: LLM also generates a            │
│  mermaid_diagram IF the concept benefits             │
│  from visual explanation                            │
│                  ↓                                  │
│  Stored on QuestionSet node in Neo4j                │
│  as `diagrams` JSON field                           │
└─────────────────────────────────────────────────────┘
                      ↓
┌─────────────────────────────────────────────────────┐
│                   EXAM AGENT                        │
│                                                     │
│  Question has diagram? → send via data channel      │
│  alongside question text + options                  │
│  → Frontend renders Mermaid to SVG                  │
│  → Shown during correction/explanation phase        │
└─────────────────────────────────────────────────────┘
                      ↓
┌─────────────────────────────────────────────────────┐
│                   LEARN AGENT                       │
│                                                     │
│  Has `draw_diagram` tool                            │
│  → When explaining a concept, decides if visual     │
│    aids help                                        │
│  → Generates Mermaid syntax on the fly              │
│  → Sends via data channel → Frontend renders        │
│                                                     │
│  Can also use pre-generated diagrams from Neo4j     │
│  when discussing questions that already have them   │
└─────────────────────────────────────────────────────┘
```

---

## Implementation Plan

### 1. Question Model — Add `mermaid_diagram` field

**File:** `python/ingestion_workflow.py`

Add optional field to the `Question` class:

```python
class Question(BaseModel):
    # ... existing fields ...

    # Visual aid
    mermaid_diagram: Optional[str] = Field(
        default=None,
        description="Mermaid diagram syntax for visual explanation of this concept"
    )
    diagram_caption: Optional[str] = Field(
        default=None,
        description="Short caption explaining what the diagram shows"
    )
```

### 2. Ingestion Pipeline — Generate diagrams during question creation

**File:** `python/ingestion_workflow.py` → `_generate_questions()`

Update the LLM prompt in question generation to also produce a Mermaid diagram when the concept is visual:

```
For each question, if the concept benefits from a visual explanation
(processes, comparisons, hierarchies, cause-effect, timelines),
generate a Mermaid diagram using flowchart, sequence, or mindmap syntax.

Not every question needs a diagram. Skip for pure recall/definition questions.
Focus on: processes, relationships, comparisons, and scientific concepts.
```

**Subjects that benefit most:**
- Physics: force diagrams, motion, circuits
- Chemistry: reaction pathways, periodic trends
- Biology: processes (photosynthesis, cell division), classification
- Math: geometric relationships, function graphs (limited)
- Legal reasoning (CLAT): argument flow, case hierarchy
- History/Civics: timelines, governance structures

### 3. Neo4j Storage — Update QuestionSet node creation

**File:** `python/ingestion_workflow.py` → `_create_question_set()`

The QuestionSet node stores questions as a JSON blob. The `mermaid_diagram` and `diagram_caption` fields will be included naturally since they're part of the Question model serialization. No schema change needed — it's already JSON.

### 4. Exam Agent — Send diagram via data channel

**File:** `python/agents/realtime_exam.py`

When sending a question via `send_data_message(room, "question", ...)`, include the diagram if present:

```python
# In the question sending logic
await send_data_message(room, "question", final_response, response_options)

# Becomes:
question_data = {
    "text": final_response,
    "options": response_options,
    "diagram": current_question.get("mermaid_diagram"),  # new
    "diagram_caption": current_question.get("diagram_caption"),  # new
}
await send_data_message(room, "question", question_data)
```

**When to show the diagram:**
- NOT when asking the question (don't give away the answer)
- YES during correction/explanation (after student answers)
- The frontend decides: show diagram after the agent provides feedback

### 5. Learn Agent — `draw_diagram` tool

**File:** `python/agents/realtime_learn_streaming.py`

Add a tool the learn agent can call:

```python
async def draw_diagram(room, mermaid_syntax: str, caption: str):
    """Send a Mermaid diagram to the frontend for rendering."""
    await send_data_message(room, "diagram", {
        "mermaid": mermaid_syntax,
        "caption": caption,
    })
```

The learn agent's system prompt gets updated to know it can draw:

```
You have a draw_diagram tool. When explaining a concept that benefits
from a visual (processes, comparisons, hierarchies), generate a Mermaid
diagram and call draw_diagram. Keep diagrams simple — max 6-8 nodes.
```

### 6. Frontend — Render Mermaid diagrams

**Package:** `npm install react-mermaid2` (or raw `mermaid` library)

**Component:** New `<DiagramDisplay />` component

```tsx
// components/DiagramDisplay.tsx
import Mermaid from 'react-mermaid2';

function DiagramDisplay({ syntax, caption }) {
    if (!syntax) return null;
    return (
        <div className="diagram-container">
            <Mermaid chart={syntax} />
            {caption && <p className="diagram-caption">{caption}</p>}
        </div>
    );
}
```

**Integration points:**
- Exam room page: listen for `"diagram"` data channel messages
- Learn mode page: same listener
- Already have data channel infrastructure — just a new message type

---

## Data Channel Message Types (updated)

| Type | Payload | Used By |
|------|---------|---------|
| `"question"` | text, options | Exam agent (existing) |
| `"instruction"` | text | Both agents (existing) |
| `"warning"` | text | Exam agent (existing) |
| `"diagram"` | mermaid, caption | Both agents (NEW) |
| `"topic_loaded"` | topic data | Learn agent (existing) |

---

## Example Diagrams by Subject

### Physics — Newton's Third Law
```mermaid
flowchart LR
    A["Object A"] -->|"Action Force"| B["Object B"]
    B -->|"Reaction Force"| A
```

### Biology — Photosynthesis
```mermaid
flowchart TD
    A["Sunlight + Water + CO2"] --> B["Chloroplast"]
    B --> C["Glucose + O2"]
    B --> D["Light Reaction"]
    B --> E["Calvin Cycle"]
    D --> E
```

### CLAT — Legal Reasoning Flow
```mermaid
flowchart TD
    A["Fact Pattern"] --> B{"Issue Identified?"}
    B -->|Yes| C["Apply Rule"]
    B -->|No| D["Re-read facts"]
    C --> E["Conclusion"]
```

---

## What This Does NOT Include (Phase 2)

- **tldraw/Excalidraw whiteboard** — full freehand drawing canvas
- **Interactive diagrams** — student can manipulate the diagram
- **Diagram-based questions** — "Complete this flowchart" type questions
- **Math graphs** — Mermaid can't do coordinate geometry (need Chart.js or similar)

---

## Priority & Effort

| Task | Effort | Priority |
|------|--------|----------|
| Add `mermaid_diagram` to Question model | 30 min | P0 |
| Update ingestion prompt to generate diagrams | 1 hr | P0 |
| Neo4j storage (automatic, no change needed) | 0 | — |
| Exam agent: send diagram via data channel | 1 hr | P0 |
| Learn agent: `draw_diagram` tool | 1 hr | P1 |
| Frontend: `<DiagramDisplay />` component | 2 hr | P0 |
| Frontend: data channel listener for `"diagram"` | 30 min | P0 |

**Total estimate: ~6 hours of implementation**
