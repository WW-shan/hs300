from __future__ import annotations

import ast
import hashlib
import json
import re
from itertools import pairwise
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RESEARCH = ROOT / "data" / "factor_research" / "research"
RUNNER = ROOT / "scripts" / "research_r607_research_synthesis.py"
PREREG = RESEARCH / "r607_research_synthesis_preregistration.json"
RESULT = RESEARCH / "r607_research_synthesis_result.json"
MARKDOWN = RESEARCH / "r607_research_synthesis_result.md"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verified_json(path: Path) -> dict:
    sidecar = path.with_name(path.name + ".sha256")
    assert sidecar.is_file(), sidecar
    parts = sidecar.read_text(encoding="ascii").strip().split()
    assert parts == [sha256(path), path.name]
    return json.loads(path.read_text(encoding="utf-8"))


def runner_constants() -> dict[str, str]:
    assert RUNNER.is_file()
    tree = ast.parse(RUNNER.read_text(encoding="utf-8"))
    constants: dict[str, str] = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if not isinstance(target, ast.Name):
            continue
        try:
            value = ast.literal_eval(node.value)
        except (ValueError, TypeError):
            continue
        if isinstance(value, str):
            constants[target.id] = value
    return constants


def source_results() -> dict[str, Path]:
    found: dict[str, Path] = {}
    for path in sorted(RESEARCH.glob("*_result.json")):
        match = re.match(r"r(\d+)", path.name, re.IGNORECASE)
        if match and 576 <= int(match.group(1)) <= 606:
            payload = verified_json(path)
            found[payload["research_id"]] = path
    return found


def test_r607_static_contract_declarations() -> None:
    constants = runner_constants()
    assert constants["RESEARCH_ID"] == "R607"
    assert constants["RESEARCH_TYPE"] == "derived_analysis_only"
    assert constants["RESEARCH_PREREGISTRATION"] == (
        "data/factor_research/research/r607_research_synthesis_preregistration.json"
    )


def test_r607_frozen_preregistration_and_runner_binding() -> None:
    payload = verified_json(PREREG)
    assert payload["research_type"] == "derived_analysis_only"
    assert payload["study_scope"] == "research_only"
    assert payload["runner"] == "scripts/research_r607_research_synthesis.py"
    assert payload["runner_sha256"] == sha256(RUNNER)
    assert payload["output_policy"] == {
        "active_version": None,
        "orders_generated": False,
        "paper_target_generated": False,
        "production_enabled": False,
    }
    standard = payload["parameters"]["standard_validation"]
    assert standard["gbm"]["status"] == "not_applicable"
    assert standard["parameter_mc"]["status"] == "not_applicable"


def test_r607_synthesis_is_exhaustive_and_hash_bound() -> None:
    payload = verified_json(RESULT)
    assert payload["research_type"] == "derived_analysis_only"
    assert payload["conclusion"] == "diagnostic_only"
    assert payload["output_policy"]["active_version"] is None
    receipt = payload["metrics"]["standard_validation"]
    assert receipt["gbm"]["status"] == "not_applicable"
    assert receipt["parameter_mc"]["status"] == "not_applicable"

    sources = source_results()
    assert len(sources) == 53
    assert len(set(payload["source_result_hashes"])) == 53
    assert set(payload["source_result_hashes"]) == {
        sha256(path) for path in sources.values()
    }

    inventory = payload["metrics"]["classification_index"]
    assert len(inventory) == 53
    assert set(inventory) == set(sources)
    counts = payload["metrics"]["classification_counts"]
    assert counts == {
        "positive_conclusion": 14,
        "negative_knowledge": 37,
        "diagnostic_evidence": 2,
    }

    chain = payload["metrics"]["evidence_chain"]
    assert [stage["research_id"] for stage in chain] == [
        "R576",
        "R577",
        "R577A",
        "R578",
        "R592",
        "R593",
        "R599",
        "R602",
    ]
    assert chain[0]["upstream_result_sha256"] is None
    for upstream, downstream in pairwise(chain):
        assert downstream["upstream_result_sha256"] == upstream["binding"]["result_sha256"]
        assert downstream["upstream_hash_bound"] is True


def test_r607_markdown_sidecar() -> None:
    text = MARKDOWN.read_text(encoding="utf-8")
    assert "R607" in text
    assert "本地数据已穷尽" in text
    assert "前向 OOS 监控" in text
    assert MARKDOWN.with_name(MARKDOWN.name + ".sha256").read_text(encoding="ascii") == (
        f"{sha256(MARKDOWN)}  {MARKDOWN.name}\n"
    )
