# SPEC: Benefits Policy Assistant — L1_Case01

> Spec-Driven Development artifact.  
> Every implementation task below is numbered and traceable to a requirement in §3.

---

## 1. Problem Statement

Meridian Health Group People Ops fields hundreds of repetitive benefits questions
each open-enrollment cycle. Answers live in a 19-policy Markdown handbook
(`data/benefits_policies.md`). The goal is a self-service RAG assistant that:

- Retrieves the right policy passage(s) for each employee question.
- Answers **strictly from retrieved context** — never invents or infers beyond it.
- Returns the **POL-NNN citation(s)** for every answer.
- **Declines gracefully** when the handbook does not cover a question.
- Surfaces contradictions in the source rather than silently resolving them.

**Handbook edition date**: 1 October 2025. All temporal questions ("next year",
"currently in effect") must be evaluated relative to this date, not today's date.

---

## 2. Constraints

| Constraint | Value |
|---|---|
| Implementation | Single-file or small module set, Python 3 |
| Dependencies | Minimal — no heavyweight frameworks |
| LLM provider | OpenAI GPT-4o-mini (or equivalent; document choice) |
| Embedding model | `sentence-transformers/all-MiniLM-L6-v2` (no API key) |
| Vector store | In-memory numpy (19 chunks — no FAISS/Chroma needed) |
| Data source | `data/benefits_policies.md` ONLY — no web search, no inference |

---

## 3. Acceptance Criteria

Each criterion maps to a task (TASK-NN) in §6.

| ID | Criterion | Linked Tasks |
|---|---|---|
| AC-01 | Pipeline runs end-to-end: `python rag_pipeline.py` answers a sample question | TASK-01 through TASK-05 |
| AC-02 | Every answer includes at least one POL-NNN citation | TASK-05 |
| AC-03 | Q04 cites POL-005 AND POL-006 and states you cannot hold both simultaneously | TASK-04, TASK-05 |
| AC-04 | Q11 cites POL-015 AND POL-007 and correctly references the Jan 1 2026 effective date | TASK-04, TASK-05 |
| AC-05 | Q12 surfaces the 5-year/7-year inconsistency in POL-016 without picking a side | TASK-05 |
| AC-06 | Q13 returns "not covered in the handbook" (PTO accrual during parental leave is not stated) | TASK-05 |
| AC-07 | Evaluation covers all 15 questions with per-question correctness judgement | TASK-06, TASK-07 |
| AC-08 | At least one measured improvement is documented with before/after effect | TASK-08 |
| AC-09 | CLAUDE.md context artifact exists and output difference is evidenced | TASK-09 |
| AC-10 | Design note covers chunking rationale, grounding approach, failure modes | TASK-10 |
| AC-11 | Demo transcript covers 2-3 questions, at least one failure | TASK-11 |

---

## 4. Non-Goals

- Production deployment, authentication, rate-limit handling.
- Retraining or fine-tuning any model.
- Multi-handbook or multi-document retrieval.
- UI / chat interface.

---

## 5. Architecture Decisions with Rationale

### 5.1 Chunking — Policy-Boundary Splitting

**Decision**: Split the handbook at `## POL-NNN` header boundaries, producing exactly 19 chunks (one per policy). Include the policy ID as chunk metadata.

**Why not token-window sliding window**:
- A sliding window of 200 tokens would split within POL-016, separating the
  "eligible after 5 years" and "approved only after 7 years" sentences into
  different chunks. This would let the LLM see only one half of the contradiction
  and answer incorrectly with false confidence.
- A sliding window would split within POL-015, potentially retrieving the
  override text without the effective-date clause.
- Each policy is already a self-contained semantic unit (30–100 words). They fit
  comfortably in any embedding context window.

**Why not sentence-level chunking**:
- Too granular. POL-006 spans 5 sentences that must be read together (FSA limit,
  Dependent Care FSA limit, carryover rule, forfeit rule, HSA incompatibility).
  Retrieving only the HSA-incompatibility sentence would miss the broader FSA context.

**Trade-off**: Policy-boundary chunking means the entire policy text is returned
even when only one sentence is the direct answer. For 30–100 word chunks this is
acceptable (retrieval context stays small).

**Chunk structure**:
```
{
  "policy_id": "POL-006",
  "title": "Flexible Spending Account (FSA)",
  "text": "Healthcare FSA allows up to $3,200/year ...",
  "vector": np.ndarray(384,)
}
```

---

### 5.2 Retrieval — Top-k=4 with Sibling Policy Injection

**Decision**: Retrieve top-4 chunks by cosine similarity. Additionally, inject
"sibling policies" when a known cross-reference pair is retrieved:
- If POL-007 appears in top-k, also include POL-015 (and vice versa).
- Rationale: Q02 and Q11 both ask about 401k match. POL-015 is a 2026 update that
  supersedes POL-007. Without sibling injection, the LLM may answer Q11 from
  POL-007 alone and give the outdated match rate.

**Why k=4 not k=3**:
- 4 of the 15 questions need 2 distinct policies (Q02, Q04, Q11, Q12/Q13).
- k=3 risks returning 3 irrelevant chunks before reaching the second required policy.
- k=4 adds minimal noise given only 19 total chunks (each chunk is under 115 tokens).

---

### 5.3 Embedding — sentence-transformers all-MiniLM-L6-v2

**Decision**: Use `all-MiniLM-L6-v2` from the `sentence-transformers` library.

**Why**:
- No API key required — runs fully offline. Reviewer can run without credentials.
- 384-dimensional vectors — fast cosine computation in numpy for 19 chunks.
- Performance on semantic similarity benchmarks is sufficient for HR policy retrieval,
  where vocabulary overlap between question and policy text is high.

**Alternative considered**: OpenAI `text-embedding-3-small` (1536-dim, requires key).
Not chosen as default because reviewer portability matters more than marginal
embedding quality for this corpus size.

---

### 5.4 Vector Store — In-Memory numpy

**Decision**: Store vectors in a `list[dict]` and compute cosine similarity with
`numpy.dot`. Persist to a `.pkl` cache file so re-runs skip re-embedding.

**Why not FAISS or Chroma**:
- 19 chunks do not warrant an ANNS index. numpy dot-product over 19 vectors
  is under 1 ms. FAISS would add a dependency and 0 performance gain.

---

### 5.5 LLM — OpenAI GPT-4o-mini (configurable)

**Decision**: Default to OpenAI GPT-4o-mini via the `openai` Python SDK.
An `LLM_PROVIDER` environment variable allows switching to Anthropic Claude.

**Prompt design principles** (see CLAUDE.md for full prompt):
1. System prompt pins the handbook date and explains grounding rules.
2. Retrieved chunks are injected verbatim into the user turn, clearly delimited.
3. Explicit instruction: "If the retrieved text contains conflicting information,
   surface both sides — do not choose one."
4. Explicit instruction: "If the answer is not in the retrieved text, say so."
5. Output format: answer paragraph followed by `Citations: POL-NNN, POL-NNN`.

---

## 6. Tasks

> Tasks are ordered by pipeline dependency. Each is traceable to an AC in §3.

| ID | Subject | Implements AC | Deliverable File |
|---|---|---|---|
| TASK-01 | `load_documents()` — read handbook, extract preamble date | AC-01 | `src/rag_pipeline.py` |
| TASK-02 | `chunk()` — policy-boundary splitting + metadata | AC-01 | `src/rag_pipeline.py` |
| TASK-03 | `embed()` — sentence-transformers vectors + pkl cache | AC-01 | `src/rag_pipeline.py` |
| TASK-04 | `retrieve()` — cosine similarity k=4 + sibling injection | AC-01, AC-03, AC-04 | `src/rag_pipeline.py` |
| TASK-05 | `answer()` — grounding-only prompt, citations, contradiction handling | AC-02 through AC-06 | `src/rag_pipeline.py` |
| TASK-06 | Evaluation runner — batch all 15 questions, write CSV results | AC-07 | `src/evaluate.py` |
| TASK-07 | Self-review — classify each answer, document failures | AC-07, AC-08 | `evaluation_results.md` |
| TASK-08 | Measured improvement — implement + measure effect | AC-08 | `evaluation_results.md` |
| TASK-09 | CLAUDE.md context artifact + before/after evidence | AC-09 | `CLAUDE.md` |
| TASK-10 | Design note | AC-10 | `design_note.md` |
| TASK-11 | Demo transcript | AC-11 | `demo_transcript.md` |
| TASK-12 | Declared-effort statement | — | `criteria_checklist.md` |
