import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from tripwire.corpus import load_corpus


def test_real_sourced_docs_have_source_url():
    docs = {d.doc_id: d for d in load_corpus(ROOT / "data" / "guidelines")}
    assert docs["aspirin-2016"].source_url is not None
    assert docs["aspirin-2016"].source_url.startswith("https://")
    assert docs["aspirin-2016"].superseded_by == "aspirin-2022"
    assert docs["aspirin-2022"].supersedes == "aspirin-2016"


def test_synthetic_docs_have_no_source_url():
    docs = {d.doc_id: d for d in load_corpus(ROOT / "data" / "guidelines")}
    assert docs["htn-2018"].source_url is None
