"""Unit tests for lexicon expansion and fixed-corpus TF-IDF matcher (T-SEM-01..04)."""

from __future__ import annotations

from pathlib import Path

from riskweave.ingest.loader import load_reference
from riskweave.semantic.lexicon import expand_lexicon, load_lexicon
from riskweave.semantic.tfidf_matcher import SemanticMatcher


def test_T_SEM_01_lexicon_expansion(repo_root: Path) -> None:
    lex = load_lexicon(repo_root / "code" / "config")
    expanded = expand_lexicon("OTP delays on conn pool pymt acct 504", lex)
    assert "one time passcode" in expanded
    assert "connection pool" in expanded
    assert "payment" in expanded
    assert "account" in expanded
    assert "gateway timeout" in expanded


def test_T_SEM_02_03_04_ranking_mislabel_and_determinism(repo_root: Path) -> None:
    refs = load_reference(repo_root / "code" / "data" / "synthetic")
    cfg = repo_root / "code" / "config"
    m1 = SemanticMatcher(config_dir=cfg, reference_entities=refs)
    m2 = SemanticMatcher(config_dir=cfg, reference_entities=refs)

    # T-SEM-02: ATO-style text ranks FM-ATO first; capacity text ranks FM-CAP first
    ato_top = m1.top_fms("Credential stuffing wave and empty deviceId on mobile P2P unrecognised transfer", k=3)
    assert ato_top[0][0] == "FM-ATO"
    assert ato_top[0][1] > 0.25

    cap_top = m1.top_fms("DB connection pool saturation and 504 gateway timeouts with high p95 latency", k=3)
    assert cap_top[0][0] == "FM-CAP"
    assert cap_top[0][1] > 0.25

    # T-SEM-03: Wrong category label does not override strong semantic signal
    mislabelled = m1.top_fms("Customer saw unrecognised P2P transfer after new device login Statements", k=3)
    assert mislabelled[0][0] == "FM-ATO"

    # T-SEM-04: Determinism across independent instances
    txt = "Tokenisation vendor upstream latency and SLA report delay"
    assert m1.top_fms(txt, k=3) == m2.top_fms(txt, k=3)
