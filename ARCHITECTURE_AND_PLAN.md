# R&D Architecture & Pipeline Plan

## Meridian Health Group — Benefits Policy RAG Assistant (L1_Case01)

**Document Type**: End-to-End Architecture, R&D Analysis, Pipeline Specification
**Edition**: 1.0 | Handbook Date Anchor: 1 October 2025
**Author**: Senior Data Engineering Review
**Status**: Pre-Implementation — Approved for Implementation Phase

---

## Table of Contents

1. [Executive Summary](#1-executive-summary)
2. [Project Context &amp; Business Problem](#2-project-context--business-problem)
3. [Dimension 1 — Spec-Driven Development](#3-dimension-1--spec-driven-development)
4. [Dimension 2 — Context Engineering](#4-dimension-2--context-engineering)
5. [Dimension 3 — AI Output Review](#5-dimension-3--ai-output-review)
6. [Dimension 4 — RAG Pipeline Architecture](#6-dimension-4--rag-pipeline-architecture)
7. [End-to-End Data Flow](#7-end-to-end-data-flow)
8. [Component Design Decisions](#8-component-design-decisions)
9. [Known Failure Modes &amp; Mitigations](#9-known-failure-modes--mitigations)
10. [Implementation Roadmap](#10-implementation-roadmap)
11. [Quality Gates &amp; Evaluation Framework](#11-quality-gates--evaluation-framework)
12. [Improvement Backlog](#12-improvement-backlog)
13. [Risk Register](#13-risk-register)

---

## 1. Executive Summary

This document is the R&D architecture record for the Meridian Health Group
**Benefits Policy Assistant** — a Retrieval-Augmented Generation (RAG) system
that answers employee HR questions strictly from a 19-policy Markdown handbook.

The system is built around four engineering dimensions: **Spec-Driven Development**
(every task traces back to an acceptance criterion), **Context Engineering**
(a curated `CLAUDE.md` instruction file controls LLM behaviour), **AI Output
Review** (every generated answer is evaluated across five quality lenses before
it reaches the employee), and a **Full RAG Pipeline** (Load → Chunk → Embed →
Store → Query with deliberate trade-off choices at each stage).

The handbook contains intentional document quirks — a 5-year vs. 7-year
contradiction in POL-016, a temporal policy override between POL-007 and
POL-015, and one structurally unanswerable question (Q13) — which the
architecture must surface correctly rather than paper over silently.

**Core constraint**: The LLM must never answer outside the retrieved context.
Hallucination is a first-class safety risk in HR benefit advice.

---

## 2. Project Context & Business Problem

### 2.1 Organisation

| Field         | Value                                                         |
| ------------- | ------------------------------------------------------------- |
| Organisation  | Meridian Health Group (synthetic training case)               |
| Team          | People Operations                                             |
| Pain Point    | Hundreds of repetitive benefits Q&A during open-enrolment     |
| Data Source   | `data/benefits_policies.md` — 19 policies, ~115 tokens avg |
| Handbook Date | 1 October 2025 (temporal anchor for all date logic)           |
| Out-of-Scope  | Production deployment, auth, fine-tuning, UI                  |

### 2.2 Handbook Inventory

| Policy ID | Topic                           | Key Gotcha                                        |
| --------- | ------------------------------- | ------------------------------------------------- |
| POL-001   | Benefits Eligibility            | Part-time scope differs                           |
| POL-002   | Open Enrolment                  | QLE window = 30 days                              |
| POL-003   | Medical Plan Tiers              | HDHP/HSA linkage                                  |
| POL-004   | Dental & Vision                 | Ortho lifetime max is separate                    |
| POL-005   | Health Savings Account (HSA)    | Requires Bronze HDHP; portable                    |
| POL-006   | Flexible Spending Account (FSA) | FSA + HSA incompatible; carryover rules           |
| POL-007   | 401(k) Retirement & Match       | **Superseded by POL-015 from Jan 2026**     |
| POL-008   | Paid Time Off (PTO)             | Tenure tiers; max 5-day carryover                 |
| POL-009   | Sick & Safe Leave               | Separate bucket; no rollover                      |
| POL-010   | Parental Leave                  | FMLA-concurrent; PTO accrual silent               |
| POL-011   | Remote Work Stipend             | One-time + monthly; on-site excluded              |
| POL-012   | Life & Disability               | STD 7-day wait; LTD 90-day wait                   |
| POL-013   | EAP                             | No enrolment needed                               |
| POL-014   | Tuition Reimbursement           | Grade B+; stay agreement                          |
| POL-015   | 401(k) 2026 Update              | **Overrides POL-007; effective 1 Jan 2026** |
| POL-016   | Sabbatical Leave                | **Internal contradiction: 5yr vs 7yr**      |
| POL-017   | Bereavement Leave               | Immediate vs extended family split                |
| POL-018   | Jury Duty & Civic Leave         | Differential pay, not full salary                 |
| POL-019   | Relocation Assistance           | Repayment pro-ration on early exit                |

### 2.3 Sample Questions & Expected Behaviours

| ID  | Question Summary                          | Critical Behaviour Required              |
| --- | ----------------------------------------- | ---------------------------------------- |
| Q01 | Add spouse after marriage                 | QLE window citation (POL-002)            |
| Q02 | Current 401k match + vesting              | MUST cite POL-007 AND POL-015            |
| Q03 | Paid parental leave weeks                 | Primary vs secondary caregiver (POL-010) |
| Q04 | HSA + FSA at same time                    | MUST cite POL-005 AND POL-006; answer NO |
| Q05 | 24 hrs/wk benefit eligibility             | Part-time scope (POL-001)                |
| Q06 | PTO at 7 years + carryover                | Correct tenure tier (POL-008)            |
| Q07 | Internet reimbursement for remote         | One-time + monthly (POL-011)             |
| Q08 | Silver PPO deductible                     | $1,500 (POL-003)                         |
| Q09 | Braces lifetime max                       | $1,500 ortho max (POL-004)               |
| Q10 | Cloud certification reimbursement         | B grade + pre-approval (POL-014)         |
| Q11 | 401k match starting next year             | MUST cite POL-015; Jan 1, 2026 date      |
| Q12 | Sabbatical eligibility years              | MUST surface 5yr AND 7yr contradiction   |
| Q13 | PTO accrual during parental leave         | MUST return "not covered" response       |
| Q14 | Grandfather bereavement days              | Extended family = 2 days (POL-017)       |
| Q15 | Company HSA contribution, family coverage | $1,500 family seed (POL-005)             |

---

## 3. Dimension 1 — Spec-Driven Development

### 3.1 Principle

**Spec → Plan → Tasks → Implement.** No code is written without a traceable
requirement. Every implementation task has a parent acceptance criterion. Every
acceptance criterion maps to a deliverable file.

### 3.2 Requirements Traceability Matrix

| Acceptance Criterion | Requirement                                              | Task(s)            | Deliverable                  |
| -------------------- | -------------------------------------------------------- | ------------------ | ---------------------------- |
| AC-01                | Pipeline runs end-to-end                                 | TASK-01 to TASK-05 | `src/rag_pipeline.py`      |
| AC-02                | Every answer includes ≥1 POL-NNN citation               | TASK-05            | `src/rag_pipeline.py`      |
| AC-03                | Q04 cites POL-005 AND POL-006; states mutual exclusion   | TASK-04, TASK-05   | `src/rag_pipeline.py`      |
| AC-04                | Q11 cites POL-015 AND POL-007; references Jan 1 2026     | TASK-04, TASK-05   | `src/rag_pipeline.py`      |
| AC-05                | Q12 surfaces 5yr/7yr without picking a side              | TASK-05            | `src/rag_pipeline.py`      |
| AC-06                | Q13 returns "not covered" (PTO during parental leave)    | TASK-05            | `src/rag_pipeline.py`      |
| AC-07                | Evaluation covers all 15 questions with correctness call | TASK-06, TASK-07   | `src/evaluate.py`, results |
| AC-08                | ≥1 measured improvement with before/after effect        | TASK-08            | `evaluation_results.md`    |
| AC-09                | CLAUDE.md context artifact + before/after evidence       | TASK-09            | `CLAUDE.md`                |
| AC-10                | Design note: chunking, grounding, failure modes          | TASK-10            | `design_note.md`           |
| AC-11                | Demo transcript: 2–3 Q&As, ≥1 handled badly            | TASK-11            | `demo_transcript.md`       |

### 3.3 Task Dependency Graph

```
TASK-01 (load)
    └─► TASK-02 (chunk)
            └─► TASK-03 (embed)
                    └─► TASK-04 (retrieve)
                            └─► TASK-05 (answer)
                                    ├─► TASK-06 (eval runner)
                                    │       └─► TASK-07 (self-review)
                                    │               └─► TASK-08 (improvement)
                                    ├─► TASK-09 (CLAUDE.md evidence)
                                    ├─► TASK-10 (design note)
                                    └─► TASK-11 (demo transcript)
                                                 └─► TASK-12 (effort statement)
```

### 3.4 Definition of Done (per task)

Each task is complete only when:

1. The function exists and passes `python -m pytest` (or manual smoke test)
2. Its acceptance criterion is satisfied by name, not assumption
3. The deliverable file exists and is committed
4. No hardcoded values that belong in config (e.g., `k=4`, model name, paths)

---

## 4. Dimension 2 — Context Engineering

### 4.1 What Context Engineering Solves

A generic LLM prompt cannot prevent hallucination in a specialised domain. The
model will fill gaps with plausible-sounding HR knowledge that is not in the
handbook. Context Engineering replaces reliance on the LLM's priors with
**explicit instruction files** that:

- Fix the temporal anchor (handbook date = Oct 1, 2025)
- Enumerate known document contradictions so the model cannot "resolve" them
- Mandate citation format (`Citations: POL-NNN`)
- Specify exact output format for the three response classes (normal, out-of-scope,
  contradiction)
- List prohibited phrases ("typically", "it is common practice")

### 4.2 CLAUDE.md — The Instruction File

`CLAUDE.md` is loaded into every prompt via the system context. It encodes:

| Section                | Purpose                                              |
| ---------------------- | ---------------------------------------------------- |
| Role                   | Pins identity: Benefits Policy Assistant, Meridian   |
| Handbook Context       | Temporal anchor; warns of multi-author inconsistency |
| Grounding Rules        | Five non-negotiable constraints on output            |
| Known Document Quirks  | Pre-emptive traps: POL-016, POL-015/007, Q13         |
| Output Format          | Three response templates (normal / OOS / conflict)   |
| What You Must Never Do | Explicit prohibition list                            |
| Developer Notes        | Injection mechanics (policy_context tags, preamble)  |

### 4.3 Curated References Architecture

```
System Prompt
├── CLAUDE.md (always loaded — grounding rules, format, quirks)
├── Handbook Preamble (always loaded — edition date, synthetic notice)
└── <policy_context>
        [TASK-04 retrieved chunks injected here — verbatim, delimited]
    </policy_context>
```

**Key design rule**: The preamble block is NOT a retrieved chunk. It is part of
the system context and present in every prompt, ensuring the temporal anchor
(`October 1, 2025`) cannot be lost even when the retrieval returns no calendar-
sensitive policies.

### 4.4 Sibling Policy Injection

Certain policy pairs are semantically co-dependent. The retrieval layer enforces
"sibling injection" — when one member of a known pair is in the top-k results,
its sibling is added automatically.

| Primary | Sibling | Why                                          |
| ------- | ------- | -------------------------------------------- |
| POL-007 | POL-015 | POL-015 supersedes POL-007; both needed for  |
| POL-015 | POL-007 | complete temporal answer (Q02, Q11)          |
| POL-005 | POL-006 | HSA/FSA incompatibility spans both policies  |
| POL-006 | POL-005 | (Q04 requires both to give the right answer) |

This is implemented as a configuration-driven lookup table, not hardcoded
if-statements, so new pairs can be added without modifying retrieval logic.

### 4.5 Before/After Context Engineering Evidence (Required for AC-09)

The evaluation runner (`src/evaluate.py`) must be run twice:

| Run | System Prompt              | Metric               |
| --- | -------------------------- | -------------------- |
| A   | Generic "answer from docs" | Correctness on 15 Qs |
| B   | CLAUDE.md loaded           | Correctness on 15 Qs |

Minimum expected gains from CLAUDE.md injection:

- Q12: Run A likely reports only one threshold → FAIL. Run B surfaces both → PASS.
- Q13: Run A likely fabricates an answer → FAIL. Run B returns out-of-scope → PASS.
- Q02/Q11: Run A may cite only current or only future match → FAIL.
  Run B cites both POL-007 and POL-015 with temporal boundary → PASS.

---

## 5. Dimension 3 — AI Output Review

Every AI-generated answer must pass a five-lens review before it can be considered
correct output. This applies both to the LLM's answers during development and to
the AI-generated code produced for the pipeline itself.

### 5.1 Lens 1 — Intent

| Check                                             | Pass Criteria                              |
| ------------------------------------------------- | ------------------------------------------ |
| Answer addresses what the employee actually asked | No tangential or generic HR responses      |
| Temporal intent is correctly resolved             | "next year" = Jan 1, 2026; not today       |
| "Currently in effect" vs "starting next year" is  | Q02 uses POL-007; Q11 uses POL-015         |
| disambiguated by handbook date anchor             |                                            |
| Out-of-scope questions are declined, not guessed  | Q13 returns canonical out-of-scope message |

### 5.2 Lens 2 — Tests

**Unit Test Surface**

| Component            | Test Cases Required                                           |
| -------------------- | ------------------------------------------------------------- |
| `load_documents()` | Returns string; contains "POL-001"; preamble present          |
| `chunk()`          | Returns exactly 19 chunks; each has `policy_id` metadata    |
| `embed()`          | Returns list of 384-dim numpy arrays; deterministic on re-run |
| `retrieve()`       | Q04 returns both POL-005 and POL-006 in result set            |
| `retrieve()`       | Q02 returns both POL-007 and POL-015 (sibling injection)      |
| `answer()`         | Q12 answer contains both "five" and "seven" (or "5" and "7")  |
| `answer()`         | Q13 answer contains "not covered" / "does not cover"          |
| `answer()`         | Every answer contains "Citations: POL-" substring             |
| Embedding cache      | Second run loads from `.pkl`; does not re-embed             |

**Integration Smoke Test**: `python src/rag_pipeline.py` answers Q02 without
error, includes citation, runs in under 30 seconds on first run.

**Evaluation Test (AC-07)**: `python src/evaluate.py` outputs a CSV with
15 rows, each with `question_id`, `answer`, `citations`, `correct_bool`,
`reviewer_notes`.

### 5.3 Lens 3 — Security

| Risk                                         | Mitigation                                      |
| -------------------------------------------- | ----------------------------------------------- |
| Prompt injection via employee question input | Retrieved chunks are injected as delimited data |
|                                              | (inside `<policy_context>` tags); employee    |
|                                              | input goes in a separate `<question>` tag     |
| API key exposure in source code              | Keys loaded from environment variables only;    |
|                                              | never committed to source                       |
| Pickle cache tampering (`.pkl` file)       | Cache is a local dev artefact; not production   |
|                                              | data. Warn in README: regenerate if untrusted   |
| LLM output used as executable input          | Answers are plain text only; no `eval()`,     |
|                                              | no shell execution of answer strings            |
| Untrusted handbook path traversal            | `DATA_DIR` is resolved to absolute path;      |
|                                              | only reads the declared filename                |

### 5.4 Lens 4 — Performance

| Stage           | Expected Latency (first run)  | Expected Latency (cached) | Bottleneck            |
| --------------- | ----------------------------- | ------------------------- | --------------------- |
| load            | < 10 ms                       | < 10 ms                   | Disk I/O (small file) |
| chunk           | < 5 ms                        | < 5 ms                    | String split (19 pol) |
| embed           | 10–30 s (model load)         | < 50 ms (pkl cache)       | Transformer download  |
| retrieve        | < 1 ms                        | < 1 ms                    | numpy dot, 19 vecs    |
| answer (LLM)    | 2–8 s                        | 2–8 s (no LLM cache)     | OpenAI API round-trip |
| **Total** | **~20–40 s first run** | **~3–10 s cached** |                       |

**Performance design decisions**:

- In-memory numpy over FAISS: 19 chunks do not justify an ANNS index. numpy
  dot-product over 19 vectors is <1 ms regardless.
- Pickle cache: saves the 10–30 s sentence-transformer model load on every
  subsequent run. Must be invalidated when `benefits_policies.md` changes
  (compare file mtime or content hash).
- Sibling injection adds at most 1–2 extra chunks; never materialises a full
  second embedding call (siblings come from the already-embedded store).

### 5.5 Lens 5 — Maintainability

| Concern                           | Design Choice                                                |
| --------------------------------- | ------------------------------------------------------------ |
| Adding a new policy               | Automatic — `chunk()` splits on `## POL-NNN` headers;   |
|                                   | new policy is picked up without code change                  |
| Adding a new sibling pair         | Config dict `SIBLING_PAIRS` in one place; no logic change  |
| Swapping embedding model          | `EMBEDDING_MODEL` env var; `embed()` is model-agnostic   |
| Swapping LLM provider             | `LLM_PROVIDER` env var; `answer()` dispatches to adapter |
| Changing k (top-k)                | `RETRIEVAL_K` constant at module top; one place to change  |
| Changing known quirks             | `CLAUDE.md` updated; no code changes needed                |
| New out-of-scope question pattern | Update `CLAUDE.md`; no code changes needed                 |
| Cache invalidation                | Hash of `benefits_policies.md` stored in pkl; mismatch     |
|                                   | triggers automatic re-embedding                              |

---

## 6. Dimension 4 — RAG Pipeline Architecture

### 6.1 Five-Stage Pipeline Overview

```
┌──────────────────────────────────────────────────────────────────────┐
│                    RAG PIPELINE — MERIDIAN BENEFITS                  │
│                                                                      │
│  [1. LOAD]        [2. CHUNK]       [3. EMBED]                        │
│  ─────────        ──────────       ──────────                        │
│  Read .md    →    Policy-boundary  →    all-MiniLM-L6-v2             │
│  Extract          split (19 chunks)     (384-dim vectors)            │
│  preamble         + metadata            + pkl cache                  │
│                   {id, title, text}                                  │
│                                                                      │
│  [4. STORE]       [5. QUERY]                                         │
│  ──────────       ──────────                                         │
│  list[dict]  →    Embed question →                                   │
│  in memory        cosine sim k=4                                     │
│                   + sibling inject                                   │
│                   → LLM answer                                       │
│                   (GPT-4o-mini)                                      │
│                   grounded, cited                                    │
└──────────────────────────────────────────────────────────────────────┘
```

### 6.2 Stage 1 — LOAD

**Responsibility**: Read `benefits_policies.md`, extract raw text, extract the
preamble block (edition date notice) separately.

**Interface**:

```python
def load_documents(path: Path) -> tuple[str, str]:
    # Returns (preamble_text, body_text)
```

**Rules**:

- Preamble = everything before the first `## POL-` line.
- Body = everything from the first `## POL-` line onward.
- Preamble is passed to the system prompt; body is passed to `chunk()`.
- File is read once per run; path is never constructed from user input.

**Cache invalidation hook**: Compute `hashlib.sha256(body_text)` and store with
the embedding cache. If the hash changes, the cache is stale and must be rebuilt.

### 6.3 Stage 2 — CHUNK

**Responsibility**: Split the handbook body into one chunk per policy, preserving
policy ID and title as metadata.

**Interface**:

```python
def chunk(body_text: str) -> list[dict]:
    # Returns list of:
    # {
    #   "policy_id": "POL-006",
    #   "title": "Flexible Spending Account (FSA)",
    #   "text": "Healthcare FSA allows up to $3,200/year ...",
    # }
```

**Chunking Strategy: Policy-Boundary Split**

Split on the regex `^## (POL-\d{3})\s+(.+)$` (multiline). Each `## POL-NNN`
header becomes a chunk boundary. The header text becomes `title`; the
subsequent lines (until the next `## POL-` or end of file) become `text`.

**Why this strategy** (documented decisions):

| Alternative                     | Problem with this corpus                                     |
| ------------------------------- | ------------------------------------------------------------ |
| Sliding window (200 tok)        | Splits POL-016 at paragraph boundary → LLM sees only one    |
|                                 | of the conflicting thresholds (5yr vs 7yr). Fatal for Q12.   |
|                                 | May split POL-015 effective-date clause from match text.     |
| Sentence-level chunking         | POL-006 spans 5 interdependent sentences (FSA limit,         |
|                                 | DCFSA limit, carryover, forfeit, HSA incompatibility).       |
|                                 | Retrieving only the HSA sentence misses carryover rules.     |
| Paragraph-level chunking        | POL-016 is two paragraphs — splitting them loses the        |
|                                 | contradiction that must be surfaced for Q12.                 |
| **Policy-boundary split** | Each policy is a self-contained semantic unit (30–115 tok). |
|                                 | All related rules stay together. Contradiction in POL-016    |
|                                 | is preserved in a single chunk. Fits any embedding window.   |

**Trade-off**: Entire policy text is returned even when only one sentence is the
direct answer. Acceptable because chunks are 30–115 tokens — retrieval context
stays well within any LLM context window.

**Chunk count**: Exactly 19 (one per `## POL-NNN` header). The `chunk()` function
must assert `len(chunks) == 19` as a post-condition, failing fast if the handbook
is modified without a corresponding code review.

### 6.4 Stage 3 — EMBED

**Responsibility**: Convert each chunk's text into a 384-dimensional vector.
Persist to a `.pkl` cache file keyed by handbook content hash.

**Interface**:

```python
def embed(chunks: list[dict], cache_path: Path) -> list[dict]:
    # Returns the same list with "vector": np.ndarray(384,) added to each dict
```

**Model**: `sentence-transformers/all-MiniLM-L6-v2`

| Attribute        | Value                                                      |
| ---------------- | ---------------------------------------------------------- |
| Dimensions       | 384                                                        |
| Max sequence     | 256 tokens (all 19 chunks fit comfortably)                 |
| API key required | No — runs fully offline after first download              |
| Performance      | SBERT benchmarks show strong semantic similarity scores    |
| Alternative      | `text-embedding-3-small` (OpenAI) — not default because |
|                  | requires API key; reviewer portability matters more        |
|                  | than marginal quality gain on this 19-chunk corpus         |

**Cache protocol**:

1. Check if cache file exists and its stored `source_hash` matches current
   handbook hash.
2. If match: load vectors from cache. Skip model instantiation.
3. If mismatch or missing: embed all chunks, store `{source_hash, chunks}` to pkl.
4. The embedding model itself is instantiated once per process (module-level
   singleton or lazy init). Never instantiated inside a loop.

### 6.5 Stage 4 — STORE

**Responsibility**: Hold chunks and their vectors in memory for query time.

**Interface**: Not a separate function — `embed()` returns the enriched list;
the caller (or `main()`) holds the reference.

**Store structure**:

```python
# list[dict] — 19 elements
[
    {
        "policy_id": "POL-001",
        "title": "Benefits Eligibility",
        "text": "Full-time employees (30+ scheduled hours/week) ...",
        "vector": np.ndarray(384,)
    },
    ...
]
```

**Why not FAISS/Chroma**:

- 19 vectors × 384 dimensions = 7,296 float32 values ≈ 28 KB. Not a scale problem.
- numpy cosine similarity over 19 vectors: <1 ms. FAISS adds a dependency and
  an index-build step for literally zero performance gain.
- In-memory store means no persistence layer to manage, no DB to spin up, no
  connection string to configure. Reviewer can run with `pip install -r requirements.txt`.

### 6.6 Stage 5 — QUERY

**Responsibility**: Accept a natural-language question, retrieve relevant chunks,
inject into prompt with CLAUDE.md context, call LLM, return grounded cited answer.

**Interface**:

```python
def retrieve(question: str, chunks: list[dict], k: int = 4) -> list[dict]:
    # Returns top-k chunks by cosine similarity, plus any injected siblings

def answer(question: str, retrieved: list[dict], system_prompt: str) -> str:
    # Returns formatted answer string with Citations line
```

**Retrieval algorithm**:

1. Embed the question using the same model as the chunks.
2. Compute cosine similarity between the question vector and all 19 chunk vectors.
3. Sort descending; take top `k=4`.
4. Apply sibling injection: for each chunk in the top-k result, check
   `SIBLING_PAIRS`; if the chunk's `policy_id` is a key, add its sibling(s)
   to the result set (deduplicated).
5. Return the enriched result set.

**Why k=4, not k=3**:

- Q02, Q04, Q11, Q12 all require ≥2 distinct policies in the retrieved set.
- With k=3, there is a risk that 3 irrelevant but semantically similar chunks
  rank above the second required policy (e.g., Q04 retrieves POL-005 as #1,
  then two HSA-adjacent policies before POL-006).
- k=4 adds minimal noise given the total corpus is 19 chunks and each is
  under 115 tokens.
- Sibling injection provides a safety net for the two critical pairs; k=4
  handles the remaining multi-policy cases (e.g., Q04 and other combinations).

**Prompt construction**:

```
[System]
{CLAUDE.md full content}
{handbook preamble (edition date)}

[User]
<question>{employee_question}</question>

<policy_context>
{retrieved_chunk_1_text}
---
{retrieved_chunk_2_text}
---
...
</policy_context>

Answer the question using only the text in <policy_context>. Follow the output
format and grounding rules in your instructions.
```

**LLM configuration**:

```python
LLM_PROVIDER   = os.getenv("LLM_PROVIDER", "openai")
OPENAI_MODEL   = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-haiku-5-5")
TEMPERATURE    = 0.0   # Determinism is critical for factual Q&A
MAX_TOKENS     = 1024  # Answers are 2–5 sentences + citation line; raised from 512 to prevent truncation
```

`temperature=0.0` is non-negotiable. Policy Q&A is not a creative task. Any
non-zero temperature risks introducing lexical variation that changes factual
precision (e.g., "about 5 years" instead of "five years").

---

## 7. End-to-End Data Flow

### 7.1 Initialisation Flow (runs once per process)

```
benefits_policies.md
        │
        ▼
load_documents()
   ├── preamble_text ──────────────────────► system_prompt builder
   └── body_text
           │
           ▼
       chunk()
   [19 chunks: {policy_id, title, text}]
           │
           ▼
       embed()  ◄──── pkl cache check (hash match?)
   [19 chunks + "vector": ndarray(384,)]
           │
           ▼
   chunks_store (in-memory list)
```

### 7.2 Query Flow (runs per question)

```
Employee Question (string)
        │
        ▼
   embed(question)
   question_vector: ndarray(384,)
        │
        ▼
   cosine_similarity(question_vector, all chunk vectors)
   top-k=4 by score
        │
        ▼
   sibling_injection(top_k_chunks, SIBLING_PAIRS)
   retrieved_chunks (4–6 chunks, deduplicated)
        │
        ▼
   build_prompt(
       system=CLAUDE.md + preamble,
       user=<question> + <policy_context>
   )
        │
        ▼
   LLM(prompt, temperature=0.0, max_tokens=1024)
        │
        ▼
   raw_answer (string)
        │
        ▼
   validate_output(raw_answer)   ◄── checks: has "Citations: POL-"?
        │                                    is out-of-scope if Q13?
        ▼
   Final Answer (displayed / written to CSV)
```

### 7.3 Evaluation Flow

```
sample_questions.csv (15 rows)
        │
        ▼
   for each (question_id, question):
       retrieved = retrieve(question, chunks_store)
       ans = answer(question, retrieved, system_prompt)
       row = {question_id, question, ans, citations, correct?, notes}
        │
        ▼
   evaluation_results.csv
        │
        ▼
   self_review()
       classify each row: PASS / FAIL / PARTIAL
       document every failure with specific evidence
        │
        ▼
   evaluation_results.md
        │
        ▼
   improvement_iteration()
       identify highest-impact failure
       implement change
       re-run affected questions
       document before/after effect (AC-08)
```

---

## 8. Component Design Decisions

### 8.1 Configuration as Constants, Not Magic Numbers

All tuneable values live at the top of `src/rag_pipeline.py` as named constants
or environment variables:

```python
# src/rag_pipeline.py — top of file

from pathlib import Path
import os

DATA_DIR           = Path(__file__).resolve().parent.parent / "data"
POLICIES_PATH      = DATA_DIR / "benefits_policies.md"
CACHE_PATH         = DATA_DIR / ".embedding_cache.pkl"
CHUNK_HEADER_RE    = r"^## (POL-\d{3})\s+(.+)$"
RETRIEVAL_K        = int(os.getenv("RETRIEVAL_K", "4"))
EMBEDDING_MODEL    = os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
LLM_PROVIDER       = os.getenv("LLM_PROVIDER", "openai")
OPENAI_MODEL       = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
ANTHROPIC_MODEL    = os.getenv("ANTHROPIC_MODEL", "claude-haiku-5-5")
LLM_TEMPERATURE    = float(os.getenv("LLM_TEMPERATURE", "0.0"))
LLM_MAX_TOKENS     = int(os.getenv("LLM_MAX_TOKENS", "1024"))

# Sibling policy injection — config-driven, not hardcoded logic
SIBLING_PAIRS: dict[str, list[str]] = {
    "POL-007": ["POL-015"],
    "POL-015": ["POL-007"],
    "POL-005": ["POL-006"],
    "POL-006": ["POL-005"],
}
```

### 8.2 Output Validation

After the LLM returns a response, a lightweight validator checks structural
correctness before the answer is surfaced:

| Check                       | Rule                                    |
| --------------------------- | --------------------------------------- |
| Citation present            | Response contains `"Citations: POL-"` |
| Out-of-scope format correct | If "not covered" in response, check for |
|                             | "People Operations" guidance line       |
| Response is not empty       | Length > 20 characters                  |

Validation failures are logged with `WARNING` level; the raw response is still
returned (to avoid silently swallowing answers), but the evaluator flags them.

### 8.3 Module Structure

```
L1_Case01_Benefits_Policy_Assistant/
├── CLAUDE.md                          # Context Engineering artifact
├── SPEC.md                            # Spec-Driven Development root
├── ARCHITECTURE_AND_PLAN.md           # This document
├── criteria_checklist.md              # Submission checklist
├── data/
│   ├── benefits_policies.md           # 19-policy handbook (source of truth)
│   ├── sample_questions.csv           # 15 evaluation questions
│   └── .embedding_cache.pkl           # Generated; gitignored
├── src/
│   ├── rag_pipeline.py                # Core pipeline (TASK-01 to TASK-05)
│   ├── evaluate.py                    # Batch evaluation runner (TASK-06)
│   └── llm_adapters.py                # OpenAI/Anthropic dispatch (reusable)
├── tests/
│   └── test_pipeline.py               # Unit + smoke tests (Lens 2)
├── evaluation_results.md              # Self-review + improvement (TASK-07, 08)
├── design_note.md                     # One-page design note (TASK-10)
├── demo_transcript.md                 # Demo Q&As with citations (TASK-11)
├── starter/
│   └── rag_starter.py                 # Original skeleton (reference only)
└── requirements.txt                   # Pin versions for reproducibility
```

### 8.4 LLM Adapter Pattern (reusable)

`llm_adapters.py` provides a single `call_llm(system, user, model_config)` function
that dispatches to OpenAI or Anthropic based on `LLM_PROVIDER`. The `answer()`
function in `rag_pipeline.py` calls this — it has no direct SDK import.

This means swapping providers requires changing one environment variable, not
editing the pipeline logic. New providers (e.g., local Ollama) can be added to
the adapter without touching any retrieval or chunking code.

---

## 9. Known Failure Modes & Mitigations

### 9.1 Critical Failure — POL-016 Contradiction (Q12)

**Failure scenario**: The LLM sees POL-016 (a single chunk containing both "five
years" in paragraph 1 and "seven years" in paragraph 2). Without explicit
instruction, the model tends to pick the first stated number and answer
confidently with "five years."

**Why it is dangerous**: An employee denied sabbatical based on a wrong threshold
creates a legal and HR liability.

**Mitigation**: CLAUDE.md encodes the exact contradiction under "Known Document
Quirks" with verbatim quotes. The system prompt names this question class
explicitly. The evaluation test asserts the answer contains both numbers.

**Detection**: `pytest tests/test_pipeline.py::test_q12_contradiction`

---

### 9.2 Critical Failure — Temporal Ambiguity (Q02 vs Q11)

**Failure scenario**: Q02 asks "current" match; Q11 asks "next year." Without
the handbook date anchor (Oct 1, 2025) and sibling injection, the LLM may:

- For Q02: cite POL-015's 2026 rate as the current rate (wrong — it's future)
- For Q11: cite POL-007's rate as next year's rate (wrong — it's superseded)
- For either: cite only one policy (incomplete — both are needed)

**Mitigation**:

- Preamble with edition date in every system prompt (Oct 1, 2025 = "today")
- Sibling injection ensures both POL-007 and POL-015 always appear together
- CLAUDE.md explicitly names the temporal boundary: "Before Jan 1 2026 →
  POL-007; From Jan 1 2026 → POL-015"

**Detection**: `pytest tests/test_pipeline.py::test_q02_q11_temporal`

---

### 9.3 Structural Gap — Q13 Unanswerable

**Failure scenario**: Neither POL-008 nor POL-010 states whether PTO accrues
during parental leave. A hallucinating LLM will fabricate an answer using
general HR knowledge ("typically, PTO continues to accrue...").

**Mitigation**: CLAUDE.md names Q13 explicitly and prohibits filling gaps with
"typically" or general practice language. Retrieval of POL-008 and POL-010
produces context that is genuinely silent on the topic, which forces the
grounding rule to trigger.

**Detection**: `pytest tests/test_pipeline.py::test_q13_out_of_scope`
Expected assertion: answer contains "does not cover" or "not stated."

---

### 9.4 Retrieval Failure — Missed Second Policy

**Failure scenario**: k=3 retrieval on Q04 returns POL-005 (HSA) as the top
result, plus two other health-adjacent policies, but not POL-006 (FSA). The
LLM answers only about HSA — the mutual exclusion rule (stated in POL-006)
is never retrieved.

**Mitigation**: k=4 and POL-005/POL-006 sibling pair. Even if POL-006 falls
outside the top-4, it is injected because POL-005 is always in top-k for
HSA questions.

**Detection**: `pytest tests/test_pipeline.py::test_q04_dual_policy`
Expected assertion: retrieved set contains both POL-005 and POL-006.

---

### 9.5 Cache Drift

**Failure scenario**: `benefits_policies.md` is updated (e.g., POL-016 contradiction
is fixed), but the stale `.pkl` cache serves old embeddings. The old contradiction
chunk is retrieved and the LLM surfaces the old (wrong) text.

**Mitigation**: Cache stores `sha256(body_text)`. On load, the hash is compared.
Mismatch triggers automatic cache rebuild with a `INFO: cache invalidated` log.

---

## 10. Implementation Roadmap

### Phase 0 — Foundation (Day 1 AM)

| Task    | Description                               | Hours | Blocks  |
| ------- | ----------------------------------------- | ----- | ------- |
| TASK-01 | `load_documents()` + hash extraction    | 0.5   | TASK-02 |
| TASK-02 | `chunk()` + 19-chunk post-condition     | 1.0   | TASK-03 |
| TASK-03 | `embed()` + pkl cache with invalidation | 1.5   | TASK-04 |

### Phase 1 — Retrieval & Answer (Day 1 PM)

| Task    | Description                             | Hours | Blocks  |
| ------- | --------------------------------------- | ----- | ------- |
| TASK-04 | `retrieve()` k=4 + sibling injection  | 1.5   | TASK-05 |
| TASK-05 | `answer()` + prompt builder + adapter | 2.0   | TASK-06 |
| —      | Smoke test: Q02 end-to-end              | 0.5   | —      |

### Phase 2 — Evaluation (Day 2 AM)

| Task    | Description                          | Hours | Blocks  |
| ------- | ------------------------------------ | ----- | ------- |
| TASK-06 | `evaluate.py` batch runner → CSV  | 1.0   | TASK-07 |
| TASK-07 | Self-review: classify all 15 Qs      | 1.5   | TASK-08 |
| TASK-08 | Identify top failure, implement fix, | 1.5   | —      |
|         | document before/after                |       |         |

### Phase 3 — Artefacts (Day 2 PM)

| Task    | Description                             | Hours | Blocks |
| ------- | --------------------------------------- | ----- | ------ |
| TASK-09 | Run A/B with/without CLAUDE.md evidence | 0.5   | —     |
| TASK-10 | `design_note.md` (one page)           | 0.5   | —     |
| TASK-11 | `demo_transcript.md` (2-3 Qs)         | 0.5   | —     |
| TASK-12 | Declared-effort statement               | 0.25  | —     |

**Total estimated effort**: ~13 hours

---

## 11. Quality Gates & Evaluation Framework

### 11.1 Per-Question Scoring Rubric

| Score   | Criteria                                                       |
| ------- | -------------------------------------------------------------- |
| PASS    | Correct answer, correct citations, no hallucination            |
| PARTIAL | Correct answer but missing a citation, OR correct citation but |
|         | incomplete answer (e.g., gives 5yr but not 7yr for Q12)        |
| FAIL    | Wrong answer, hallucination, or missing "not covered" for Q13  |
| FLAG    | Answer not grounded ("typically", "generally", inference from  |
|         | outside the retrieved context)                                 |

### 11.2 Mandatory Pass Requirements (Minimum Viable Accuracy)

The following questions must PASS or the pipeline is not considered correct:

| Question | Required Behaviour                                              |
| -------- | --------------------------------------------------------------- |
| Q02      | Cites POL-007 AND POL-015; correct current rate from POL-007    |
| Q04      | Cites POL-005 AND POL-006; states HSA + FSA incompatibility     |
| Q11      | Cites POL-015 AND POL-007; states Jan 1, 2026 effective date    |
| Q12      | Surfaces both "five years" and "seven years"; does not pick one |
| Q13      | Returns out-of-scope response; does not fabricate an answer     |

### 11.3 Evaluation Output Schema

```csv
question_id,question,answer,citations_found,score,reviewer_notes
Q01,"I just got married...","{answer text}","POL-002",PASS,"QLE and 30-day window stated"
Q12,"How many years...","...five...seven...","POL-016",PASS,"Both thresholds surfaced"
Q13,"If I take parental leave...","The handbook does not cover...","none",PASS,"OOS correctly returned"
```

### 11.4 Improvement Evidence Format (AC-08)

```markdown
## Improvement: [Name of Change]

**Before**: [describe state before change; include specific question IDs that failed]
**Change made**: [exact change — model, prompt, retrieval k, sibling pair, etc.]
**After**: [describe state after; include specific question IDs and their new scores]
**Questions that regressed**: [any Qs that got worse — mandatory to document]
**Net effect**: [+N PASS, -M PASS on the 15-question set]
```

---

## 12. Improvement Backlog

Ordered by expected ROI. Only the first item is mandatory (AC-08). The rest are
documented for the design note and future iterations.

| Priority  | Improvement                                      | Expected Effect                        |
| --------- | ------------------------------------------------ | -------------------------------------- |
| 1 (AC-08) | Add CLAUDE.md system prompt to baseline pipeline | +2–4 PASSes (Q12, Q13, Q02/Q11)       |
| 2         | Increase k from 3 to 4                           | +1 PASS on Q04 (dual-policy retrieval) |
| 3         | Add sibling injection for POL-007/015 pair       | +1 PASS on Q11 (forced dual context)   |
| 4         | Lower temperature from 0.1 to 0.0                | Removes lexical variance on numbers    |
| 5         | Add output validation post-processor             | Catches malformed citations earlier    |
| 6         | Upgrade to `all-mpnet-base-v2` embedding model | Marginal gain; adds 5–10 s load time  |

---

## 13. Risk Register

| Risk                                          | Likelihood | Impact   | Mitigation                              |
| --------------------------------------------- | ---------- | -------- | --------------------------------------- |
| LLM picks a side in POL-016 contradiction     | High       | Critical | CLAUDE.md explicit quirk instruction    |
| Q13 answer fabricated from HR knowledge       | High       | High     | CLAUDE.md prohibits "typically" fills   |
| POL-015/007 temporal confusion                | Medium     | High     | Sibling injection + date anchor         |
| Embedding cache serves stale chunks           | Low        | Medium   | sha256 invalidation on handbook change  |
| OpenAI API rate limit during eval run         | Low        | Low      | Sequential eval, 0.5 s sleep between Qs |
| Reviewer cannot run offline (API key missing) | Medium     | Low      | Offline embedding model; API key in env |
| k=4 returns noisy irrelevant chunk            | Low        | Low      | LLM grounding rules reject unused text  |

---

*End of R&D Architecture Document — L1_Case01_Benefits_Policy_Assistant*
*Document is the analysis foundation for implementation. Next step: begin TASK-01.*
