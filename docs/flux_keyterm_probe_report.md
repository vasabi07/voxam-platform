# Deepgram Flux v2 Keyterm Probe Report

_Generated: 2026-05-16 18:34:27_

- Model: `flux-general-en`
- Transport: raw `websockets` (SDK bypassed -- see notes)
- TTS: Google `en-IN-Neural2-B` @ 24000 Hz, LINEAR16
- Clip 1: 21.7s (constitutional law)
- Clip 2: 21.7s (criminal law / BNS)

> Score = number of expected vocab terms transcribed correctly
> (case-insensitive substring match) out of total expected.

## Summary

| Mode | CfgSuccess | CfgFail | Error | Clip 1 score | Clip 2 score |
|------|------------|---------|-------|--------------|--------------|
| **A_baseline** | False | False | `-` | 3/7 | - |
| **B_url_kw** | False | False | `-` | 5/7 | - |
| **C_cfg_wrapped** | False | False | `ConnectionClosedOK: received 1005 (no status received [internal]); then sent 1005 (no status received [internal])` | - | - |
| **D_cfg_flat** | True | False | `-` | 5/7 | - |
| **E_cfg_midair** | True | False | `-` | 5/7 | - |
| **F_cfg_swap** | True | False | `-` | 5/7 | 6/7 |

## A_baseline -- No keyterms, plain Flux.

**Final transcripts (snapshot of last Update before clip end):**

- Clip 1 (3/7): `caseavananda bhati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guarantees the right to life and personal liberty, as expanded in Mainkar Gandhi versus Union of India. The Director Principles of State Policy, or DPSP, are nonjusticiable but fundamental to governance. A writ of habeas corpus protects against unlawful detention.`
  - Hits: DPSP, habeas corpus, basic structure
  - Misses: Kesavananda Bharati, Maneka Gandhi, Article 21, Directive Principles

**Server event timeline (last 12 events):**

```
  +  21148ms  Update                          caseavananda bhati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guaran
  +  21445ms  Update                          caseavananda bhati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guaran
  +  21635ms  Update                          caseavananda bhati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guaran
  +  21958ms  Update                          caseavananda bhati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guaran
  +  22178ms  Update                          caseavananda bhati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guaran
  +  22372ms  Update                          caseavananda bhati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guaran
  +  22661ms  Update                          caseavananda bhati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guaran
  +  22876ms  Update                          caseavananda bhati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guaran
  +  23167ms  Update                          caseavananda bhati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guaran
  +  23391ms  Update                          caseavananda bhati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guaran
  +  23643ms  Update                          caseavananda bhati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guaran
  +  25542ms  Snapshot_FinalUpdate            caseavananda bhati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guarantees the right to life and personal liberty, as expanded in Mainkar Gandhi versu
```

## B_url_kw -- Keyterms via repeated `?keyterm=...` URL params.

**Final transcripts (snapshot of last Update before clip end):**

- Clip 1 (5/7): `Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guarantees the right to life and personal liberty, as expanded in Mainkar Gandhi versus Union of India. The Directive Principles of State Policy, or DPSP, are nonjusticiable but fundamental to governance. A writ of habeas corpus protects against unlawful detention.`
  - Hits: Kesavananda Bharati, DPSP, Directive Principles, habeas corpus, basic structure
  - Misses: Maneka Gandhi, Article 21

**Server event timeline (last 12 events):**

```
  +  21116ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  21432ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  21625ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  21915ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  22162ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  22335ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  22646ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  22887ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  23154ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  23387ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  23617ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  25509ms  Snapshot_FinalUpdate            Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guarantees the right to life and personal liberty, as expanded in Mainkar Gandhi vers
```

## C_cfg_wrapped -- Configure pre-audio, blog-post shape `{type, config: {keyterms}}`.

**ERROR:** `ConnectionClosedOK: received 1005 (no status received [internal]); then sent 1005 (no status received [internal])`

**Final transcripts (snapshot of last Update before clip end):**

- (no transcript captured)

**Server event timeline (last 12 events):**

```
  +    910ms  WS_Open                         ?model=flux-general-en&encoding=linear16&sample_rate=24000&eot_threshold=0.5&eager_eot_threshold=0.3&eot_timeout_ms=3000
  +    910ms  Connected                       {"type": "Connected", "request_id": "019e30e1-c4a3-7b32-9d8b-0fd2a4543616", "sequence_id": 0}
  +   1312ms  Send_Configure_PreAudio         {"type": "Configure", "config": {"keyterms": ["Kesavananda Bharati", "Maneka Gandhi", "Article 21", "DPSP", "Directive Principles", "habeas corpus", "basic structure"]}}
  +   1566ms  Error                           UNPARSABLE_CLIENT_MESSAGE: Could not deserialize last text message: unknown field `config`, expected one of `thresholds`, `keyterms`, `language_hints`, `profanity_filter`
  +   1913ms  Exception                       ConnectionClosedOK: received 1005 (no status received [internal]); then sent 1005 (no status received [internal])
```

## D_cfg_flat -- Configure pre-audio, flat shape `{type, keyterms}` per API reference.

**Final transcripts (snapshot of last Update before clip end):**

- Clip 1 (5/7): `Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guarantees the right to life and personal liberty, as expanded in Mainkar Gandhi versus Union of India. The Directive Principles of State Policy, or DPSP, are nonjusticiable but fundamental to governance. A writ of habeas corpus protects against unlawful detention.`
  - Hits: Kesavananda Bharati, DPSP, Directive Principles, habeas corpus, basic structure
  - Misses: Maneka Gandhi, Article 21

**Server event timeline (last 12 events):**

```
  +  21636ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  21933ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  22129ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  22445ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  22680ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  22881ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  23152ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  23361ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  23673ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  23869ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  24097ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  25998ms  Snapshot_FinalUpdate            Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guarantees the right to life and personal liberty, as expanded in Mainkar Gandhi vers
```

## E_cfg_midair -- Configure sent 1000ms after audio starts (flat shape).

**Final transcripts (snapshot of last Update before clip end):**

- Clip 1 (5/7): `Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guarantees the right to life and personal liberty, as expanded in Mainkar Gandhi versus Union of India. The Directive Principles of State Policy, or DPSP, are nonjusticiable but fundamental to governance. A writ of habeas corpus protects against unlawful detention.`
  - Hits: Kesavananda Bharati, DPSP, Directive Principles, habeas corpus, basic structure
  - Misses: Maneka Gandhi, Article 21

**Server event timeline (last 12 events):**

```
  +  20932ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  21194ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  21392ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  21695ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  21901ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  22118ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  22413ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  22621ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  22955ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  23133ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  23363ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  25301ms  Snapshot_FinalUpdate            Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guarantees the right to life and personal liberty, as expanded in Mainkar Gandhi vers
```

## F_cfg_swap -- Clip 1 with set-1 keyterms; Configure between clips replaces with set-2 for clip 2.

**Final transcripts (snapshot of last Update before clip end):**

- Clip 1 (5/7): `Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guarantees the right to life and personal liberty, as expanded in Mainkar Gandhi versus Union of India. The Directive Principles of State Policy, or DPSP, are nonjusticiable but fundamental to governance. A writ of habeas corpus protects against unlawful detention.`
  - Hits: Kesavananda Bharati, DPSP, Directive Principles, habeas corpus, basic structure
  - Misses: Maneka Gandhi, Article 21
- Clip 2 (6/7): `Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guarantees the right to life and personal liberty, as expanded in Mainkar Gandhi versus Union of India. The Directive Principles of State Policy, or DPSP, are nonjusticiable but fundamental to governance. A writ of habeas corpus protects against unlawful detention. Under the Bharthiya Nyaya Sehta, or BNS, Section one hundred and three corresponds to the old IPC Section three zero two on murder. To establish criminal liability, the prosecution must prove both actus reus and mens rea beyond reasonable doubt. Culpable homicide not amounting to murder falls under BNS Section one hundred and five. A cognizable offence permits arrest without warrant under BNSS.`
  - Hits: BNS, BNSS, actus reus, mens rea, culpable homicide, cognizable offence
  - Misses: Bharatiya Nyaya Sanhita

**Server event timeline (last 12 events):**

```
  +  46669ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  46872ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  47087ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  47376ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  47581ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  47880ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  48131ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  48317ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  48596ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  48813ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  49105ms  Update                          Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guara
  +  50926ms  Snapshot_FinalUpdate            Kesavananda Bharati was a state of Kerala, the Supreme Court held that Parliament cannot amend the basic structure of the constitution. Article twenty one guarantees the right to life and personal liberty, as expanded in Mainkar Gandhi vers
```
