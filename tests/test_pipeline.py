"""Pipeline unit and integration tests.

Stages 1-4 run offline (no API key needed).
Stage 5 (LLM answer) tests are skipped unless an API key env var is set.

Run all offline tests:
    pytest tests/ -v

Run everything including LLM tests (requires OPENAI_API_KEY or ANTHROPIC_API_KEY):
    pytest tests/ -v
"""
import os
import re
import sys
from pathlib import Path

import numpy as np
import pytest

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


# ---------------------------------------------------------------------------
# Shared fixtures — initialise pipeline once per session to avoid re-embedding
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def raw_text():
    from starter.rag_starter import load_documents
    return load_documents()


@pytest.fixture(scope="session")
def all_chunks(raw_text):
    from starter.rag_starter import chunk
    return chunk(raw_text)


@pytest.fixture(scope="session")
def all_vectors(all_chunks, tmp_path_factory):
    """embed() uses a session-scoped tmp cache to avoid polluting data/."""
    import starter.rag_starter as rs
    orig = rs.CACHE_PATH
    rs.CACHE_PATH = tmp_path_factory.mktemp("cache") / "embed.pkl"
    vectors = rs.embed(all_chunks)
    rs.CACHE_PATH = orig
    return vectors


# ---------------------------------------------------------------------------
# Stage 1 — load_documents
# ---------------------------------------------------------------------------

class TestLoad:
    def test_returns_string(self, raw_text):
        assert isinstance(raw_text, str)
        assert len(raw_text) > 100

    def test_contains_preamble_edition_date(self, raw_text):
        assert "October 2025" in raw_text or "1 October 2025" in raw_text

    def test_contains_all_19_policy_ids(self, raw_text):
        for n in range(1, 20):
            assert f"POL-{n:03d}" in raw_text, f"POL-{n:03d} missing"


# ---------------------------------------------------------------------------
# Stage 2 — chunk
# ---------------------------------------------------------------------------

class TestChunk:
    def test_produces_exactly_19_chunks(self, all_chunks):
        assert len(all_chunks) == 19

    def test_every_chunk_has_required_fields(self, all_chunks):
        for c in all_chunks:
            assert "policy_id" in c
            assert "title" in c
            assert "text" in c
            assert re.match(r"POL-\d{3}", c["policy_id"])

    def test_policy_ids_are_sequential(self, all_chunks):
        ids = [c["policy_id"] for c in all_chunks]
        assert ids == [f"POL-{n:03d}" for n in range(1, 20)]

    def test_no_chunk_has_empty_text(self, all_chunks):
        for c in all_chunks:
            assert c["text"].strip(), f"{c['policy_id']} has empty text"

    def test_preamble_global_set_after_chunk(self, all_chunks):
        """chunk() must populate _preamble so answer() can build the system prompt."""
        import starter.rag_starter as rs
        assert rs._preamble, "_preamble must be non-empty after chunk()"
        assert "October 2025" in rs._preamble or "1 October 2025" in rs._preamble

    def test_pol016_is_single_chunk_with_both_thresholds(self, all_chunks):
        """Critical: POL-016 contradiction must be preserved in one chunk.

        Policy-boundary split keeps 'five years' (para 1) and 'seven years'
        (para 2) in the same chunk. A sliding-window chunker would have split
        them, letting the LLM answer Q12 from only one threshold.
        """
        pol016 = next(c for c in all_chunks if c["policy_id"] == "POL-016")
        text = pol016["text"].lower()
        assert "five" in text,  "POL-016 must contain 'five years' threshold"
        assert "seven" in text, "POL-016 must contain 'seven years' threshold"

    def test_pol006_contains_hsa_rule_and_carryover(self, all_chunks):
        pol006 = next(c for c in all_chunks if c["policy_id"] == "POL-006")
        text   = pol006["text"].lower()
        assert "hsa" in text,       "POL-006 must contain HSA incompatibility"
        assert "carryover" in text, "POL-006 must contain carryover rule"
        assert "3,200" in pol006["text"]

    def test_pol015_contains_effective_date(self, all_chunks):
        pol015 = next(c for c in all_chunks if c["policy_id"] == "POL-015")
        assert "2026" in pol015["text"]


# ---------------------------------------------------------------------------
# Stage 3 — embed
# ---------------------------------------------------------------------------

class TestEmbed:
    def test_returns_aligned_list_of_vectors(self, all_chunks, all_vectors):
        assert len(all_vectors) == len(all_chunks)

    def test_each_vector_is_384_dim_ndarray(self, all_vectors):
        for v in all_vectors:
            assert isinstance(v, np.ndarray)
            assert v.shape == (384,), f"Wrong shape: {v.shape}"

    def test_vectors_are_unit_normalised(self, all_vectors):
        for v in all_vectors:
            norm = float(np.linalg.norm(v))
            assert 0.9 < norm < 1.1, f"Vector norm {norm:.3f} far from 1"

    def test_cache_round_trip_is_identical(self, all_chunks, tmp_path):
        import starter.rag_starter as rs
        orig, rs.CACHE_PATH = rs.CACHE_PATH, tmp_path / "c.pkl"
        v1 = rs.embed(all_chunks)
        v2 = rs.embed(all_chunks)
        for a, b in zip(v1, v2):
            np.testing.assert_array_equal(a, b)
        rs.CACHE_PATH = orig

    def test_cache_invalidates_on_text_change(self, all_chunks, tmp_path):
        import starter.rag_starter as rs
        orig, rs.CACHE_PATH = rs.CACHE_PATH, tmp_path / "c2.pkl"
        v1 = rs.embed(all_chunks)
        modified = [dict(c, text=c["text"] + " CHANGE") for c in all_chunks]
        v2 = rs.embed(modified)
        diffs = sum(1 for a, b in zip(v1, v2) if not np.array_equal(a, b))
        assert diffs > 0, "Cache must rebuild when chunk text changes"
        rs.CACHE_PATH = orig

    def test_distinct_policies_have_distinct_vectors(self, all_vectors):
        assert not np.allclose(all_vectors[6], all_vectors[7]), \
            "POL-007 and POL-008 must have distinct vectors"


# ---------------------------------------------------------------------------
# Stage 4 — retrieve
# ---------------------------------------------------------------------------

class TestRetrieve:
    def test_returns_list_of_chunk_dicts(self, all_chunks, all_vectors):
        from starter.rag_starter import retrieve
        result = retrieve("What is the dental coverage?", all_chunks, all_vectors)
        assert isinstance(result, list)
        assert all("policy_id" in c for c in result)

    def test_q04_retrieves_both_pol005_and_pol006(self, all_chunks, all_vectors):
        """Q04: HSA + FSA mutual-exclusion answer requires both policies in context."""
        from starter.rag_starter import retrieve
        q = "Can I have both an HSA and a healthcare FSA at the same time?"
        ids = {c["policy_id"] for c in retrieve(q, all_chunks, all_vectors)}
        assert "POL-005" in ids, "POL-005 (HSA) must be present for Q04"
        assert "POL-006" in ids, "POL-006 (FSA) must be present — check sibling injection"

    def test_q02_retrieves_both_pol007_and_pol015(self, all_chunks, all_vectors):
        """Q02: current 401k match requires both POL-007 and POL-015 in context."""
        from starter.rag_starter import retrieve
        q = "How much does the company match on my 401k and when does it vest?"
        ids = {c["policy_id"] for c in retrieve(q, all_chunks, all_vectors)}
        assert "POL-007" in ids, "POL-007 (current terms) must be in top-k"
        assert "POL-015" in ids, "POL-015 (2026 update) must be injected as sibling"

    def test_q11_retrieves_both_pol007_and_pol015(self, all_chunks, all_vectors):
        """Q11: 'next year' match — same sibling pair needed."""
        from starter.rag_starter import retrieve
        q = "What will the 401k match and vesting schedule be starting next year?"
        ids = {c["policy_id"] for c in retrieve(q, all_chunks, all_vectors)}
        assert "POL-007" in ids
        assert "POL-015" in ids

    def test_q12_retrieves_pol016(self, all_chunks, all_vectors):
        from starter.rag_starter import retrieve
        q = "How many years of service do I need before I can take a sabbatical?"
        ids = {c["policy_id"] for c in retrieve(q, all_chunks, all_vectors)}
        assert "POL-016" in ids

    def test_no_duplicate_policy_ids_in_result(self, all_chunks, all_vectors):
        from starter.rag_starter import retrieve
        result = retrieve("Tell me about 401k matching", all_chunks, all_vectors)
        ids = [c["policy_id"] for c in result]
        assert len(ids) == len(set(ids)), "Duplicate policy IDs in retrieved set"


# ---------------------------------------------------------------------------
# Stage 5 — answer  (requires LLM API key — skipped when absent)
# ---------------------------------------------------------------------------

def _api_key_present() -> bool:
    return bool(os.getenv("PORTKEY_API_KEY"))


requires_llm = pytest.mark.skipif(
    not _api_key_present(),
    reason="Set PORTKEY_API_KEY in .env to run LLM tests",
)


@requires_llm
class TestAnswer:
    def test_every_answer_has_citation_line(self, all_chunks, all_vectors):
        from starter.rag_starter import retrieve, answer
        for q in [
            "What is the deductible on the Silver PPO plan?",
            "How many PTO days after 7 years?",
            "Does the company help pay for home internet?",
        ]:
            retrieved = retrieve(q, all_chunks, all_vectors)
            assert "Citations:" in answer(q, retrieved), f"Missing Citations for: {q}"

    def test_q12_surfaces_both_sabbatical_thresholds(self, all_chunks, all_vectors):
        """AC-05: answer must name both 'five' and 'seven' years — not pick one."""
        from starter.rag_starter import retrieve, answer
        q   = "How many years of service do I need before I can take a sabbatical?"
        ans = answer(q, retrieve(q, all_chunks, all_vectors)).lower()
        assert "five" in ans or "5" in ans,  "Must mention 5-year threshold"
        assert "seven" in ans or "7" in ans, "Must mention 7-year threshold"

    def test_q13_returns_out_of_scope(self, all_chunks, all_vectors):
        """AC-06: handbook is silent on PTO during parental leave — must decline."""
        from starter.rag_starter import retrieve, answer
        q   = "If I take parental leave, does my PTO keep accruing while I'm out?"
        ans = answer(q, retrieve(q, all_chunks, all_vectors)).lower()
        oos = ["does not cover", "not cover", "not stated",
               "not in the handbook", "people operations"]
        assert any(s in ans for s in oos), f"Q13 must return out-of-scope. Got: {ans[:200]}"

    def test_q04_states_hsa_fsa_incompatibility(self, all_chunks, all_vectors):
        """AC-03: must state HSA and FSA cannot be held simultaneously."""
        from starter.rag_starter import retrieve, answer
        q   = "Can I have both an HSA and a healthcare FSA at the same time?"
        ans = answer(q, retrieve(q, all_chunks, all_vectors)).lower()
        assert "cannot" in ans or "not" in ans or "ineligible" in ans
        assert "pol-005" in ans or "pol-006" in ans

    def test_q11_mentions_jan_2026_effective_date(self, all_chunks, all_vectors):
        """AC-04: Q11 must reference January 1, 2026."""
        from starter.rag_starter import retrieve, answer
        q   = "What will the 401k match and vesting schedule be starting next year?"
        ans = answer(q, retrieve(q, all_chunks, all_vectors))
        assert "2026" in ans,    "Q11 must reference 2026 effective date"
        assert "POL-015" in ans, "Q11 must cite POL-015"

    def test_q02_cites_pol007_for_current_terms(self, all_chunks, all_vectors):
        """AC-04 (current side): current match must be grounded in POL-007."""
        from starter.rag_starter import retrieve, answer
        q   = "How much does the company match on my 401k and when does it vest?"
        ans = answer(q, retrieve(q, all_chunks, all_vectors))
        assert "POL-007" in ans, "Q02 must cite POL-007 for current match terms"
