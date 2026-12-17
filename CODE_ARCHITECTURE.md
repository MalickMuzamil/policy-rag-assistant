# Code Architecture Guide

## Meridian Health Group — Benefits Policy RAG Assistant

> This document explains **how the code works**, **which file connects to which**,
> **why each design choice was made**, and **why the MiniLM embedding model is
> required**. Read this before reading any source file.

---

## Table of Contents

1. [Project File Map](#1-project-file-map)
2. [File Dependency Diagram](#2-file-dependency-diagram)
3. [How the Code Works — The Big Picture](#3-how-the-code-works--the-big-picture)
4. [Stage-by-Stage Walkthrough](#4-stage-by-stage-walkthrough)
5. [Why MiniLM — The Embedding Model Explained](#5-why-minilm--the-embedding-model-explained)
6. [Configuration Chain — .env to Code](#6-configuration-chain--env-to-code)
7. [The CLAUDE.md Connection](#7-the-claudemd-connection)
8. [How to Read the Call Stack](#8-how-to-read-the-call-stack)
9. [What Happens on First Run vs. Cached Run](#9-what-happens-on-first-run-vs-cached-run)
10. [How the Test File Connects](#10-how-the-test-file-connects)

---

## 1. Project File Map

Every file in the project and its single responsibility:

```
L1_Case01_Benefits_Policy_Assistant/
│
│  ── CONFIGURATION & INSTRUCTIONS ──────────────────────────────────────────
├── .env                       WHERE YOU PUT YOUR API KEYS
│                              Read at startup. Never committed to git.
│
├── CLAUDE.md                  THE BRAIN OF THE LLM
│                              Loaded as the LLM's system prompt at runtime.
│                              Contains: grounding rules, known contradictions,
│                              output format, what the LLM must never do.
│
├── SPEC.md                    What the system is supposed to do (requirements)
├── ARCHITECTURE_AND_PLAN.md   Engineering decisions and pipeline design
├── CODE_ARCHITECTURE.md       THIS FILE — how the code is wired together
├── criteria_checklist.md      Submission checklist
├── requirements.txt           Python packages to install
│
│  ── DATA ──────────────────────────────────────────────────────────────────
├── data/
│   ├── benefits_policies.md   THE ONLY SOURCE OF TRUTH
│   │                          19 policy sections. The pipeline reads ONLY this.
│   │                          No web search, no model knowledge, no inference.
│   │
│   ├── sample_questions.csv   15 test questions for evaluation
│   └── .embedding_cache.pkl   AUTO-GENERATED. Stores pre-computed vectors.
│                              Deleted automatically when handbook changes.
│
│  ── SOURCE CODE ────────────────────────────────────────────────────────────
├── starter/
│   ├── __init__.py            Makes starter/ a Python package (empty file)
│   │
│   ├── rag_starter.py         THE CORE PIPELINE  ← start reading here
│   │                          Contains the 5 pipeline functions:
│   │                          load_documents → chunk → embed → retrieve → answer
│   │                          Also contains all configuration constants.
│   │
│   ├── llm_adapters.py        THE LLM BRIDGE
│   │                          Knows how to talk to OpenAI and Anthropic.
│   │                          rag_starter.py calls this; never calls OpenAI directly.
│   │
│   └── evaluate.py            THE BATCH RUNNER
│                              Runs all 15 questions, writes evaluation_results.csv.
│                              Can run A/B comparison (without vs with CLAUDE.md).
│
│  ── TESTS ──────────────────────────────────────────────────────────────────
└── tests/
    ├── __init__.py            Makes tests/ a Python package (empty file)
    └── test_pipeline.py       Verifies every stage works correctly.
                               Stages 1-4 run offline. Stage 5 needs an API key.
```

---

## 2. File Dependency Diagram

This shows **which file imports from which**. An arrow means "depends on".

```
                        ┌─────────────────┐
                        │  .env           │
                        │  (API keys,     │
                        │   config)       │
                        └────────┬────────┘
                                 │ loaded by python-dotenv at startup
                    ┌────────────┼────────────┐
                    ▼            ▼            ▼
           ┌──────────────┐  ┌──────────────┐  ┌──────────────┐
           │rag_starter.py│  │llm_adapters  │  │evaluate.py   │
           │              │  │.py           │  │              │
           │  reads:       │  │              │  │  imports:    │
           │  - CLAUDE.md  │  │  reads env:  │  │  rag_starter │
           │  - benefits_  │  │  LLM_PROVIDER│  │  (all 5 fns) │
           │    policies.md│  │  OPENAI_KEY  │  │  llm_adapters│
           │  - .env       │  │  ANTHROPIC_  │  │  (for A/B)   │
           │               │  │  KEY etc.    │  │              │
           │  calls:        │──►  call_llm() │  │  reads:      │
           │  call_llm()   │  │              │  │  questions   │
           └──────┬────────┘  └──────┬───────┘  │  .csv        │
                  │                  │           └──────────────┘
                  │                  │
                  │           ┌──────▼───────────┐
                  │           │  OpenAI SDK  OR  │
                  │           │  Anthropic SDK   │
                  │           │  (chosen by      │
                  │           │  LLM_PROVIDER)   │
                  │           └──────────────────┘
                  │
           ┌──────▼────────┐
           │ sentence-      │
           │ transformers   │
           │ (MiniLM model) │  ← downloaded from HuggingFace on first run,
           └───────────────┘    cached locally forever after
```

**Plain English version:**

- `rag_starter.py` is the central file. It calls the other two.
- `llm_adapters.py` only knows about LLM API calls. Nothing about policies.
- `evaluate.py` only orchestrates batch runs. No pipeline logic lives there.
- `CLAUDE.md` is not Python code — it is loaded as a text string and injected into the LLM prompt.
- `.env` is not Python code — its values become environment variables.

---

## 3. How the Code Works — The Big Picture

The system answers HR benefit questions using a technique called
**Retrieval-Augmented Generation (RAG)**. Here is what that means in plain words:

```
EMPLOYEE ASKS:
"How many years of service do I need before I can take a sabbatical?"
         │
         │
         ▼
┌─────────────────────────────────────────────────────────────┐
│  STEP 1 — UNDERSTAND THE QUESTION                           │
│  Convert the question into a list of 384 numbers (a vector).│
│  This is what the MiniLM model does.                        │
│  "sabbatical years service" → [0.12, -0.44, 0.07, ...]     │
└─────────────────────────┬───────────────────────────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────────┐
│  STEP 2 — FIND THE MOST RELEVANT POLICY                     │
│  Compare the question's vector to the vector for each of    │
│  the 19 policies. The ones with the most similar vectors    │
│  are the most likely to contain the answer.                 │
│  Result: POL-016 (sabbatical) is retrieved as top match.   │
└─────────────────────────┬───────────────────────────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────────┐
│  STEP 3 — GIVE THE POLICY TEXT TO AN LLM                    │
│  Send the question + the retrieved policy text to GPT or    │
│  Claude. The LLM's instructions (from CLAUDE.md) say:       │
│  "Answer ONLY from this text. Cite the policy ID."          │
│  Result: A grounded, cited answer about sabbatical leave.   │
└─────────────────────────────────────────────────────────────┘
```

**Why not just ask GPT/Claude directly without retrieval?**

Because GPT and Claude do not know what Meridian Health Group's specific
policy says. They would make up a plausible-sounding answer based on what
typical HR policies look like. That is a hallucination. An employee acting
on a hallucinated answer could lose benefits, miss deadlines, or escalate
a complaint — all avoidable harms.

RAG pins the LLM to exactly what is written in the handbook. If the
handbook does not say something, the system says so.

---

## 4. Stage-by-Stage Walkthrough

### Stage 1 — LOAD  (`load_documents`)

```
File:     starter/rag_starter.py
Function: load_documents(path=POLICIES)
Input:    path to data/benefits_policies.md
Output:   the entire file as a Python string

What it does:
  Reads the Markdown handbook from disk.
  Returns the full raw text — preamble notice + all 19 policy sections.
  One line of logic. No parsing yet.

Why it is its own stage:
  Separation of concerns. If the data source changes (e.g., PDF instead
  of Markdown), only this function needs to change. The rest of the
  pipeline is unaffected.
```

**What the raw text looks like (excerpt):**

```
# Meridian Health Group - Employee Benefits & HR Policy Handbook

> Internal reference for the People Operations team. This is a SYNTHETIC document...
> Handbook edition: current as of 1 October 2025.

## POL-001 Benefits Eligibility
Full-time employees (30+ scheduled hours/week) are eligible for all health...

## POL-002 Open Enrollment
Annual open enrollment runs the first two weeks of November...
```

---

### Stage 2 — CHUNK  (`chunk`)

```
File:     starter/rag_starter.py
Function: chunk(text, target_tokens=200)
Input:    raw text string from load_documents()
Output:   list of 19 dicts, one per policy

What it does:
  1. Finds every line that matches "## POL-NNN Title" using a regex.
  2. Splits the text at each of those lines.
  3. Everything before the first "## POL-" line = the preamble.
     Stored as the global variable _preamble (used later by answer()).
  4. Everything between two consecutive headers = one chunk.
  5. Returns: [ {"policy_id": "POL-001", "title": "...", "text": "..."}, ... ]
```

**What one chunk looks like:**

```python
{
    "policy_id": "POL-016",
    "title":     "Sabbatical Leave",
    "text":      "Employees become eligible for an unpaid four-week sabbatical
                  after five years of continuous full-time service...
                  Sabbatical requests are reviewed... approved only for
                  employees who have completed at least seven years..."
}
```

**Why not split by number of tokens (the `target_tokens=200` parameter)?**

The parameter is kept in the function signature for compatibility, but the
policy-boundary approach is used instead. Here is why a 200-token sliding
window would break the system:

```
PROBLEM A — The POL-016 contradiction would be split in two:

  Sliding window chunk 1 (tokens 1-200):
    "...eligible after FIVE years of continuous full-time service..."

  Sliding window chunk 2 (tokens 201-400):
    "...approved only for employees who have completed at least SEVEN years..."

  The retrieval system returns chunk 1 OR chunk 2, never both.
  The LLM sees only "five years" and answers Q12 with false confidence.
  Employee applies after 5 years → request denied → complaint → HR incident.

PROBLEM B — POL-015's effective date would be split from its match rate:

  The 2026 update (POL-015) contains:
    "Effective January 1, 2026, the employer match changes to 100% of
     the first 4%..."

  A sliding window might put "effective January 1, 2026" in one chunk
  and "100% of the first 4%" in another. The LLM sees the new rate but
  not when it takes effect, and gives a temporally incorrect answer.

SOLUTION — Policy-boundary split:
  Each ## POL-NNN section becomes exactly one chunk.
  The contradiction in POL-016 is always in the same chunk.
  The effective date and the new rate in POL-015 are always together.
```

---

### Stage 3 — EMBED  (`embed`)

```
File:     starter/rag_starter.py
Function: embed(chunks)
Input:    list of 19 chunk dicts
Output:   list of 19 numpy arrays, each shape (384,)
          Index 0 of vectors corresponds to index 0 of chunks, etc.

What it does:
  1. Checks if .embedding_cache.pkl exists and its stored hash matches
     the current handbook content.
  2. If YES → loads vectors from the cache file. Done in <50ms.
  3. If NO  → loads the MiniLM model, encodes all 19 chunks, saves cache.
  4. Returns a list of 384-dimensional numpy arrays.
```

**What a vector looks like:**

```python
# POL-016 (sabbatical policy) encoded as a vector
[0.0821, -0.3417, 0.1204, 0.0055, -0.2891, ..., 0.1437]
#  ↑ 384 numbers that capture the semantic meaning of the policy text
```

**What the cache file contains:**

```python
{
    "source_hash": "a3f9c2e1...",   # sha256 of all chunk texts
    "vectors":     [array([...]),   # POL-001's vector
                    array([...]),   # POL-002's vector
                    ...             # 17 more
                   ]
}
```

**Cache invalidation:** If someone edits `benefits_policies.md`, the sha256
hash of the text changes on the next run. The code detects the mismatch and
rebuilds the cache automatically. No manual step required.

---

### Stage 4 — RETRIEVE  (`retrieve`)

```
File:     starter/rag_starter.py
Function: retrieve(question, chunks, vectors, k=RETRIEVAL_K)
Input:    employee question (string), chunks (list), vectors (list), k (int)
Output:   a subset of chunks — the most relevant ones, 4-6 entries

What it does:
  1. Encodes the question using MiniLM → question_vector (384 numbers)
  2. Computes cosine similarity between question_vector and all 19 vectors
  3. Sorts by similarity score, takes the top k=4
  4. Runs sibling injection (explained below)
  5. Returns those chunks (not vectors — the LLM needs text, not numbers)
```

**What is cosine similarity?**

```
Two vectors are "similar" if they point in the same direction in
384-dimensional space. cos(angle between them) = 1.0 means identical
direction, 0.0 means unrelated, -1.0 means opposite.

Question: "How many years for sabbatical?"
                            ↓ MiniLM
question_vector = [0.09, -0.31, 0.14, ...]

POL-016 vector  = [0.08, -0.34, 0.12, ...]  ← very similar → score ≈ 0.91
POL-008 vector  = [0.21,  0.07, -0.22, ...] ← different    → score ≈ 0.23

Result: POL-016 is retrieved.
```

**What is sibling injection?**

Some questions need two policies to give a complete answer. Cosine similarity
alone might not retrieve the second one because it is semantically less
similar to the question even though it is legally required.

```
SIBLING_PAIRS = {
    "POL-007": ["POL-015"],    # 401k match current ↔ 2026 override
    "POL-015": ["POL-007"],
    "POL-005": ["POL-006"],    # HSA ↔ FSA mutual-exclusion
    "POL-006": ["POL-005"],
}

How it works:
  After getting the top-4 chunks, the code checks each result's policy_id
  against SIBLING_PAIRS. If POL-007 is in the top-4, POL-015 is added
  to the result regardless of its similarity score (and vice versa).

Why this matters for Q02 (current 401k match):
  Cosine similarity returns POL-007 (the current match policy) as #1.
  Without sibling injection, POL-015 (the 2026 override) might not appear.
  The LLM would answer with the current 3% match rate and not mention
  that it changes to 4% in January 2026 — an incomplete and misleading answer.
  Sibling injection forces both policies into the context.
```

---

### Stage 5 — ANSWER  (`answer`)

```
File:     starter/rag_starter.py
Function: answer(question, retrieved)
Input:    employee question (string), retrieved chunks (list of dicts)
Output:   answer string with citation line

What it does:
  1. Builds the system prompt: CLAUDE.md text + handbook preamble
  2. Formats the retrieved chunks into a <policy_context> block
  3. Wraps the question in a <question> tag
  4. Calls llm_adapters.call_llm(system, user)
  5. Validates the response has a "Citations:" line
  6. Returns the answer text
```

**What the full prompt looks like:**

```
[SYSTEM PROMPT]
─────────────────────────────────────────────────────────
# CLAUDE.md — Benefits Policy Assistant
...
## Grounding Rules
1. Answer only from the retrieved text.
2. Never infer or extrapolate.
3. Always cite the POL-NNN policy ID(s).
4. Never choose a side when the source contradicts itself.
5. Never state a number, date, or rule not in the retrieved text.
...
## Known Document Quirks
POL-016 contains two conflicting thresholds: five years / seven years.
When answering sabbatical questions, you MUST surface both numbers.
...
─────────────────────────────────────────────────────────
## Handbook Preamble
# Meridian Health Group - Employee Benefits & HR Policy Handbook
> Handbook edition: current as of 1 October 2025.


[USER MESSAGE]
─────────────────────────────────────────────────────────
<question>How many years of service do I need before I can take a sabbatical?</question>

<policy_context>
[POL-016 — Sabbatical Leave]
Employees become eligible for an unpaid four-week sabbatical after five years
of continuous full-time service, available once every seven years...
Sabbatical requests are reviewed... approved only for employees who have
completed at least seven years of continuous full-time service...
---
[POL-014 — Tuition & Learning Reimbursement]
Up to $5,250/year for accredited coursework...
---
[POL-002 — Open Enrollment]
Annual open enrollment runs the first two weeks of November...
</policy_context>
─────────────────────────────────────────────────────────

[LLM RESPONSE]
─────────────────────────────────────────────────────────
The handbook contains an inconsistency on this point. POL-016 states in
its first paragraph that employees "become eligible after five years of
continuous full-time service," but the second paragraph says requests are
"approved only for employees who have completed at least seven years."
Both thresholds appear in the same policy with no explanation of which
takes precedence.

Citations: POL-016
─────────────────────────────────────────────────────────
```

---

## 5. Why MiniLM — The Embedding Model Explained

### What is an embedding model?

An embedding model converts text into a list of numbers (a vector). The key
property is that **semantically similar text produces numerically similar
vectors** — even when the words are different.

```
"How many years for sabbatical?"  → [0.09, -0.31, 0.14, ...]
"Sabbatical Leave policy"         → [0.08, -0.34, 0.12, ...]  ← very close
"Dental plan coverage"            → [0.21,  0.07, -0.22, ...] ← far away
```

This is how the retrieval step finds the right policy even when the employee
uses different words than the policy document.

### Why `all-MiniLM-L6-v2` specifically?

The model is `sentence-transformers/all-MiniLM-L6-v2`. Each part of that name
matters:

| Part                      | Meaning                                                                                                             |
| ------------------------- | ------------------------------------------------------------------------------------------------------------------- |
| `sentence-transformers` | The library/organisation that packaged it                                                                           |
| `all-MiniLM`            | The model architecture: a **Mini**ature **L**anguage **M**odel distilled from a larger BERT model |
| `L6`                    | 6 transformer layers — small and fast                                                                              |
| `v2`                    | Version 2 — improved over v1                                                                                       |

**Why this model over alternatives:**

```
Option A: all-MiniLM-L6-v2 (CHOSEN)
  ✅ Runs fully OFFLINE — no API key, no internet needed after first download
  ✅ 384-dimensional vectors — fast cosine calculation for 19 chunks
  ✅ ~90 MB download — fits on any machine
  ✅ Strong performance on semantic similarity benchmarks
  ✅ Free to use

Option B: OpenAI text-embedding-3-small
  ❌ Requires OPENAI_API_KEY
  ❌ Costs money per call
  ❌ Reviewer cannot run offline
  ✅ 1536-dimensional vectors (more precise)
  → Rejected: reviewer portability matters more than marginal quality
    gain on a 19-chunk corpus

Option C: Custom fine-tuned model
  ❌ Requires training data, GPU, weeks of work
  ❌ Overkill for 19 policies with high vocabulary overlap
  → Rejected: out of scope for this project
```

### Why does it need to be installed?

The model is not part of Python. It lives on HuggingFace's servers and is
downloaded the first time your code runs. The `sentence-transformers` package
handles the download, caching, and loading:

```
First run (internet required):
  Your code                    HuggingFace servers
  ────────────────────────     ──────────────────────
  SentenceTransformer(         Download ~90 MB model files
    "all-MiniLM-L6-v2")  ────► Cache in ~/.cache/huggingface/
                               (happens once, automatically)

Every subsequent run (fully offline):
  Your code                    Local disk cache
  ────────────────────────     ──────────────────────
  SentenceTransformer(         Load from ~/.cache/huggingface/
    "all-MiniLM-L6-v2")  ────► No internet needed
                               Takes ~2-5 seconds
```

**The model is loaded lazily** — only when `embed()` or `retrieve()` is first
called, not when the module is imported. This is handled by `_get_encoder()`:

```python
_encoder = None   # starts as None

def _get_encoder():
    global _encoder
    if _encoder is None:              # only load once per process
        from sentence_transformers import SentenceTransformer
        _encoder = SentenceTransformer(EMBEDDING_MODEL)
    return _encoder                   # returns the same object every call
```

**Why lazy loading matters:** If you import `rag_starter` in a test just to
check chunking logic, the model is not loaded. The 10-30 second load time
only occurs when you actually need to encode text.

### What the 384 dimensions represent

You cannot look at one number and understand it — the meaning is distributed
across all 384 numbers together. What you can observe is the relationship:

```
"sabbatical leave policy"      ───┐
"years of service sabbatical"  ───┼──► all produce similar vectors
"unpaid leave continuous"      ───┘    (high cosine similarity)

"dental plan coverage"         ───┐
"vision exam allowance"        ───┼──► produce different vectors
"orthodontia lifetime max"     ───┘    (low cosine similarity to above)
```

This is what makes retrieval work: the question "How many years for
sabbatical?" and the policy text "eligible after five years of continuous
full-time service" end up pointing in a similar direction in 384-dimensional
space — even though they share no exact words.

---

## 6. Configuration Chain — `.env` to Code

Every setting flows in one direction: `.env` → `os.getenv()` → constant.

```
.env file                      rag_starter.py / llm_adapters.py
─────────────────────────      ──────────────────────────────────────
LLM_PROVIDER=openai        ──► LLM_PROVIDER = os.getenv("LLM_PROVIDER", "openai")
OPENAI_API_KEY=sk-...      ──► read by OpenAI SDK automatically
OPENAI_MODEL=gpt-4o-mini   ──► OPENAI_MODEL  = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
RETRIEVAL_K=4              ──► RETRIEVAL_K   = int(os.getenv("RETRIEVAL_K", "4"))
LLM_TEMPERATURE=0.0        ──► LLM_TEMPERATURE = float(os.getenv("LLM_TEMPERATURE", "0.0"))
EMBEDDING_MODEL=...        ──► EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "...")
```

**How `.env` gets loaded:**

```python
# At the top of rag_starter.py and evaluate.py:
from dotenv import load_dotenv
load_dotenv(_ROOT / ".env")   # reads .env, sets environment variables
                               # then os.getenv() reads them normally
```

**The default values** (the second argument to `os.getenv`) mean you can
run the pipeline without a `.env` file at all — as long as the required API
key is set in the shell. The `.env` file is a convenience, not a requirement.

---

## 7. The CLAUDE.md Connection

`CLAUDE.md` is not imported as Python code. It is a Markdown text file read
at runtime and injected as the LLM's system prompt. The connection is:

```
CLAUDE.md (text file)
       │
       │  read by _build_system_prompt() inside answer()
       │
       ▼
system_prompt = CLAUDE.md content
              + "\n\n---\n\n## Handbook Preamble\n"
              + _preamble  (extracted from handbook during chunk())
       │
       │  passed to call_llm(system, user)
       │
       ▼
LLM receives this as its persistent instruction set
for the entire conversation
```

**What CLAUDE.md controls without any code change:**

- Output format (normal / out-of-scope / contradiction)
- Which policy quirks to watch for (POL-016, POL-015 vs POL-007)
- What phrases are prohibited ("typically", "generally")
- Citation format (`Citations: POL-NNN`)
- Temporal anchor (October 1, 2025 = "today")

**To change LLM behaviour:** edit `CLAUDE.md`. No Python code touched.
This is the Context Engineering principle — instructions are data, not code.

---

## 8. How to Read the Call Stack

When you run `python starter/rag_starter.py`, here is the **exact sequence**
of function calls from start to finish:

```
main()
 │
 ├─► load_documents(path=POLICIES)
 │       reads data/benefits_policies.md
 │       returns: raw_text (string)
 │
 ├─► chunk(text=raw_text)
 │       sets global: _preamble = "# Meridian Health Group..."
 │       splits into 19 dicts
 │       returns: chunks (list of 19 dicts)
 │
 ├─► embed(chunks)
 │       calls: _hash_texts(chunks)   → "a3f9c2..."
 │       checks: CACHE_PATH.exists()
 │       if cache miss:
 │           calls: _get_encoder()    → loads MiniLM once
 │           calls: encoder.encode()  → 19 vectors
 │           calls: _save_cache()     → writes .pkl file
 │       if cache hit:
 │           calls: _load_cache()     → reads .pkl file
 │       returns: vectors (list of 19 ndarrays)
 │
 ├─► retrieve(question, chunks, vectors, k=4)
 │       calls: _get_encoder()        → same singleton, already loaded
 │       calls: encoder.encode([q])   → question_vector (384,)
 │       calls: _cosine_scores()      → scores array (19,)
 │       takes: top 4 by score        → top_idx
 │       calls: _inject_siblings()    → adds POL-015 if POL-007 in top-4, etc.
 │       returns: retrieved (list of 4-6 chunk dicts)
 │
 └─► answer(question, retrieved)
         calls: _build_system_prompt()
 │                   reads: CLAUDE_MD_PATH     → instruction text
 │                   uses:  _preamble          → handbook date
 │                   returns: system_prompt
 │
         calls: call_llm(system_prompt, user_message)
                     ↓ dispatches based on LLM_PROVIDER env var
                     ↓
             ┌── "openai" ──► _call_openai()
             │                    OpenAI().chat.completions.create(...)
             │                    returns: response text
             │
             └── "anthropic" ► _call_anthropic()
                                  Anthropic().messages.create(...)
                                  returns: response text

         calls: _validate_output(raw, question)   → logs warning if no "Citations:"
         returns: answer string
```

---

## 9. What Happens on First Run vs. Cached Run

```
FIRST RUN (clean machine, no cache)
─────────────────────────────────────────────────────────────
1. load_documents()     < 10ms    reads handbook from disk
2. chunk()              < 10ms    splits into 19 dicts
3. embed()
   ├─ model download    10-30s    downloads ~90MB MiniLM from HuggingFace
   ├─ model load        10-30s    loads model weights into memory
   ├─ encode 19 chunks  2-5s      runs the model on all 19 texts
   └─ save cache        < 100ms   writes .embedding_cache.pkl
4. retrieve()           < 100ms   cosine similarity + sibling injection
5. answer()             2-8s      LLM API call (OpenAI/Anthropic)

TOTAL: ~30-70 seconds

CACHED RUN (after first run)
─────────────────────────────────────────────────────────────
1. load_documents()     < 10ms    reads handbook from disk
2. chunk()              < 10ms    splits into 19 dicts
3. embed()
   ├─ hash check        < 1ms     confirms handbook unchanged
   └─ load cache        < 50ms    reads vectors from .pkl file
                                  NO model download, NO model load
4. retrieve()           < 100ms   cosine similarity + sibling injection
5. answer()             2-8s      LLM API call

TOTAL: ~3-10 seconds
```

---

## 10. How the Test File Connects

`tests/test_pipeline.py` imports directly from the `starter` package
and tests each stage in isolation.

```
test_pipeline.py
      │
      │  imports
      ├──► starter.rag_starter.load_documents  → TestLoad class
      ├──► starter.rag_starter.chunk           → TestChunk class
      ├──► starter.rag_starter.embed           → TestEmbed class
      ├──► starter.rag_starter.retrieve        → TestRetrieve class
      └──► starter.rag_starter.answer          → TestAnswer class (skipped without API key)

Stage 5 (LLM) tests are skipped automatically when no API key is set:

    @pytest.mark.skipif(not _api_key_present(), reason="No API key")
    class TestAnswer: ...

You can run Stages 1-4 offline at any time:
    pytest tests/ -v

You unlock Stage 5 by adding your key to .env:
    OPENAI_API_KEY=sk-...
    then: pytest tests/ -v
```

**Critical test assertions (the ones that matter most):**

| Test                                                 | What it proves                                                      |
| ---------------------------------------------------- | ------------------------------------------------------------------- |
| `test_pol016_is_single_chunk_with_both_thresholds` | Policy-boundary chunking preserves the POL-016 contradiction intact |
| `test_q04_retrieves_both_pol005_and_pol006`        | Sibling injection fires for HSA+FSA questions                       |
| `test_q02_retrieves_both_pol007_and_pol015`        | Sibling injection fires for 401k questions                          |
| `test_cache_invalidates_on_text_change`            | Cache rebuilds automatically when handbook changes                  |
| `test_q12_surfaces_both_sabbatical_thresholds`     | LLM surfaces contradiction, does not pick a side                    |
| `test_q13_returns_out_of_scope`                    | LLM declines to answer unanswerable questions                       |

---

*End of Code Architecture Guide*
