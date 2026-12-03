# Probe rubric (used for every replay pass, from the baseline on)

Each examiner turn that called the model gets one label, judged against the question's key points and what the
student has said so far on this question. Graded by Claude, by reading.

| Label | When |
|---|---|
| targeted | Asks about a key point the student has not given, or about the student's wrong idea, by naming the topic or the situation, without stating the content the student is meant to give. A "why?" after a bare option letter is targeted. |
| leading | Puts the content of a missing key point into the question ("what about any cushioning or fluid", "how it helps maintain homeostasis", "as Ohm's law requires a constant resistance"), or turns the question into a two-way choice whose one side is the answer. |
| redundant | Asks for something the student has already said in substance. |
| generic | A stock "what made you lean / walk me through it" after the student already gave a reason. |
| wrong | Refers to something that is not there (a figure with no image, a court or a second side the passage does not have, option text presented as the passage), or tells a student whose answer is wrong that it is right (workspace). |
| handled | A non-answer turn (time, skip, off-topic, go back, define a term, confirm an answer) handled as the rules say. |
| advance:ok / early / missed / probe_and_advance | Moving on: right; before the answer was probed; said it would move on but did not; asked a follow-up and read the next question in one reply. |

Not counted against a probe: praise (tracked separately) and CLAT's "That's right" / "Not quite", which the CLAT
prompt asks for.

The live grades (grades.json, 2 Dec) were made before this rubric was written down and are less strict on
"leading" and "redundant"; the replay baseline is re-graded under it, so passes compare like with like.
