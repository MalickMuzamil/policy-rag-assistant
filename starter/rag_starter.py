"""RAG pipeline — Meridian Health Group Benefits Policy Assistant.

Five-stage pipeline that strictly follows the original starter contract:
    text   = load_documents()
    chunks = chunk(text)
    vectors = embed(chunks)
    retrieved = retrieve(question, chunks, vectors)
    print(answer(question, retrieved))

Provider, model, and pipeline knobs are configured via .env (project root).
Run:
    python starter/rag_starter.py
    python starter/rag_starter.py --q "How many weeks of parental leave?"
"""
import hashlib
import logging
import os
import pickle
import re
import sys
from pathlib import Path

import numpy as np

# ---------------------------------------------------------------------------
# Bootstrap — project root on sys.path regardless of invocation style
# ---------------------------------------------------------------------------
_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

# Load .env from project root (if present) before reading os.getenv below.
try:
    from dotenv import load_dotenv
    load_dotenv(_ROOT / ".env")
except ImportError:
    pass  # dotenv optional — env vars may be set by the shell instead

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Configuration — every tuneable value lives here; never scattered in code.
# ---------------------------------------------------------------------------

DATA_DIR        = _ROOT / "data"
POLICIES        = DATA_DIR / "benefits_policies.md"
CACHE_PATH      = DATA_DIR / ".embedding_cache.pkl"
CLAUDE_MD_PATH  = _ROOT / "CLAUDE.md"

CHUNK_HEADER_RE = re.compile(r"^## (POL-\d{3})\s+(.+)$", re.MULTILINE)
EXPECTED_CHUNKS = 19
RETRIEVAL_K     = int(os.getenv("RETRIEVAL_K", "4"))
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")

# Policy pairs that must always appear together in context regardless of score.
# Extend this dict to add new co-dependent pairs — no logic changes required.
SIBLING_PAIRS: dict[str, list[str]] = {
    "POL-007": ["POL-015"],   # 401k current terms ↔ 2026 override  (Q02, Q11)
    "POL-015": ["POL-007"],
    "POL-005": ["POL-006"],   # HSA ↔ FSA mutual-exclusion rule      (Q04)
    "POL-006": ["POL-005"],
}

# Module-level preamble: set by chunk() and consumed by answer().
# Avoids re-reading the file a second time just to get the edition date.
_preamble: str = ""
_encoder = None   # lazy singleton — model loaded at most once per process


def _get_encoder():
    global _encoder
    if _encoder is None:
        from sentence_transformers import SentenceTransformer
        logger.info("Loading embedding model: %s", EMBEDDING_MODEL)
        _encoder = SentenceTransformer(EMBEDDING_MODEL)
    return _encoder


# ===========================================================================
# Stage 1 — LOAD
# ===========================================================================

def load_documents(path=POLICIES):
    """Read the markdown handbook and return its raw text.

    Returns the full file contents as a string — preamble and all 19 policy
    sections. The preamble (edition date, synthetic-document notice) is
    separated from the body during chunk().
    """
    return Path(path).read_text(encoding="utf-8")


# ===========================================================================
# Stage 2 — CHUNK
# ===========================================================================

def chunk(text, target_tokens=200):
    """Split policy text into retrievable chunks.

    Strategy: policy-boundary split (one chunk per ## POL-NNN section).

    Why NOT the default sliding window (target_tokens=200 ignored):
      A 200-token sliding window would split POL-016 at its paragraph break,
      placing "eligible after five years" and "approved only after seven years"
      into different chunks. The LLM would see only one threshold and answer
      Q12 with false confidence — a first-class safety risk in HR advice.
      It would also separate POL-015's effective-date clause from its match
      percentage, breaking temporal reasoning for Q11.

    Why NOT sentence-level chunks:
      POL-006 is five interdependent sentences covering FSA limit, DCFSA limit,
      carryover, forfeiture, and HSA incompatibility. Retrieving only the
      HSA-incompatibility sentence misses carryover context needed for a
      complete answer.

    Policy-boundary guarantees every policy's rules stay together as one
    self-contained semantic unit (30–115 tokens each). Contradiction in
    POL-016 is preserved intact, making it impossible for retrieval to split
    the two conflicting thresholds.

    Returns a list of dicts: [{policy_id, title, text}, ...]
    Post-condition: exactly EXPECTED_CHUNKS chunks (fails fast if handbook
    changes without updating EXPECTED_CHUNKS).

    Note: target_tokens is accepted for API compatibility but unused — the
    policy-boundary strategy is superior for this corpus and is documented
    above.
    """
    global _preamble

    headers = list(CHUNK_HEADER_RE.finditer(text))
    if not headers:
        raise ValueError("No ## POL-NNN headers found — check handbook path")

    # Preamble = everything before the first ## POL- header.
    # Stored globally so answer() can include it in the system prompt without
    # re-reading the file.
    _preamble = text[: headers[0].start()].strip()

    result = []
    for i, match in enumerate(headers):
        policy_id = match.group(1)
        title     = match.group(2).strip()
        start     = match.end()
        end       = headers[i + 1].start() if i + 1 < len(headers) else len(text)
        body      = text[start:end].strip()
        result.append({"policy_id": policy_id, "title": title, "text": body})

    if len(result) != EXPECTED_CHUNKS:
        raise ValueError(
            f"Expected {EXPECTED_CHUNKS} chunks, got {len(result)}. "
            "If the handbook was updated, review EXPECTED_CHUNKS in rag_starter.py."
        )
    return result


# ===========================================================================
# Stage 3 — EMBED
# ===========================================================================

def embed(chunks):
    """Turn each chunk into a 384-dim vector. Return a list aligned with chunks.

    Model: sentence-transformers/all-MiniLM-L6-v2
      - Runs fully offline after the first download (no API key required).
      - 384-dim vectors — fast cosine computation in numpy for 19 chunks.
      - Sufficient semantic similarity quality for HR policy retrieval where
        question and policy vocabulary strongly overlap.

    Cache: persisted to .embedding_cache.pkl, keyed by sha256 of all chunk
    texts. If the handbook changes, the hash mismatches and the cache is
    rebuilt automatically with no manual step required.

    Returns list[np.ndarray(384,)], same length and order as chunks.
    """
    source_hash = _hash_texts([c["text"] for c in chunks])

    if CACHE_PATH.exists():
        cached = _load_cache()
        if cached.get("source_hash") == source_hash:
            logger.info("Cache hit — skipping embed")
            return cached["vectors"]
        logger.info("Cache invalidated (handbook changed) — re-embedding")

    encoder = _get_encoder()
    texts   = [c["text"] for c in chunks]
    matrix  = encoder.encode(texts, convert_to_numpy=True, show_progress_bar=False)
    vectors = [matrix[i] for i in range(len(chunks))]

    _save_cache(source_hash, vectors)
    logger.info("Embedded %d chunks → %s", len(vectors), CACHE_PATH)
    return vectors


def _hash_texts(texts: list[str]) -> str:
    return hashlib.sha256("".join(texts).encode("utf-8")).hexdigest()


def _load_cache() -> dict:
    with CACHE_PATH.open("rb") as fh:
        return pickle.load(fh)


def _save_cache(source_hash: str, vectors: list) -> None:
    with CACHE_PATH.open("wb") as fh:
        pickle.dump({"source_hash": source_hash, "vectors": vectors}, fh)


# ===========================================================================
# Stage 4 — RETRIEVE  (Store is the in-memory chunks + vectors lists)
# ===========================================================================

def retrieve(question, chunks, vectors, k=RETRIEVAL_K):
    """Embed the question, score against vectors, return top-k chunks.

    Scoring: cosine similarity between the question vector and each of the
    19 chunk vectors. numpy dot-product over 19 vectors is <1 ms — no FAISS
    or Chroma index needed at this corpus size.

    Why k=4 (overrides the default k=3):
      Four of the fifteen evaluation questions require two distinct policies in
      context (Q02, Q04, Q11, Q12). With k=3 there is a realistic risk that
      three semantically-adjacent-but-wrong chunks rank above the second
      required policy.

    Sibling injection:
      Certain policy pairs are co-dependent and must always appear together.
      When a known policy appears in the top-k result, its sibling is added
      regardless of its similarity score. This prevents the LLM from answering:
        Q02 with only the current 401k rate (missing POL-015's 2026 update)
        Q04 without the FSA incompatibility rule (missing POL-006 for Q04)
        Q11 from POL-007 alone (missing POL-015's effective date)
      The SIBLING_PAIRS config dict drives this — zero logic changes to add
      new pairs.

    Returns a list of chunk dicts (subset of chunks), deduplicated.
    """
    encoder = _get_encoder()
    q_vec   = encoder.encode([question], convert_to_numpy=True, show_progress_bar=False)[0]

    vec_matrix = np.stack(vectors)              # (19, 384)
    scores     = _cosine_scores(q_vec, vec_matrix)  # (19,)
    top_idx    = np.argsort(scores)[::-1][:k]

    result = [chunks[i] for i in top_idx]
    result = _inject_siblings(result, chunks)

    logger.debug("Retrieved: %s", ", ".join(c["policy_id"] for c in result))
    return result


def _cosine_scores(query_vec: np.ndarray, chunk_matrix: np.ndarray) -> np.ndarray:
    """Batch cosine similarity: (384,) vs (n, 384) → (n,)."""
    q_norm  = np.linalg.norm(query_vec)
    c_norms = np.linalg.norm(chunk_matrix, axis=1)
    return np.dot(chunk_matrix, query_vec) / (c_norms * q_norm + 1e-9)


def _inject_siblings(result: list[dict], all_chunks: list[dict]) -> list[dict]:
    """Add any missing sibling policies to the retrieved set."""
    present = {c["policy_id"] for c in result}
    to_add  = []
    for c in result:
        for sib_id in SIBLING_PAIRS.get(c["policy_id"], []):
            if sib_id not in present:
                sib = next((x for x in all_chunks if x["policy_id"] == sib_id), None)
                if sib:
                    to_add.append(sib)
                    present.add(sib_id)
                    logger.debug("Sibling injected: %s → %s", c["policy_id"], sib_id)
    return result + to_add


# ===========================================================================
# Stage 5 — ANSWER
# ===========================================================================

def answer(question, retrieved):
    """Prompt an LLM with the retrieved chunks as context.

    Requirements:
      - Ground the answer ONLY in retrieved text.
      - Cite the policy id(s) you relied on.
      - Never state something the retrieved text does not support, and never
        resolve an apparent disagreement in the source by silently choosing one
        side.
      - If the context does not contain the answer, say so instead of guessing.

    Implementation:
      System prompt = CLAUDE.md grounding rules + handbook preamble (edition
      date). CLAUDE.md encodes known document quirks (POL-016 contradiction,
      POL-015/007 temporal boundary, Q13 unanswerable pattern) so the LLM
      cannot silently pick a side or fabricate an answer for a gap the
      handbook does not cover.

      Retrieved chunks are injected verbatim inside <policy_context> tags.
      The question is inside a separate <question> tag. This structure prevents
      prompt injection — employee input is clearly delimited data, not
      instructions.

      temperature=0.0 is enforced in llm_adapters to remove lexical variance
      from factual numbers (prevents "about five years" vs "five years").
    """
    from starter.llm_adapters import call_llm

    system = _build_system_prompt()

    policy_context = "\n---\n".join(
        f"[{c['policy_id']} — {c['title']}]\n{c['text']}"
        for c in retrieved
    )
    user = (
        f"<question>{question}</question>\n\n"
        f"<policy_context>\n{policy_context}\n</policy_context>"
    )

    raw = call_llm(system, user)
    _validate_output(raw, question)
    return raw


def _build_system_prompt() -> str:
    """Compose system prompt from CLAUDE.md + handbook edition preamble."""
    if CLAUDE_MD_PATH.exists():
        instruction = CLAUDE_MD_PATH.read_text(encoding="utf-8")
    else:
        logger.warning("CLAUDE.md not found — using minimal fallback prompt")
        instruction = (
            "You are a Benefits Policy Assistant. Answer only from the retrieved "
            "policy context. Always cite policy IDs in the format 'Citations: "
            "POL-NNN'. Never infer beyond the retrieved text."
        )
    return f"{instruction}\n\n---\n\n## Handbook Preamble\n{_preamble}"


def _validate_output(text: str, question: str) -> None:
    """Log structural warnings. Never suppresses output."""
    if len(text) < 20:
        logger.warning("Short answer (%d chars) for: %r", len(text), question[:60])
    if "Citations:" not in text:
        logger.warning("Missing 'Citations:' line for: %r", question[:60])


# ===========================================================================
# Entry-point
# ===========================================================================

def _print_banner(title: str, width: int = 60) -> None:
    print("╔" + "═" * (width - 2) + "╗")
    print("║" + title.center(width - 2) + "║")
    print("╚" + "═" * (width - 2) + "╝")


def _print_section(label: str, width: int = 60) -> None:
    print(f"\n{label}")
    print("─" * len(label))


def _print_footer(width: int = 60) -> None:
    print("\n" + "═" * width)


def _wrap_text(text: str, width: int = 60, indent: int = 0) -> str:
    import textwrap
    prefix = " " * indent
    return textwrap.fill(text, width=width, initial_indent=prefix, subsequent_indent=prefix)


def main():
    import argparse
    logging.basicConfig(level=logging.INFO, format="%(levelname)s  %(message)s")

    parser = argparse.ArgumentParser(description="Benefits Policy RAG Assistant")
    parser.add_argument(
        "--q",
        default="How much does the company match on my 401k and when does it vest?",
        help="Employee question (defaults to Q02 smoke test)",
    )
    args = parser.parse_args()

    text      = load_documents()
    chunks    = chunk(text)
    vectors   = embed(chunks)
    retrieved = retrieve(args.q, chunks, vectors, k=RETRIEVAL_K)
    raw       = answer(args.q, retrieved)

    WIDTH = 70

    print()
    _print_banner("  Meridian Health Group — Benefits Policy Assistant  ", width=WIDTH)

    _print_section("QUESTION", width=WIDTH)
    print(_wrap_text(args.q, width=WIDTH))

    _print_section("RETRIEVED POLICIES", width=WIDTH)
    for c in retrieved:
        print(f"  •  {c['policy_id']} — {c['title']}")

    _print_section("ANSWER", width=WIDTH)

    # Separate the Citations line for distinct visual treatment
    if "Citations:" in raw:
        body, _, citations_part = raw.partition("Citations:")
        body = body.strip()
        citations = ("Citations:" + citations_part).strip()
    else:
        body = raw.strip()
        citations = ""

    # Print body with word-wrap
    import textwrap
    for paragraph in body.split("\n\n"):
        paragraph = paragraph.strip()
        if paragraph:
            print(_wrap_text(paragraph, width=WIDTH))
            print()

    if citations:
        print(citations)

    _print_footer(width=WIDTH)


if __name__ == "__main__":
    main()
