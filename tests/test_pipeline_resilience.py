import sys
from pathlib import Path
from unittest.mock import MagicMock

import httpx
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from tripwire import pipeline
from tripwire.corpus import load_corpus
from tripwire.retrieval import BM25Retriever


@pytest.fixture
def retriever():
    docs = load_corpus(ROOT / "data" / "guidelines")
    return BM25Retriever(docs)


def test_gateway_connection_failure_returns_structured_result_not_exception(retriever):
    client = MagicMock()
    client.chat.side_effect = httpx.ConnectError("connection refused")

    result = pipeline.run("What is first-line therapy for hypertension?", retriever, client, model="x")

    assert result.failed is True
    assert result.error_type == "ConnectError"
    assert result.answer is None
    assert result.verified is False


def test_gateway_timeout_returns_structured_result_not_exception(retriever):
    client = MagicMock()
    client.chat.side_effect = httpx.ReadTimeout("timed out")

    result = pipeline.run("What is first-line therapy for hypertension?", retriever, client, model="x")

    assert result.failed is True
    assert result.error_type == "ReadTimeout"
