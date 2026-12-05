import sys
from pathlib import Path
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from tripwire import pipeline
from tripwire.agents.semantic_verifier import semantic_verify
from tripwire.corpus import load_corpus
from tripwire.gateway_client import ChatResult
from tripwire.retrieval import RetrievedChunk


def _chat_result(text: str) -> ChatResult:
    return ChatResult(text=text, latency_s=0.01, prompt_tokens=10, completion_tokens=10, cost_usd=0.0)


def _htn_2018_chunk() -> RetrievedChunk:
    docs = {d.doc_id: d for d in load_corpus(ROOT / "data" / "guidelines")}
    return RetrievedChunk(doc=docs["htn-2018"], score=1.0)


class _FakeRetriever:
    """Returns a fixed chunk set regardless of query -- isolates this test from
    BM25's real (and sometimes noisy) retrieval over the full corpus."""

    def __init__(self, chunks):
        self._chunks = chunks

    def retrieve(self, query: str, k: int = 3):
        return self._chunks


def test_semantic_verify_parses_grounded_true():
    client = MagicMock()
    client.chat.return_value = _chat_result('{"grounded": true, "issues": []}')
    result = semantic_verify("answer text", [_htn_2018_chunk()], client, model="x")
    assert result.grounded is True
    assert result.issues == []
    assert result.parse_failed is False


def test_semantic_verify_fails_closed_on_unparseable_response():
    client = MagicMock()
    client.chat.return_value = _chat_result("I think this looks fine honestly")
    result = semantic_verify("answer text", [_htn_2018_chunk()], client, model="x")
    assert result.grounded is False
    assert result.parse_failed is True


def test_semantic_verify_reports_issues_when_not_grounded():
    client = MagicMock()
    client.chat.return_value = _chat_result(
        '{"grounded": false, "issues": ["applies 60+ guidance to a 55-year-old"]}'
    )
    result = semantic_verify("answer text", [_htn_2018_chunk()], client, model="x")
    assert result.grounded is False
    assert result.issues == ["applies 60+ guidance to a 55-year-old"]


def test_pipeline_retries_when_heuristic_passes_but_semantic_check_fails():
    retriever = _FakeRetriever([_htn_2018_chunk()])
    client = MagicMock()
    client.chat.side_effect = [
        _chat_result("The first-line therapy is a thiazide diuretic, per [htn-2018]."),  # draft 1
        _chat_result('{"grounded": false, "issues": ["conflates age bracket"]}'),  # semantic check 1: fails
        _chat_result("Corrected: thiazide diuretic is first-line, per [htn-2018]."),  # draft 2 (retry)
        _chat_result('{"grounded": true, "issues": []}'),  # semantic check 2: passes
    ]

    result = pipeline.run("some query", retriever, client, model="x")

    assert result.verified is True
    assert result.retries == 1
    assert result.semantic_checked is True
    assert client.chat.call_count == 4


def test_pipeline_does_not_call_semantic_check_when_heuristic_fails():
    retriever = _FakeRetriever([_htn_2018_chunk()])
    client = MagicMock()
    # Bare citation marker -> fails the heuristic check before any semantic call would happen.
    client.chat.side_effect = [_chat_result("[htn-2018]"), _chat_result("[htn-2018]")]

    result = pipeline.run("some query", retriever, client, model="x")

    assert result.verified is False
    assert result.semantic_checked is False
    assert client.chat.call_count == 2  # 2 synthesize attempts, 0 semantic checks


def test_pipeline_skips_semantic_check_when_disabled():
    retriever = _FakeRetriever([_htn_2018_chunk()])
    client = MagicMock()
    client.chat.return_value = _chat_result("The first-line therapy is a thiazide diuretic [htn-2018].")

    result = pipeline.run("some query", retriever, client, model="x", semantic_check=False)

    assert result.verified is True
    assert result.semantic_checked is False
    assert client.chat.call_count == 1
