import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from tripwire.agents.conflict_check import check_conflicts
from tripwire.corpus import load_corpus
from tripwire.retrieval import RetrievedChunk


def _chunks_for(doc_ids: set[str]) -> list[RetrievedChunk]:
    docs = load_corpus(ROOT / "data" / "guidelines")
    return [RetrievedChunk(doc=d, score=1.0) for d in docs if d.doc_id in doc_ids]


def test_flags_conflict_when_both_versions_retrieved():
    chunks = _chunks_for({"htn-2018", "htn-2023"})
    result = check_conflicts(chunks)
    assert len(result.conflicts) == 1
    assert result.conflicts[0].old_doc_id == "htn-2018"
    assert result.conflicts[0].new_doc_id == "htn-2023"


def test_flags_stale_when_only_old_version_retrieved():
    chunks = _chunks_for({"htn-2018"})
    result = check_conflicts(chunks)
    assert result.conflicts == []
    assert result.stale_refs == ["htn-2018"]


def test_no_conflict_for_unrelated_docs():
    chunks = _chunks_for({"asthma-2021", "lipid-2022"})
    result = check_conflicts(chunks)
    assert result.conflicts == []
    assert result.stale_refs == []
