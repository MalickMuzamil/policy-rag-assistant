<h1 align="center">Benefits Policy RAG Assistant</h1>

<h3 align="center">
Grounded HR Self-Service • Policy-Boundary Chunking • Strict Citations
</h3>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python" />
  <img src="https://img.shields.io/badge/Sentence_Transformers-all--MiniLM--L6--v2-FF6F00?style=for-the-badge" alt="MiniLM" />
  <img src="https://img.shields.io/badge/NumPy-013243?style=for-the-badge&logo=numpy&logoColor=white" alt="NumPy" />
  <img src="https://img.shields.io/badge/RAG-Grounded_QA-0A66C2?style=for-the-badge" alt="RAG" />
  <img src="https://img.shields.io/badge/pytest-0A9EDC?style=for-the-badge&logo=pytest&logoColor=white" alt="pytest" />
</p>

---

## 📌 Overview

A Retrieval-Augmented Generation (RAG) assistant built over **Meridian Health Group's** 19-policy HR benefits handbook (`data/benefits_policies.md`, anchored to **1 October 2025**). It answers employee questions **strictly from retrieved context**, always cites `POL-NNN` IDs, surfaces source contradictions instead of guessing, and declines out-of-scope questions.

---

## 🏗️ Pipeline Architecture

```text
benefits_policies.md
        ↓
  [1. LOAD]      Read raw markdown + separate edition preamble
        ↓
  [2. CHUNK]     Policy-boundary split (## POL-NNN → 19 intact chunks)
        ↓
  [3. EMBED]     all-MiniLM-L6-v2 (384-dim) + SHA-256 .pkl cache
        ↓
  [4. RETRIEVE]  Exact cosine similarity (top-k=4) + Sibling Injection
        ↓
  [5. ANSWER]    CLAUDE.md rules + <policy_context> → Grounded, Cited Output
```

---

## ✨ Key Engineering Decisions

| Decision | Choice | Why |
| :--- | :--- | :--- |
| **Chunking** | Policy-boundary (`## POL-NNN`) | Keeps intra-policy contradictions (`POL-016`: 5yr vs. 7yr) and effective dates (`POL-015`: Jan 1, 2026) intact |
| **Retrieval** | Exact NumPy cosine scan (`k=4`) | `<1 ms` over 19 vectors — no FAISS/Chroma overhead needed |
| **Cross-Policy Recall** | `SIBLING_PAIRS` injection | Guarantees co-dependent policies (`POL-007` ↔ `POL-015`, `POL-005` ↔ `POL-006`) appear together |
| **Embeddings** | `all-MiniLM-L6-v2` (local) | Runs offline after first download with automatic SHA-256 cache invalidation |
| **Grounding & Safety** | `CLAUDE.md` + XML tags + `temp=0.0` | Pins handbook date, enforces `Citations: POL-NNN`, separates `<question>` from `<policy_context>` |

---

## 📁 Repository Structure

```text
benefits-policy-rag-assistant/
├── starter/
│   ├── rag_starter.py         # Core 5-stage RAG pipeline
│   ├── llm_adapters.py        # LLM provider adapter
│   └── evaluate.py            # Batch evaluation runner (15 Qs)
├── data/
│   ├── benefits_policies.md   # 19-policy source of truth
│   └── sample_questions.csv   # Evaluation benchmark
├── tests/
│   └── test_pipeline.py       # Unit & smoke tests
├── CLAUDE.md                  # System prompt & grounding rules
├── ARCHITECTURE_AND_PLAN.md   # Full R&D architecture spec
├── CODE_ARCHITECTURE.md       # Codebase walkthrough
├── SPEC.md                    # Spec-driven acceptance criteria
└── requirements.txt
```

---

## 🚀 Quick Start

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Configure environment variables (.env)
cp .env.example .env   # Add your PORTKEY_API_KEY / LLM credentials

# 3. Run the assistant (default 401k smoke test)
python starter/rag_starter.py

# 4. Ask a custom question
python starter/rag_starter.py --q "Can I have an HSA and an FSA at the same time?"

# 5. Run tests (Stages 1–4 run offline)
pytest tests/ -v
```

> **Security Note:** Never commit `.env` or real API keys to source control. Ensure `.env` and `.embedding_cache.pkl` remain in `.gitignore`.

---

## 📊 Known Edge Cases Handled

- **Internal Contradiction (`Q12` / `POL-016`):** Surfaces both **5-year** and **7-year** sabbatical thresholds without picking a side.
- **Temporal Override (`Q02`, `Q11` / `POL-007` ↔ `POL-015`):** Applies the **1 October 2025** handbook anchor to distinguish current rules from the **1 January 2026** update.
- **Mutual Exclusion (`Q04` / `POL-005` ↔ `POL-006`):** Always retrieves both policies to confirm HSA and FSA incompatibility.
- **Unanswerable Question (`Q13`):** Returns the canonical *"The handbook does not cover this question"* response instead of hallucinating.

---

<p align="center">
  Built by <strong>Muzamil Saleem</strong> •
  <a href="https://github.com/MalickMuzamil">GitHub</a> •
  <a href="https://linkedin.com/in/malik-muzamil">LinkedIn</a>
</p>
