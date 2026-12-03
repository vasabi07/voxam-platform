# Mock exam: AI Engineering Fundamentals

A non-CLAT voice exam for taking a mock run and recording traces. 8 questions, 15 minutes, English.
The paper is `mock_exam_ai_engineering.json` (loaded for the account with
`python/scripts/seed_custom_exam.py`). The examiner reads each question, then probes; it never
reveals the answer. This file is the answer key, so read it after the run, not during.

How it will go: 5 multiple choice (pick a letter, then explain why), 3 spoken long answers.
Probe limits by Bloom level: remember 1, understand 2, apply 2, analyze and evaluate 3.

| # | Type | Bloom | Difficulty | Answer |
|---|---|---|---|---|
| 1 | MCQ | remember | basic | B |
| 2 | MCQ | understand | basic | C |
| 3 | MCQ | remember | basic | A |
| 4 | MCQ | apply | intermediate | D |
| 5 | MCQ | analyze | intermediate | B |
| 6 | Long | apply | intermediate | key points |
| 7 | Long | analyze | advanced | key points |
| 8 | Long | evaluate | advanced | key points |

## 1. Retrieval step (MCQ, remember)
In a retrieval-augmented generation system, what is the main job of the retrieval step?
- A. To make the model's weights larger so that it remembers more.
- **B. To fetch relevant passages from your own documents and give them to the model, so the answer is grounded in them.**
- C. To translate the user's question into another language before answering.
- D. To store the final answer so the model never has to answer the same question twice.

Key points: fetches relevant passages from your own data at question time; gives the model that text so the answer is grounded; reduces hallucination and lets the answer point to a source.
Good spoken answer: "B. The model does not know my documents, so retrieval finds the relevant passages and puts them in the prompt. The answer is then based on that text, which cuts hallucination and lets me cite where it came from."

## 2. Hybrid search (MCQ, understand)
Why combine keyword search with vector search, instead of using vector search alone?
- A. Vector search cannot run on more than one document.
- B. Keyword search is always more accurate, so vectors are only a backup.
- **C. Keyword search catches exact terms such as names and section numbers that embeddings blur, while vectors catch meaning, so together they cover both.**
- D. It removes the need to split documents into chunks.

Key points: vectors match meaning but blur exact terms such as names, IDs and section numbers; keyword search matches exact words; fuse the two rankings (for example reciprocal rank fusion).
Good answer: "C. Embeddings are good at meaning but a case name or a section number can get blurred. Keyword search catches those exactly. I run both and merge the rankings with reciprocal rank fusion."

## 3. LangGraph checkpointer (MCQ, remember)
What does a LangGraph checkpointer give you?
- **A. It saves the graph's state after each step for a thread, so a conversation can be resumed later.**
- B. It automatically rewrites your prompts to make them shorter.
- C. It replaces the vector database.
- D. It makes the model answer faster by skipping tokens.

Key points: state saved after each step, per thread; a conversation resumes after a restart or long gap; stored in Redis or Postgres.
Good answer: "A. After every step the state is saved under a thread id, so the next message continues the same conversation, even after a restart. I use Redis as the store."

## 4. Blocking call in async code (MCQ, apply)
Your FastAPI endpoint is declared async def, and inside it you call a slow synchronous database function. What happens, and what is the fix?
- A. Nothing: FastAPI runs every async endpoint in its own thread.
- B. It crashes with a syntax error, because sync and async code cannot be mixed.
- C. It speeds up, because synchronous calls skip the queue.
- **D. It blocks the event loop so other requests wait; run it in a worker thread or use an async client.**

Key points: a sync call inside async code blocks the event loop; other requests, and the audio in a voice agent, stall; fix with asyncio.to_thread or an async client.
Good answer: "D. While the sync call runs, the event loop cannot serve anything else. In my voice agent that stalled other sessions and even its own audio, so I moved those calls into threads."

## 5. Cutting voice latency (MCQ, analyze)
A voice agent takes about 3.2 seconds to reply. Measured: about 1.1 s deciding the student has finished speaking, 1.2 s for the model, 0.4 s for speech synthesis, 0.5 s for the return path. What is the best first move?
- A. Switch to the largest model available.
- **B. Move work the reply does not need, such as updating a running summary, to after the reply, and tune the end-of-turn threshold.**
- C. Remove speech synthesis and show text only.
- D. Cache every model answer so questions never reach the model.

Key points: measure each hop first; take work off the critical path; tune the end-of-turn threshold (about a third of the wait); a bigger model would make the 1.2 s step slower.
Good answer: "B. I measured every hop first. The summary used to run before the reply, so I moved it after. And the end-of-turn threshold was a third of the wait, so I tuned that. A bigger model would only make the model step slower."

## 6. Evaluating retrieval without an LLM judge (long answer, apply)
Suppose you built a document question-answering system. How would you measure whether retrieval works, without using another language model as the judge?

Key points: hand-labelled gold pages or chunks for each test question; hit at 1 and in the top five; a chance baseline and confidence intervals; questions the documents cannot answer, to check it declines.
Good answer: "I wrote 154 questions with the correct page labelled by hand. Then I check whether that page ranks first and in the top five: 82.8% and 98.6% in my runs. I compare against a chance baseline with bootstrap intervals so I do not over-read small differences, and I include questions the documents cannot answer to check it declines."

## 7. Keeping a fast model on script (long answer, analyze)
A fast language model runs a spoken exam, but it sometimes invents tool calls and hints at the answer. Without relying only on the prompt, how would you keep the exam safe and on script?

Key points: code owns the state and the model only writes words; hard guards (block advancing before a probe, cap probes per question); check the reply before it is spoken and swap in a safe fallback; measure rule breaks over many replies and keep a backup model.
Good answer: "I let code decide what happens and the model only decides what to say. The advance tool is blocked until at least one probe has been asked, probes are capped by Bloom level, and every reply is checked for the answer or key points before it is spoken. I counted rule breaks across hundreds of replies per model, and I keep a backup model."

## 8. Workflow versus agent (long answer, evaluate)
What is the difference between an LLM workflow and an agent, and which would you use to generate a question paper from a set of documents? Why?

Key points: a workflow is a fixed path of steps in code with the model inside some steps; an agent lets the model choose the next action and tools in a loop; use a workflow when the steps are known, since it is cheaper and easier to test; question paper generation is a workflow with one model step (the planner), and code enforces the quotas.
Good answer: "In a workflow I write the path: fetch, plan, fetch content, group, store. The model is only used inside a step. In an agent the model decides what to do next in a loop. For a question paper the steps never change, so I use a workflow: cheaper, predictable and testable. The one model step is the planner, and code enforces the weak-concept quota afterwards."

## After the run
- The correction report scores each answer as the option picked (up to 0.5) plus reasoning quality (up to 0.5), then totals by Bloom level and difficulty in code.
- A correct letter with no reasoning caps at 0.5, so explain why out loud.
- If the first probe is "why did you choose that?", answer with a reason, not the option text.
