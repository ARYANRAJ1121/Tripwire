import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from tripwire.agents.conflict_check import Conflict, ConflictResult
from tripwire.agents.verifier import verify
from tripwire.corpus import load_corpus
from tripwire.retrieval import RetrievedChunk

_NO_CONFLICT = ConflictResult(conflicts=[], stale_refs=[])


def _chunks_for(doc_ids: set[str]) -> list[RetrievedChunk]:
    docs = load_corpus(ROOT / "data" / "guidelines")
    return [RetrievedChunk(doc=d, score=1.0) for d in docs if d.doc_id in doc_ids]


def test_rejects_bare_citation_marker():
    result = verify("[htn-2023] [1]", _chunks_for({"htn-2023"}), _NO_CONFLICT)
    assert not result.verified
    assert any("citation marker" in r for r in result.reasons)


def test_rejects_fabricated_citation():
    result = verify(
        "The treatment is a thiazide diuretic [not-a-real-doc].", _chunks_for({"htn-2018"}), _NO_CONFLICT
    )
    assert not result.verified
    assert any("unknown doc_id" in r for r in result.reasons)


def test_accepts_well_formed_grounded_answer():
    result = verify(
        "The 2018 guideline recommends a thiazide diuretic as first-line therapy [htn-2018].",
        _chunks_for({"htn-2018"}),
        _NO_CONFLICT,
    )
    assert result.verified


def test_rejects_conflict_not_surfaced():
    conflicts = ConflictResult(
        conflicts=[Conflict(old_doc_id="htn-2018", new_doc_id="htn-2023", reason="x")], stale_refs=[]
    )
    result = verify(
        "The recommended therapy is an ACE inhibitor [htn-2023].",
        _chunks_for({"htn-2018", "htn-2023"}),
        conflicts,
    )
    assert not result.verified
    assert any("not both cited" in r for r in result.reasons)


def test_accepts_conflict_correctly_surfaced():
    conflicts = ConflictResult(
        conflicts=[Conflict(old_doc_id="htn-2018", new_doc_id="htn-2023", reason="x")], stale_refs=[]
    )
    result = verify(
        "Guidance changed: the 2018 guideline [htn-2018] recommended a thiazide diuretic, "
        "but this was updated in [htn-2023] to recommend an ACE inhibitor instead.",
        _chunks_for({"htn-2018", "htn-2023"}),
        conflicts,
    )
    assert result.verified
