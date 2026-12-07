"""Guard tests enforcing isolation, no scenario hard-coding, and security hygiene (PLAN.md §26.2)."""

from __future__ import annotations

import ast
import csv
import re
from pathlib import Path

from riskweave.settings import Settings


def test_T_DATA_04_evaluation_isolation(repo_root: Path) -> None:
    """Only riskweave/evaluation and code/test may reference data/evaluation or expected_outcomes."""
    src_root = repo_root / "code" / "src" / "riskweave"
    forbidden_markers = ("data/evaluation", "expected_outcomes", "scenario_narrative")
    violations: list[str] = []

    for py_file in sorted(src_root.rglob("*.py")):
        rel = py_file.relative_to(src_root).as_posix()
        if rel.startswith("evaluation/"):
            continue
        text = py_file.read_text(encoding="utf-8")
        for marker in forbidden_markers:
            if marker in text:
                violations.append(f"{rel}: contains '{marker}'")
        if rel == "api/routers_insights_eval.py":
            continue
        tree = ast.parse(text, filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module and "riskweave.evaluation" in node.module:
                violations.append(f"{rel}: imports {node.module}")
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if "riskweave.evaluation" in alias.name:
                        violations.append(f"{rel}: imports {alias.name}")

    assert not violations, f"Evaluation isolation violated: {violations}"


def test_T_DATA_05_no_scenario_hardcoding(repo_root: Path) -> None:
    """Core detection/graph/temporal/semantic/explain packages must never hard-code dataset IDs or dates."""
    src_root = repo_root / "code" / "src" / "riskweave"
    protected_dirs = ("detection", "graph", "temporal", "semantic", "explain")
    forbidden_patterns = [
        re.compile(r"\bSCN-\d+\b"),
        re.compile(r"\b2026-(?:09|10|11)-\d{2}\b"),
        re.compile(r"\b(?:APP|CTL|KRI|FM|VND|OU|PRC|RT)-[A-Z0-9-]+\b"),
    ]

    # Also include any entity IDs present in synthetic reference CSVs if generated
    ref_dir = repo_root / "code" / "data" / "synthetic" / "reference"
    csv_ids: set[str] = set()
    if ref_dir.exists():
        for csv_path in sorted(ref_dir.glob("*.csv")):
            with csv_path.open("r", encoding="utf-8") as fh:
                reader = csv.reader(fh)
                headers = next(reader, None)
                if not headers:
                    continue
                for row in reader:
                    if row and re.match(r"^[A-Z]{2,4}-[A-Z0-9-]+$", row[0]):
                        csv_ids.add(row[0])

    hits: list[str] = []
    for subdir in protected_dirs:
        target = src_root / subdir
        if not target.exists():
            continue
        for py_file in sorted(target.rglob("*.py")):
            rel = py_file.relative_to(src_root).as_posix()
            for lineno, line in enumerate(py_file.read_text(encoding="utf-8").splitlines(), start=1):
                for pat in forbidden_patterns:
                    if pat.search(line):
                        hits.append(f"{rel}:{lineno}: matched {pat.pattern}")
                for entity_id in csv_ids:
                    if entity_id in line:
                        hits.append(f"{rel}:{lineno}: contains entity ID {entity_id}")

    assert not hits, f"Scenario/dataset hard-coding found: {hits}"


def test_T_SEC_01_no_secret_patterns(repo_root: Path) -> None:
    """Scan code, config, and docs for accidental committed secret patterns."""
    prefixes = [
        "sk" + "-",
        "sk" + "-ant-",
        "AK" + "IA",
        "gh" + "p_",
        "-----" + "BEGIN ",
    ]
    scan_dirs = [
        repo_root / "code" / "src",
        repo_root / "code" / "config",
        repo_root / "docs",
        repo_root / "artifacts",
    ]
    hits: list[str] = []
    for root in scan_dirs:
        if not root.exists():
            continue
        for path in sorted(root.rglob("*")):
            if not path.is_file() or path.suffix in {".png", ".jpg", ".pdf", ".pptx", ".db"}:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for pfx in prefixes:
                if pfx in text:
                    hits.append(f"{path.relative_to(repo_root)} contains '{pfx}'")
    assert not hits, f"Potential secret markers found: {hits}"


def test_T_SEC_02_env_example_docker_compatible_and_boots(repo_root: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Verify .env.example parses cleanly as a Docker env-file and boots Settings."""
    env_path = repo_root / ".env.example"
    assert env_path.exists()
    parsed: dict[str, str] = {}
    for lineno, raw_line in enumerate(env_path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw_line.rstrip("\n")
        if not line or line.startswith("#"):
            continue
        assert "=" in line, f"Line {lineno} missing '=': {line!r}"
        key, val = line.split("=", 1)
        assert key == key.strip() and key, f"Invalid key on line {lineno}"
        assert "#" not in val, f"Inline comment forbidden in Docker env-file (line {lineno}): {line!r}"
        assert not (val.startswith('"') or val.startswith("'")), f"Quotes forbidden (line {lineno})"
        assert val == val.strip(), f"Surrounding whitespace forbidden (line {lineno})"
        parsed[key] = val

    for k, v in parsed.items():
        if k == "DB_PATH":
            monkeypatch.setenv(k, str(tmp_path / "boot.db"))
        else:
            monkeypatch.setenv(k, v)
    s = Settings(_env_file=None)
    assert s.APP_PORT == 8080
    assert s.LLM_PROVIDER == "none"
    assert s.EMBEDDINGS == "tfidf"
