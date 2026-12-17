"""Batch evaluation runner — AC-07.

Runs all 15 questions from sample_questions.csv through the RAG pipeline,
writes a CSV for human review. Supports an A/B mode that runs once without
CLAUDE.md and once with it, to produce before/after evidence for AC-08/AC-09.

Usage:
    python starter/evaluate.py                        # full run, default output
    python starter/evaluate.py --out results/my.csv   # custom output path
    python starter/evaluate.py --ab                   # run A/B comparison
"""
import argparse
import csv
import logging
import re
import sys
import time
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

try:
    from dotenv import load_dotenv
    load_dotenv(_ROOT / ".env")
except ImportError:
    pass

logger = logging.getLogger(__name__)

QUESTIONS_PATH  = _ROOT / "data" / "sample_questions.csv"
DEFAULT_OUT     = _ROOT / "evaluation_results.csv"
AB_BASELINE_OUT = _ROOT / "evaluation_results_no_claude_md.csv"

API_SLEEP_S  = 0.5
CITATION_RE  = re.compile(r"Citations:\s*(.+)", re.IGNORECASE)


def load_questions(path: Path = QUESTIONS_PATH) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def _extract_citations(text: str) -> str:
    m = CITATION_RE.search(text)
    return m.group(1).strip() if m else ""


def _write_csv(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    logger.info("Written %d rows → %s", len(rows), path)


def _init_pipeline():
    """Load documents, chunk, embed once. Returns (chunks, vectors)."""
    from starter.rag_starter import load_documents, chunk, embed
    text    = load_documents()
    chunks  = chunk(text)
    vectors = embed(chunks)
    return chunks, vectors


def run_pass(
    chunks: list[dict],
    vectors: list,
    system_override: str | None,
    questions: list[dict],
) -> list[dict]:
    """Run all questions through retrieve+answer. system_override replaces the
    default CLAUDE.md system prompt when provided (used for the A/B baseline)."""
    from starter.rag_starter import retrieve, answer, RETRIEVAL_K, _build_system_prompt
    import starter.rag_starter as rs

    rows = []
    for row in questions:
        qid = row["question_id"]
        q   = row["employee_question"]
        logger.info("[%s] %s", qid, q[:75])

        retrieved = retrieve(q, chunks, vectors, k=RETRIEVAL_K)

        if system_override is not None:
            # Temporarily patch the module-level answer helper for baseline run.
            from starter import llm_adapters
            context = "\n---\n".join(
                f"[{c['policy_id']} — {c['title']}]\n{c['text']}"
                for c in retrieved
            )
            user = (
                f"<question>{q}</question>\n\n"
                f"<policy_context>\n{context}\n</policy_context>"
            )
            ans = llm_adapters.call_llm(system_override, user)
        else:
            ans = answer(q, retrieved)

        rows.append({
            "question_id":    qid,
            "question":       q,
            "answer":         ans,
            "citations_found": _extract_citations(ans),
            "retrieved_ids":  ", ".join(c["policy_id"] for c in retrieved),
            "score":          "",
            "reviewer_notes": "",
        })
        time.sleep(API_SLEEP_S)

    return rows


def run_ab_comparison(
    chunks: list[dict],
    vectors: list,
    questions: list[dict],
    out_full: Path,
    out_baseline: Path,
) -> None:
    """Run baseline (no CLAUDE.md) then full (with CLAUDE.md). Write both CSVs."""
    from starter.rag_starter import _preamble

    minimal = (
        "You are a helpful HR assistant. Answer employee benefits questions "
        "using only the policy context provided. Always cite the policy ID(s) "
        "you used. Format: answer paragraph, then 'Citations: POL-NNN'."
        f"\n\n## Handbook Preamble\n{_preamble}"
    )

    logger.info("=== Run A — no CLAUDE.md (baseline) ===")
    rows_a = run_pass(chunks, vectors, system_override=minimal, questions=questions)
    _write_csv(rows_a, out_baseline)

    logger.info("=== Run B — with CLAUDE.md ===")
    rows_b = run_pass(chunks, vectors, system_override=None, questions=questions)
    _write_csv(rows_b, out_full)

    logger.info(
        "A/B done. Baseline: %s  |  Full: %s",
        out_baseline.name, out_full.name,
    )


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s  %(message)s")

    parser = argparse.ArgumentParser(description="RAG pipeline batch evaluator")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument(
        "--ab",
        action="store_true",
        help="Run A/B: without vs with CLAUDE.md context (AC-08/AC-09 evidence)",
    )
    args = parser.parse_args()

    logger.info("Initialising pipeline...")
    chunks, vectors = _init_pipeline()
    questions = load_questions()

    if args.ab:
        run_ab_comparison(chunks, vectors, questions, args.out, AB_BASELINE_OUT)
    else:
        rows = run_pass(chunks, vectors, system_override=None, questions=questions)
        _write_csv(rows, args.out)


if __name__ == "__main__":
    main()
