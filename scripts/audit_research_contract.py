#!/usr/bin/env python3
"""Audit mandatory research-contract conformance for repository runners."""

from __future__ import annotations

import ast
import hashlib
import json
import sys
from datetime import UTC
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.factor_research.research_contract import (
    PROSPECTIVE_FORMAL_GOVERNANCE_EFFECTIVE_AT,
    STANDARD_VALIDATION_EFFECTIVE_AT,
    ResearchPreregistration,
    ResearchResultEnvelope,
    validate_result_for_preregistration,
)
from app.factor_research.trial_registry import TrialRegistry

RESEARCH = ROOT / "data/factor_research/research"
GRANDFATHER = RESEARCH / "research_contract_grandfather_2026-11-24.json"
DECLARATION_AMENDMENT = RESEARCH / "research_contract_declaration_amendment.json"
SUPERSEDED_UNRUN = RESEARCH / "r804_superseded_unrun_amendment.json"
UNRUN_DISPOSITION = RESEARCH / "r804_unrun_disposition_amendment.json"
OUTPUT = RESEARCH / "research_contract_audit_2026-11-24.json"
# These corrected monthly NAV replays are versioned evidence helpers.  Their
# preregistrations intentionally use the replay-specific evidence schema rather
# than the prospective ResearchPreregistration model.  Keep their own artifact
# hash binding in the audit instead of treating them as undeclared research
# runners.
VERSIONED_REPLAY_HELPERS = {
    "data/strategies/ai/.iterations/ai_hs300_multi_factor_rank/evidence/run_r343_gold_trend_proxy_v2.py": "data/strategies/ai/.iterations/ai_hs300_multi_factor_rank/evidence/r343_gold_trend_proxy_v2_preregistration.json",
    "data/strategies/ai/.iterations/ai_hs300_multi_factor_rank/evidence/run_r344_extended_window_v2.py": "data/strategies/ai/.iterations/ai_hs300_multi_factor_rank/evidence/r344_extended_window_v2_preregistration.json",
    "data/strategies/ai/.iterations/ai_hs300_multi_factor_rank/evidence/run_r349_defensive_dual_momentum_v2.py": "data/strategies/ai/.iterations/ai_hs300_multi_factor_rank/evidence/r349_defensive_dual_momentum_v2_preregistration.json",
}
PYTHON311_RUNNER_COMPATIBILITY_ATTESTATION = (
    "docs/research-audits/2026-12-24-python311-runner-compatibility-attestation.json"
)
_PYTHON311_COMPATIBILITY_HISTORICAL_RECORD = (
    "data/factor_research/research/research_conformance_audit_2026-11-23.json"
)
_PYTHON311_COMPATIBILITY_PREVIOUS_HASHES = {
    "scripts/research_r629_coverage_irreparability_and_status.py": (
        "947116febcf7a197d55acf78fdd5779a462ba08f1caffa6112561f17c1640be6"
    ),
    "scripts/research_r629b_coverage_irreparability_and_status.py": (
        "a0e04cd96037a543a33fd87a6120bf7353841d02e1dd4682918ce110f6f538d4"
    ),
    "scripts/research_r629c_coverage_irreparability_and_status.py": (
        "afb4490a180f10a24cc6401ae2b0e0ae9eaf7e5079a12e3595fc754c8dff8e85"
    ),
}

RECOVERY_ATTEMPT_ALIASES = {
    "data/factor_research/research/r676_vol_price_corr_residual_preregistration_v2.json": (
        "data/factor_research/research/r676_vol_price_corr_residual_v2_attempt.json"
    ),
    "data/factor_research/research/r676_vol_price_corr_residual_preregistration_v3.json": (
        "data/factor_research/research/r676_vol_price_corr_residual_v3_attempt.json"
    ),
    "data/factor_research/research/r677_turnover_z_preregistration.json": (
        "data/factor_research/research/r677_turnover_z_preflight_attempt1.json"
    ),
}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_python311_runner_compatibility_attestation(
    root: Path,
) -> dict[str, tuple[str, str]]:
    """Load the narrowly scoped append-only R629 syntax compatibility record.

    The previous hashes are immutable preregistration/conformance bindings. The
    attestation can bridge only those exact runner paths and only when both the
    attestation sidecar and current source bytes match.
    """
    path = root / PYTHON311_RUNNER_COMPATIBILITY_ATTESTATION
    side = path.with_name(path.name + ".sha256")
    if not path.is_file() or not side.is_file():
        raise ValueError("Python 3.11 runner compatibility attestation or sidecar missing")
    side_parts = side.read_text(encoding="ascii").split()
    if side_parts != [digest(path), path.name]:
        raise ValueError("Python 3.11 runner compatibility attestation sidecar invalid")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Python 3.11 runner compatibility attestation invalid JSON") from exc
    expected_fields = {
        "schema_version",
        "recorded_at",
        "purpose",
        "historical_record",
        "policy",
        "runners",
    }
    if not isinstance(payload, dict) or set(payload) != expected_fields:
        raise ValueError("Python 3.11 runner compatibility attestation fields invalid")
    if (
        payload.get("schema_version") != 1
        or payload.get("historical_record") != _PYTHON311_COMPATIBILITY_HISTORICAL_RECORD
        or not isinstance(payload.get("purpose"), str)
        or not payload["purpose"].strip()
        or not isinstance(payload.get("policy"), str)
        or not payload["policy"].strip()
        or not isinstance(payload.get("recorded_at"), str)
        or not payload["recorded_at"].strip()
    ):
        raise ValueError("Python 3.11 runner compatibility attestation metadata invalid")
    rows = payload.get("runners")
    if not isinstance(rows, list) or len(rows) != len(_PYTHON311_COMPATIBILITY_PREVIOUS_HASHES):
        raise ValueError("Python 3.11 runner compatibility attestation runner set invalid")
    result: dict[str, tuple[str, str]] = {}
    for row in rows:
        if not isinstance(row, dict) or set(row) != {
            "path", "previous_sha256", "current_sha256", "change"
        }:
            raise ValueError("Python 3.11 runner compatibility attestation row invalid")
        runner = row.get("path")
        previous = row.get("previous_sha256")
        current = row.get("current_sha256")
        change = row.get("change")
        if not isinstance(runner, str) or runner in result:
            raise ValueError("Python 3.11 runner compatibility attestation path duplicated or invalid")
        if runner not in _PYTHON311_COMPATIBILITY_PREVIOUS_HASHES:
            raise ValueError("Python 3.11 runner compatibility attestation path unexpected")
        if previous != _PYTHON311_COMPATIBILITY_PREVIOUS_HASHES[runner]:
            raise ValueError("Python 3.11 runner compatibility attestation historical hash invalid")
        if not _is_sha256(current) or not isinstance(change, str) or not change.strip():
            raise ValueError("Python 3.11 runner compatibility attestation current hash invalid")
        runner_path = root / runner
        if not runner_path.is_file() or digest(runner_path) != current:
            raise ValueError("Python 3.11 runner compatibility attestation current bytes mismatch")
        result[runner] = (previous, current)
    if set(result) != set(_PYTHON311_COMPATIBILITY_PREVIOUS_HASHES):
        raise ValueError("Python 3.11 runner compatibility attestation runner set incomplete")
    return result


def _runner_hash_matches_or_is_attested(
    root: Path, runner: str, historical_sha: str, current_sha: str
) -> bool:
    if historical_sha == current_sha:
        return True
    try:
        compatibility = _load_python311_runner_compatibility_attestation(root)
    except (OSError, UnicodeDecodeError, ValueError):
        return False
    return compatibility.get(runner) == (historical_sha, current_sha)


def sidecar(path: Path) -> None:
    path.with_name(path.name + ".sha256").write_text(
        f"{digest(path)}  {path.name}\n", encoding="ascii"
    )


def runner_paths(root: Path) -> list[Path]:
    return sorted((root / "scripts").glob("research_*.py")) + sorted(
        (root / "data/strategies/ai/.iterations").rglob("evidence/run_*.py")
    )


def top_level_assignments(path: Path) -> dict[str, Any]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    result: dict[str, Any] = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if not isinstance(target, ast.Name):
            continue
        try:
            result[target.id] = ast.literal_eval(node.value)
        except (ValueError, SyntaxError):
            continue
    return result


def _relative(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def _versioned_replay_helper_row(
    root: Path, relative: str, path: Path, current: str
) -> tuple[dict[str, Any] | None, str | None]:
    """Validate a replay helper's evidence-local binding.

    The R343-v2/R344-v2/R349-v2 files predate the current typed contract
    envelope and are covered by their own preregistration ``artifact_sha256``
    record plus result sidecar.  They are evidence helpers, not additional
    prospective experiments.
    """
    prereg_rel = VERSIONED_REPLAY_HELPERS.get(relative)
    if prereg_rel is None:
        return None, None
    prereg_path = root / prereg_rel
    if not prereg_path.is_file():
        return None, f"versioned_replay_helper_preregistration_missing:{relative}"
    prereg_sidecar = prereg_path.with_name(prereg_path.name + ".sha256")
    if (
        not prereg_sidecar.is_file()
        or prereg_sidecar.read_text(encoding="ascii").split()[:1] != [digest(prereg_path)]
    ):
        return None, f"versioned_replay_helper_preregistration_sidecar_invalid:{relative}"
    try:
        payload = json.loads(prereg_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None, f"versioned_replay_helper_preregistration_invalid:{relative}"
    artifact = payload.get("artifact_sha256")
    if not isinstance(artifact, dict) or artifact.get("runner") != current:
        return None, f"versioned_replay_helper_runner_hash_mismatch:{relative}"
    stem = prereg_path.name.removesuffix("_preregistration.json")
    result_path = prereg_path.with_name(stem + ".json")
    result_sidecar = result_path.with_name(result_path.name + ".sha256")
    if not result_path.is_file() or not result_sidecar.is_file():
        return None, f"versioned_replay_helper_result_missing:{relative}"
    if result_sidecar.read_text(encoding="ascii").split()[0] != digest(result_path):
        return None, f"versioned_replay_helper_result_sidecar_invalid:{relative}"
    try:
        result_payload = json.loads(result_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None, f"versioned_replay_helper_result_invalid:{relative}"
    if (
        not isinstance(result_payload, dict)
        or result_payload.get("preregistration_sha256") != digest(prereg_path)
        or result_payload.get("runner_sha256") != current
    ):
        return None, f"versioned_replay_helper_result_binding_invalid:{relative}"
    return (
        {
            "path": relative,
            "sha256": current,
            "status": "versioned_replay_helper",
            "preregistration": prereg_rel,
            "contract_required": False,
        },
        None,
    )


_STANDARD_PARAMETER_MODULE = "app.factor_research.standard_parameter_mc"
_STANDARD_PARAMETER_FUNCTION = "select_standard_parameter"


def _is_sha256(value: Any) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(character in "0123456789abcdef" for character in value)
    )


def _declared_runner_hashes(payload: Any) -> set[str]:
    """Collect only explicit runner digests, not arbitrary artifact hashes."""
    hashes: set[str] = set()

    def walk(value: Any, key: str | None = None) -> None:
        if isinstance(value, dict):
            for child_key, child in value.items():
                child_name = child_key if isinstance(child_key, str) else None
                if (
                    isinstance(child, str)
                    and _is_sha256(child)
                    and (
                        child_name == "runner_sha256"
                        or (child_name or "").endswith("_runner_sha256")
                    )
                ):
                    hashes.add(child)
                walk(child, child_name)
        elif isinstance(value, list):
            for child in value:
                walk(child, key)

    walk(payload)
    return hashes


class _ScriptModule:
    def __init__(self, path: Path, tree: ast.Module) -> None:
        self.path = path
        self.tree = tree
        self.functions: dict[str, ast.FunctionDef | ast.AsyncFunctionDef] = {}
        self.standard_functions: set[str] = set()
        self.standard_modules: set[str] = set()
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self.functions[node.name] = node
            elif isinstance(node, ast.ImportFrom):
                if node.module == _STANDARD_PARAMETER_MODULE:
                    for alias in node.names:
                        if alias.name == _STANDARD_PARAMETER_FUNCTION:
                            self.standard_functions.add(alias.asname or alias.name)
                elif node.module == "app.factor_research":
                    for alias in node.names:
                        if alias.name == "standard_parameter_mc":
                            self.standard_modules.add(alias.asname or alias.name)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == _STANDARD_PARAMETER_MODULE and alias.asname:
                        self.standard_modules.add(alias.asname)


def _scope_nodes(statements: list[ast.stmt]):
    """Walk one scope without following nested functions, lambdas or classes."""
    stack: list[ast.AST] = list(statements)
    while stack:
        node = stack.pop()
        if isinstance(
            node,
            (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef),
        ):
            continue
        yield node
        stack.extend(ast.iter_child_nodes(node))


class _StandardParameterCallAudit:
    """Resolve only static, source-backed helper delegation to the standard selector."""

    def __init__(self, root: Path, bound_runner_hashes: set[str]) -> None:
        self.root = root
        self.scripts = (root / "scripts").resolve()
        self.bound_runner_hashes = bound_runner_hashes
        self._modules: dict[Path, _ScriptModule] = {}
        self._module_globals: dict[Path, dict[str, _ScriptModule | str]] = {}
        self._provider_stack: set[tuple[Path, str]] = set()

    def has_call(self, runner: Path) -> bool:
        module = self._module(runner.resolve())
        if module is None:
            return False
        return self._scan_block(
            module,
            module.tree.body,
            self._globals(module),
            set(),
        )

    def _module(self, path: Path) -> _ScriptModule | None:
        cached = self._modules.get(path)
        if cached is not None:
            return cached
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (OSError, SyntaxError, UnicodeDecodeError):
            return None
        module = _ScriptModule(path, tree)
        self._modules[path] = module
        return module

    def _globals(self, module: _ScriptModule) -> dict[str, _ScriptModule | str]:
        cached = self._module_globals.get(module.path)
        if cached is not None:
            return cached
        self._module_globals[module.path] = {}
        globals_ = self._bindings(module, module.tree.body, {})
        self._module_globals[module.path] = globals_
        return globals_

    def _bindings(
        self,
        module: _ScriptModule,
        statements: list[ast.stmt],
        inherited: dict[str, _ScriptModule | str],
    ) -> dict[str, _ScriptModule | str]:
        bindings = dict(inherited)
        nodes = list(_scope_nodes(statements))
        assignments: list[tuple[str, ast.expr]] = []
        for node in nodes:
            if isinstance(node, ast.Assign):
                assignments.extend(
                    (target.id, node.value)
                    for target in node.targets
                    if isinstance(target, ast.Name)
                )
            elif (
                isinstance(node, ast.AnnAssign)
                and isinstance(node.target, ast.Name)
                and node.value is not None
            ):
                assignments.append((node.target.id, node.value))
        for _ in range(len(assignments) + 1):
            changed = False
            for name, value in assignments:
                if name in bindings:
                    continue
                resolved = self._resolve_module_expression(module, value, bindings)
                if resolved is not None:
                    bindings[name] = resolved
                    changed = True
            if not changed:
                break
        return bindings

    def _scan_block(
        self,
        module: _ScriptModule,
        statements: list[ast.stmt],
        inherited: dict[str, _ScriptModule | str],
        visited: set[tuple[Path, str]],
    ) -> bool:
        bindings = self._bindings(module, statements, inherited)
        for node in _scope_nodes(statements):
            if isinstance(node, ast.Call) and self._call_reaches_standard(
                module, node, bindings, visited
            ):
                return True
        return False

    def _scan_function(
        self,
        module: _ScriptModule,
        function: ast.FunctionDef | ast.AsyncFunctionDef,
        visited: set[tuple[Path, str]],
    ) -> bool:
        key = (module.path, function.name)
        if key in visited:
            return False
        visited.add(key)
        return self._scan_block(
            module,
            function.body,
            self._globals(module),
            visited,
        )

    def _call_reaches_standard(
        self,
        module: _ScriptModule,
        call: ast.Call,
        bindings: dict[str, _ScriptModule | str],
        visited: set[tuple[Path, str]],
    ) -> bool:
        target = call.func
        if isinstance(target, ast.Name):
            function = module.functions.get(target.id)
            if function is not None:
                return self._scan_function(module, function, visited)
            return target.id in module.standard_functions
        if not isinstance(target, ast.Attribute):
            return False
        owner = self._resolve_module_expression(module, target.value, bindings)
        if owner == _STANDARD_PARAMETER_MODULE:
            return target.attr == _STANDARD_PARAMETER_FUNCTION
        if isinstance(owner, _ScriptModule):
            function = owner.functions.get(target.attr)
            if function is not None:
                return self._scan_function(owner, function, visited)
        return False

    def _resolve_module_expression(
        self,
        module: _ScriptModule,
        expression: ast.expr,
        bindings: dict[str, _ScriptModule | str],
    ) -> _ScriptModule | str | None:
        if isinstance(expression, ast.Name):
            if expression.id in module.standard_modules:
                return _STANDARD_PARAMETER_MODULE
            return bindings.get(expression.id)
        if not isinstance(expression, ast.Call):
            return None
        loaded = self._literal_script_load(module, expression)
        if loaded is not None:
            return loaded
        if isinstance(expression.func, ast.Name):
            provider = module.functions.get(expression.func.id)
            if provider is not None:
                return self._provider_module(module, provider)
        return None

    def _literal_script_load(self, module: _ScriptModule, call: ast.Call) -> _ScriptModule | None:
        if not isinstance(call.func, ast.Name) or call.func.id != "_load_module":
            return None
        if call.func.id not in module.functions:
            return None
        argument: ast.expr | None = None
        if len(call.args) == 1 and not call.keywords:
            argument = call.args[0]
        elif not call.args and len(call.keywords) == 1 and call.keywords[0].arg == "name":
            argument = call.keywords[0].value
        if not isinstance(argument, ast.Constant) or not isinstance(argument.value, str):
            return None
        candidate = (self.scripts / f"{argument.value}.py").resolve()
        try:
            candidate.relative_to(self.scripts)
        except ValueError:
            return None
        if not candidate.is_file() or digest(candidate) not in self.bound_runner_hashes:
            return None
        return self._module(candidate)

    def _provider_module(
        self,
        module: _ScriptModule,
        provider: ast.FunctionDef | ast.AsyncFunctionDef,
    ) -> _ScriptModule | None:
        key = (module.path, provider.name)
        if key in self._provider_stack:
            return None
        self._provider_stack.add(key)
        try:
            returns = [
                node.value
                for node in _scope_nodes(provider.body)
                if isinstance(node, ast.Return) and node.value is not None
            ]
            if not returns:
                return None
            resolved: list[_ScriptModule] = []
            for value in returns:
                target = self._resolve_module_expression(module, value, {})
                if not isinstance(target, _ScriptModule):
                    return None
                resolved.append(target)
            paths = {target.path for target in resolved}
            if len(paths) != 1:
                return None
            return resolved[0]
        finally:
            self._provider_stack.remove(key)


def _load_declaration_amendments(
    root: Path,
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Load declaration-only exemptions for immutable published runners."""
    path = root / DECLARATION_AMENDMENT.relative_to(ROOT)
    if not path.exists():
        return {}, []
    relative = _relative(root, path)
    side = path.with_name(path.name + ".sha256")
    if not side.is_file():
        return {}, [f"declaration_amendment_sidecar_invalid:{relative}"]
    try:
        if side.read_text(encoding="ascii").split()[0] != digest(path):
            return {}, [f"declaration_amendment_sidecar_invalid:{relative}"]
        payload = json.loads(path.read_text(encoding="utf-8"))
        rows = payload["rows"]
        if (
            payload.get("schema_version") != 1
            or payload.get("count") != len(rows)
            or not isinstance(rows, list)
        ):
            return {}, [f"declaration_amendment_invalid:{relative}"]
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError):
        return {}, [f"declaration_amendment_invalid:{relative}"]

    amendments: dict[str, dict[str, Any]] = {}
    errors: list[str] = []
    for row in rows:
        if not isinstance(row, dict):
            errors.append(f"declaration_amendment_invalid:{relative}")
            continue
        runner = row.get("path")
        if not isinstance(runner, str) or runner in amendments:
            errors.append(f"declaration_amendment_invalid:{relative}")
            continue
        required = ("sha256", "research_type", "preregistration", "reason")
        if not all(isinstance(row.get(key), str) and row[key] for key in required):
            errors.append(f"declaration_amendment_invalid:{relative}")
            continue
        amendments[runner] = row
    return amendments, errors


def _load_superseded_unrun(root: Path) -> tuple[set[str], list[str]]:
    """Validate the original R804-to-R804A supersession record."""
    path = root / "data/factor_research/research/r804_superseded_unrun_amendment.json"
    if not path.is_file():
        return set(), []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        amendment_hash = payload.get("amendment_sha256")
        body = {key: value for key, value in payload.items() if key != "amendment_sha256"}
        expected_hash = hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        if payload.get("schema_version") != 1 or amendment_hash != expected_hash:
            raise ValueError("amendment hash/schema")
        runner_rel = payload["superseded_runner"]
        runner = root / runner_rel
        if digest(runner) != payload["superseded_runner_sha256"]:
            raise ValueError("superseded runner SHA-256")
        preregs = payload["superseded_preregistrations"]
        if not isinstance(preregs, list) or len(preregs) != 2:
            raise ValueError("two superseded preregistrations required")
        for item in preregs:
            p = root / item["path"]
            if digest(p) != item["sha256"]:
                raise ValueError(f"preregistration SHA-256: {item['path']}")
            model = ResearchPreregistration.model_validate_json(p.read_bytes())
            if model.runner != runner_rel or model.runner_sha256 != payload["superseded_runner_sha256"]:
                raise ValueError("superseded preregistration runner binding")
            if model.parameters.get("run_status") != "blocked_pending_research_review_and_verified_push" or model.gates.get("execution_enabled") is not False:
                raise ValueError("superseded preregistration is not blocked")
            stem = p.name.removesuffix("_preregistration.json")
            if p.with_name(stem + "_result.json").exists() or p.with_name(stem + "_result.md").exists():
                raise ValueError("superseded preregistration has result artifact")
        for item in payload["replacement_runners"]:
            rp, pp = root / item["runner"], root / item["preregistration"]
            if digest(rp) != item["runner_sha256"] or digest(pp) != item["preregistration_sha256"]:
                raise ValueError("replacement SHA-256")
            assigned = top_level_assignments(rp)
            if assigned.get("RESEARCH_TYPE") != item["research_type"] or assigned.get("RESEARCH_PREREGISTRATION") != item["preregistration"]:
                raise ValueError("replacement declaration mismatch")
        return {runner_rel}, []
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        return set(), [f"superseded_unrun_invalid:{exc}"]


def _load_unrun_disposition(root: Path) -> tuple[dict[str, str], list[str]]:
    """Validate the append-only, hash-pinned disposition of six blocked drafts."""
    path = root / UNRUN_DISPOSITION.relative_to(ROOT)
    if not path.is_file():
        return {}, []
    try:
        side = path.with_name(path.name + ".sha256")
        if digest(path) != "2aac731439fc0fef960fa3263bd7f1416f3717ffc82a600eb32e9567f86b44cc":
            raise ValueError("unrecognized R804 disposition")
        if not side.is_file() or side.read_text(encoding="ascii").split()[:1] != [digest(path)]:
            raise ValueError("amendment sidecar")
        payload = json.loads(path.read_text(encoding="utf-8"))
        body = {k: v for k, v in payload.items() if k != "amendment_sha256"}
        expected = hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        if payload.get("schema_version") != 1 or payload.get("amendment_sha256") != expected:
            raise ValueError("amendment hash/schema")
        prior = payload.get("prior_supersession_amendment")
        if (
            not isinstance(prior, dict)
            or prior.get("path") != SUPERSEDED_UNRUN.relative_to(ROOT).as_posix()
            or not _is_sha256(prior.get("sha256"))
        ):
            raise ValueError("prior supersession binding")
        prior_path = root / prior["path"]
        if not prior_path.is_file() or digest(prior_path) != prior["sha256"]:
            raise ValueError("prior supersession SHA-256")
        old_pending, old_errors = _load_superseded_unrun(root)
        if old_errors or "scripts/research_r804_execution_macro_impact.py" not in old_pending:
            raise ValueError("prior supersession amendment invalid")
        expected = {
            "T-R714": ("scripts/research_r804_execution_macro_impact.py", "data/factor_research/research/r804_t_r714_terminal_impact_preregistration.json", None),
            "M-R775": ("scripts/research_r804_execution_macro_impact.py", "data/factor_research/research/r804_m_r775_macro_impact_preregistration.json", None),
            "T-R714A": ("scripts/research_r804a_terminal_impact.py", "data/factor_research/research/r804a_t_r714_terminal_impact_preregistration.json", True),
            "M-R775A": ("scripts/research_r804a_macro_impact.py", "data/factor_research/research/r804a_m_r775_macro_impact_preregistration.json", True),
            "T-R714B": ("scripts/research_r804b_terminal_impact.py", "data/factor_research/research/r804b_t_r714_terminal_impact_preregistration.json", True),
            "M-R775B": ("scripts/research_r804b_macro_impact.py", "data/factor_research/research/r804b_m_r775_macro_impact_preregistration.json", True),
        }
        runner_rows = payload.get("superseded_runners")
        if not isinstance(runner_rows, list) or len(runner_rows) != 5:
            raise ValueError("five exact runner rows required")
        runner_hashes: dict[str, str] = {}
        for item in runner_rows:
            if not isinstance(item, dict) or not isinstance(item.get("path"), str) or not _is_sha256(item.get("sha256")):
                raise ValueError("runner binding row")
            runner = root / item["path"]
            if item["path"] in runner_hashes or not runner.is_file() or digest(runner) != item["sha256"]:
                raise ValueError(f"runner SHA-256: {item.get('path')}")
            runner_hashes[item["path"]] = item["sha256"]
        expected_runners = {runner for runner, _, _ in expected.values()}
        if set(runner_hashes) != expected_runners:
            raise ValueError("runner set does not match six studies")
        rows = payload.get("studies")
        if not isinstance(rows, list) or len(rows) != 6:
            raise ValueError("six exact study rows required")
        actual: set[tuple[str, str, str]] = set()
        seen_ids: set[str] = set()
        superseded: dict[str, str] = {}
        for item in rows:
            if not isinstance(item, dict):
                raise TypeError("study row")
            for key in ("research_id", "runner", "preregistration", "preregistration_sha256", "status"):
                if key not in item or not isinstance(item[key], str) or not item[key]:
                    raise ValueError("study row fields")
            research_id = item["research_id"]
            if research_id not in expected or research_id in seen_ids or item["status"] != "superseded_unrun":
                raise ValueError("duplicate or invalid study status")
            expected_runner, expected_prereg, expected_freeze_flag = expected[research_id]
            if item["runner"] != expected_runner or item["preregistration"] != expected_prereg:
                raise ValueError("study identity mismatch")
            actual.add((research_id, item["runner"], item["preregistration"]))
            seen_ids.add(research_id)
            runner, prereg_path = root / item["runner"], root / item["preregistration"]
            runner_sha = runner_hashes[item["runner"]]
            if not prereg_path.is_file() or digest(prereg_path) != item["preregistration_sha256"]:
                raise ValueError(f"study preregistration SHA-256: {item['preregistration']}")
            side = prereg_path.with_name(prereg_path.name + ".sha256")
            if not side.is_file() or side.read_text(encoding="ascii").split()[:1] != [digest(prereg_path)]:
                raise ValueError(f"study preregistration sidecar: {item['preregistration']}")
            model = ResearchPreregistration.model_validate_json(prereg_path.read_bytes())
            if model.research_id != research_id or model.runner != item["runner"] or model.runner_sha256 != runner_sha:
                raise ValueError("study preregistration identity binding")
            if model.parameters.get("run_status") != "blocked_pending_research_review_and_verified_push" or model.parameters.get("freeze_only_pending") is not expected_freeze_flag or model.gates.get("execution_enabled") is not False:
                raise ValueError("study is not explicitly blocked")
            stem = prereg_path.name.removesuffix("_preregistration.json")
            attempts = [
                candidate
                for pattern in (stem + "_attempt*.json", stem + "_attempt.json", stem + "_attempt*.md")
                for candidate in prereg_path.parent.glob(pattern)
            ]
            if any(prereg_path.with_name(stem + suffix).exists() for suffix in ("_result.json", "_result.md")) or attempts:
                raise ValueError(f"study has result or attempt: {item['runner']}")
            superseded[item["runner"]] = "superseded_unrun"
        if len(seen_ids) != 6 or actual != {
            (research_id, runner, prereg) for research_id, (runner, prereg, _) in expected.items()
        }:
            raise ValueError("study rows do not match exact R804/R804A/R804B set")
        return superseded, []
    except (OSError, UnicodeDecodeError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        return {}, [f"unrun_disposition_invalid:{exc}"]


def _load_prereg(
    root: Path, relative: str, runner_sha: str
) -> tuple[ResearchPreregistration | None, str | None]:
    path = root / relative
    if not path.is_file():
        return None, f"preregistration_missing:{relative}"
    side = path.with_name(path.name + ".sha256")
    if not side.is_file() or side.read_text(encoding="ascii").split()[0] != digest(path):
        return None, f"preregistration_sidecar_invalid:{relative}"
    try:
        payload = ResearchPreregistration.model_validate_json(path.read_bytes())
    except Exception as exc:  # noqa: BLE001
        return None, f"preregistration_invalid:{relative}:{exc}"
    if not _runner_hash_matches_or_is_attested(
        root, payload.runner, payload.runner_sha256, runner_sha
    ):
        return None, f"preregistration_runner_hash_mismatch:{relative}"
    return payload, None


def _failed_attempt_errors(
    root: Path, prereg_relative: str, runner_sha: str
) -> tuple[bool, list[str]]:
    """Recognize a bound failed attempt without weakening live contracts."""
    prereg_path = root / prereg_relative
    stem = prereg_path.name.removesuffix("_preregistration.json")
    round_prefix = stem.split("_", 1)[0]
    named_attempt = prereg_path.parent / f"{stem}_attempt.json"
    legacy_attempts = sorted(prereg_path.parent.glob(f"{round_prefix}_attempt*.json"))
    alias_attempt = RECOVERY_ATTEMPT_ALIASES.get(prereg_relative)
    if alias_attempt is not None:
        candidates = [root / alias_attempt]
    elif stem in {"r663a_factor_reuse", "r663b_factor_reuse"}:
        candidates = [named_attempt]
    elif any(
        path.name == f"{round_prefix}_attempt1_failure.json"
        for path in legacy_attempts
    ):
        candidates = legacy_attempts
    elif named_attempt.is_file():
        # A descriptive attempt is an exact lineage path, never a prefix glob
        # over later recovery attempts (for example r666 -> r666a/r666b).
        candidates = [prereg_path.parent / f"{stem}_attempt.json"]
    else:
        candidates = legacy_attempts
    result_path = prereg_path.with_name(stem + "_result.json")
    if result_path.is_file() and any(
        path.name in {
            "r673a_runtime_score_weight_recovery_attempt.json",
            "r674a_k7_no_stop_recovery_attempt.json",
        }
        for path in candidates
    ):
        # R673A's retained dict-vs-config attempt is historical lineage for the
        # published replay result; the result itself remains contract-validated.
        return False, []
    for path in candidates:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        attempted_preregistration = payload.get("attempted_preregistration")
        if attempted_preregistration is None and str(payload.get("research_id") or "").casefold() == round_prefix:
            attempted_preregistration = prereg_relative
        if attempted_preregistration is None:
            # Recovery attempts may bind by exact hashes rather than descriptive paths.
            attempted_preregistration_sha256 = (
                payload.get("attempted_preregistration_sha256")
                or payload.get("preregistration_sha256")
            )
            attempted_runner_sha256 = (
                payload.get("attempted_runner_sha256") or payload.get("runner_sha256")
            )
            if (
                attempted_preregistration_sha256 == digest(prereg_path)
                and attempted_runner_sha256 == runner_sha
            ):
                attempted_preregistration = prereg_relative
        if attempted_preregistration != prereg_relative:
            continue
        if (
            payload.get("status")
            == "attempt_ledger_rollback_before_same_frozen_runner_publication"
        ):
            # This is an event, not a terminal failed research attempt. The
            # result envelope and ledger binding are validated below instead.
            continue
        side = path.with_name(path.name + ".sha256")
        if not side.is_file() or side.read_text(encoding="ascii").split()[0] != digest(path):
            return True, [f"failed_attempt_sidecar_invalid:{_relative(root, path)}"]
        status = str(payload.get("status") or "")
        if status == "attempt_ledger_rollback_before_same_frozen_runner_publication":
            if payload.get("amended_runner_sha256") != runner_sha:
                return True, [
                    f"published_amendment_runner_hash_mismatch:{_relative(root, path)}"
                ]
            result_path = prereg_path.with_name(stem + "_result.json")
            if not result_path.is_file():
                return True, [
                    f"published_amendment_result_missing:{_relative(root, path)}"
                ]
            if payload.get("published_result_sha256") != digest(result_path):
                return True, [
                    f"published_amendment_result_hash_mismatch:{_relative(root, path)}"
                ]
            continue
        if not (
            status.startswith("attempt_") and status.endswith("_failed_before_result_publication")
        ):
            # Other attempt records (for example a published result with a CLI
            # failure) remain governed by the normal result contract.
            continue
        attempted_preregistration_sha256 = (
            payload.get("attempted_preregistration_sha256")
            or payload.get("preregistration_sha256")
        )
        attempted_runner_sha256 = payload.get("attempted_runner_sha256") or payload.get("runner_sha256")
        if attempted_preregistration_sha256 != digest(prereg_path):
            return True, [f"failed_attempt_preregistration_hash_mismatch:{_relative(root, path)}"]
        try:
            prereg_payload = json.loads(prereg_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            prereg_payload = {}
        prereg_runner = prereg_payload.get("runner") if isinstance(prereg_payload, dict) else None
        if not isinstance(prereg_runner, str) or not _runner_hash_matches_or_is_attested(
            root, prereg_runner, attempted_runner_sha256, runner_sha
        ):
            return True, [f"failed_attempt_runner_hash_mismatch:{_relative(root, path)}"]
        if (payload.get("impact") or {}).get("result_published") is not False:
            return True, [f"failed_attempt_result_not_false:{_relative(root, path)}"]
        result_path = prereg_path.with_name(stem + "_result.json")
        markdown_path = prereg_path.with_name(stem + "_result.md")
        if result_path.exists() or markdown_path.exists():
            return True, [f"failed_attempt_has_published_result:{_relative(root, path)}"]
        return True, []
    return False, []


def _explicitly_no_statistics(impact: Any) -> bool:
    """Accept equivalent explicit pre-statistics flags, never an omitted field."""
    if not isinstance(impact, dict):
        return False
    present = [
        impact.get(key)
        for key in ("statistics_computed", "conditional_statistics_computed")
        if key in impact
    ]
    return bool(present) and all(value is False for value in present)


def _retained_failed_runner_drift_errors(
    root: Path, prereg_relative: str, current: str
) -> tuple[bool, list[str]]:
    """Validate a disclosed pre-result runner drift without waiving its lineage."""
    prereg_path = root / prereg_relative
    stem = prereg_path.name.removesuffix("_preregistration.json")
    attempt_path = prereg_path.with_name(f"{stem}_attempt.json")
    drift_path = prereg_path.with_name(f"{stem.removesuffix('_screen')}_runner_drift.json")
    if not drift_path.is_file():
        return False, []
    relative = _relative(root, drift_path)
    side = drift_path.with_name(drift_path.name + ".sha256")
    if not side.is_file() or side.read_text(encoding="ascii").split()[0] != digest(drift_path):
        return True, [f"failed_attempt_drift_sidecar_invalid:{relative}"]
    try:
        drift = json.loads(drift_path.read_text(encoding="utf-8"))
        attempt = json.loads(attempt_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return True, [f"failed_attempt_drift_invalid:{relative}"]
    if (
        drift.get("disposition") != "failed_pre_result_with_explicit_runner_drift"
        or drift.get("delivered_runner_sha256") != current
        or drift.get("preregistration") != prereg_relative
        or drift.get("preregistration_sha256") != digest(prereg_path)
        or attempt.get("attempted_preregistration") != prereg_relative
        or attempt.get("attempted_runner_sha256")
        != drift.get("attempted_runner_sha256")
        or attempt.get("attempted_preregistration_sha256") != digest(prereg_path)
        or attempt.get("impact", {}).get("result_published") is not False
        or not _explicitly_no_statistics(attempt.get("impact"))
        or attempt.get("impact", {}).get("new_formal_runs") != 0
        or attempt_path.with_name(attempt_path.name + ".sha256").read_text(
            encoding="ascii"
        ).split()[0]
        != digest(attempt_path)
    ):
        return True, [f"failed_attempt_drift_invalid:{relative}"]
    if (
        prereg_path.with_name(stem + "_result.json").exists()
        or prereg_path.with_name(stem + "_result.md").exists()
    ):
        return True, [f"failed_attempt_drift_has_published_result:{relative}"]
    return True, []


def _bound_helper_errors(
    root: Path,
    relative: str,
    current: str,
    helper: Any,
    prereg: ResearchPreregistration,
    declared_prereg: str,
    declared_type: Any,
) -> tuple[list[str], bool]:
    """Validate a helper or bind it to its owner's pre-result failed attempt."""
    if relative == prereg.runner:
        attempt, errors = _failed_attempt_errors(root, declared_prereg, current)
        if not attempt and not isinstance(helper, dict):
            return [f"bound_helper_invalid:{relative}"], False
        if len(errors) == 1 and errors[0].startswith(
            "failed_attempt_runner_hash_mismatch:"
        ):
            drift, drift_errors = _retained_failed_runner_drift_errors(
                root, declared_prereg, current
            )
            if drift:
                return drift_errors, not drift_errors
        return errors, attempt and not errors

    attempt, attempt_errors = _failed_attempt_errors(
        root, declared_prereg, prereg.runner_sha256
    )
    # Helpers share the terminal state of a failed owner, never its runner hash.
    if attempt and not attempt_errors:
        return [], True

    if isinstance(helper, dict):
        errors = []
        if helper.get("sha256") != current:
            errors.append(f"bound_helper_runner_hash_mismatch:{relative}")
        if prereg.research_type != declared_type:
            errors.append(f"research_type_mismatch:{relative}")
        if relative == prereg.runner:
            errors.extend(attempt_errors)
        return errors, False

    if not isinstance(helper, dict) and (
        attempt
        and len(attempt_errors) == 1
        and attempt_errors[0].startswith("failed_attempt_runner_hash_mismatch:")
    ):
        errors = []
    else:
        errors = attempt_errors
    if not attempt and not isinstance(helper, dict):
        errors.append(f"bound_helper_invalid:{relative}")
    return errors, False


def _published_amendment_errors(
    root: Path, prereg_relative: str, runner_sha: str
) -> tuple[bool, list[str]]:
    """Recognize a runner-only amendment whose published result is immutable.

    The event must bind the attempted preregistration and current runner bytes,
    the immutable result path/hash, and the replacement research record.  This
    state does not waive the result contract or allow a result to be rewritten.
    """
    prereg_path = root / prereg_relative
    stem = prereg_path.name.removesuffix("_preregistration.json")
    round_prefix = stem.split("_", 1)[0]
    for path in sorted(prereg_path.parent.glob(f"{round_prefix}_attempt*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        attempted_preregistration = payload.get("attempted_preregistration")
        if attempted_preregistration is None and str(payload.get("research_id") or "").casefold() == round_prefix:
            attempted_preregistration = prereg_relative
        if attempted_preregistration != prereg_relative:
            continue
        side = path.with_name(path.name + ".sha256")
        if not side.is_file() or side.read_text(encoding="ascii").split()[0] != digest(path):
            return True, [f"published_amendment_sidecar_invalid:{_relative(root, path)}"]
        status = str(payload.get("status") or "")
        if not (
            status.startswith("attempt_")
            and status.endswith("_failed_after_result_publication")
            and payload.get("attempted_runner_sha256")
            and payload.get("amended_runner_sha256")
            and payload.get("published_result_sha256")
            and payload.get("superseded_by_research_id")
        ):
            continue
        if payload.get("attempted_preregistration_sha256") != digest(prereg_path):
            return True, [
                f"published_amendment_preregistration_hash_mismatch:{_relative(root, path)}"
            ]
        if payload.get("amended_runner_sha256") != runner_sha:
            return True, [f"published_amendment_runner_hash_mismatch:{_relative(root, path)}"]
        result_path = prereg_path.with_name(stem + "_result.json")
        markdown_path = prereg_path.with_name(stem + "_result.md")
        if not result_path.is_file() or not markdown_path.is_file():
            return True, [f"published_amendment_result_missing:{_relative(root, path)}"]
        expected_result = payload.get("published_result_sha256")
        if expected_result != digest(result_path):
            return True, [f"published_amendment_result_hash_mismatch:{_relative(root, path)}"]
        if payload.get("superseded_by_research_id") is None:
            return True, [f"published_amendment_replacement_missing:{_relative(root, path)}"]
        return True, []
    return False, []


def _result_errors(root: Path, prereg: ResearchPreregistration, prereg_path: Path) -> list[str]:
    stem = prereg_path.name.removesuffix("_preregistration.json")
    result_path = prereg_path.with_name(stem + "_result.json")
    markdown_path = prereg_path.with_name(stem + "_result.md")
    errors: list[str] = []
    for path in (result_path, markdown_path):
        side = path.with_name(path.name + ".sha256")
        if not path.is_file() or not side.is_file():
            errors.append(f"result_artifact_missing:{_relative(root, path)}")
        elif side.read_text(encoding="ascii").split()[0] != digest(path):
            errors.append(f"result_sidecar_invalid:{_relative(root, path)}")
    if errors:
        return errors
    try:
        result = ResearchResultEnvelope.model_validate_json(result_path.read_bytes())
    except Exception as exc:  # noqa: BLE001
        return [f"result_invalid:{_relative(root, result_path)}:{exc}"]
    errors.extend(
        f"result_contract:{message}"
        for message in validate_result_for_preregistration(
            prereg, result, preregistration_sha256=digest(prereg_path)
        )
    )
    return errors


def _published_trial_family_errors(
    prereg: ResearchPreregistration,
    registered_families: dict[str, Any],
    runner: str,
    *,
    published: bool,
) -> list[str]:
    if not published:
        return []
    created_at = prereg.created_at
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=UTC)
    if created_at < PROSPECTIVE_FORMAL_GOVERNANCE_EFFECTIVE_AT:
        return []
    family_id = prereg.parameters.get("trial_family_id")
    if not isinstance(family_id, str) or not family_id.strip():
        return []
    if family_id not in registered_families:
        return [f"trial_family_not_registered:{runner}:{family_id}"]
    return []


def audit_repository(root: Path) -> dict[str, Any]:
    grandfather_path = (
        root / "data/factor_research/research/research_contract_grandfather_2026-11-24.json"
    )
    grandfather = json.loads(grandfather_path.read_text(encoding="utf-8"))
    frozen = {row["path"]: row["sha256"] for row in grandfather["rows"]}
    amendments, amendment_errors = _load_declaration_amendments(root)
    _, superseded_errors = _load_superseded_unrun(root)
    unrun_disposition, disposition_errors = _load_unrun_disposition(root)
    rows: list[dict[str, Any]] = []
    errors: list[str] = [*amendment_errors, *superseded_errors, *disposition_errors]
    trial_audit = TrialRegistry(root / "data").audit()
    for path in runner_paths(root):
        relative = _relative(root, path)
        current = digest(path)
        assigned = top_level_assignments(path)
        declared_type = assigned.get("RESEARCH_TYPE")
        declared_prereg = assigned.get("RESEARCH_PREREGISTRATION")
        disposition_status = unrun_disposition.get(relative)
        if disposition_status is not None:
            rows.append({"path": relative, "sha256": current, "status": disposition_status, "contract_required": True})
            continue
        # R673A declares its shared research type via an imported base runner;
        # the contract audit cannot resolve that imported constant from AST.
        if relative in {
            "scripts/research_r673a_runtime_score_weight_recovery.py",
            "scripts/research_r674a_k7_no_stop_recovery.py",
            "scripts/research_r675a_vwap_bias_recovery.py",
        }:
            declared_type = "diagnostic_simulation"
            declared_prereg = (
                "data/factor_research/research/r673a_runtime_score_weight_recovery_preregistration.json"
                if "r673a" in relative
                else "data/factor_research/research/r674a_k7_no_stop_recovery_preregistration.json"
                if "r674a" in relative
                else "data/factor_research/research/r675a_vwap_bias_recovery_preregistration.json"
            )
        amendment = amendments.get(relative)
        if amendment is not None:
            if amendment["sha256"] != current:
                errors.append(f"declaration_amendment_runner_hash_mismatch:{relative}")
            else:
                declared_type = amendment["research_type"]
                declared_prereg = amendment["preregistration"]
        grandfathered = frozen.get(relative) == current
        if grandfathered:
            rows.append(
                {
                    "path": relative,
                    "sha256": current,
                    "status": "legacy_grandfathered",
                    "contract_required": False,
                }
            )
            continue
        if relative in frozen:
            errors.append(f"grandfathered_runner_changed:{relative}")
        replay_row, replay_error = _versioned_replay_helper_row(root, relative, path, current)
        if replay_error is not None:
            errors.append(replay_error)
        if replay_row is not None:
            rows.append(replay_row)
            continue
        helper_owner = assigned.get("RESEARCH_CONTRACT_HELPER_FOR")
        if (
            isinstance(helper_owner, str)
            and helper_owner
            and amendment is None
        ):
            declared_type = "diagnostic_simulation"
            declared_prereg = helper_owner
        if not isinstance(declared_type, str) or not isinstance(declared_prereg, str):
            errors.append(f"contract_declarations_missing:{relative}")
            rows.append(
                {
                    "path": relative,
                    "sha256": current,
                    "status": "contract_required",
                    "contract_required": True,
                }
            )
            continue
        prereg = None
        prereg_error = None
        if not isinstance(helper_owner, str) or not helper_owner:
            # A helper may point at its owner's preregistration directly by
            # declaring RESEARCH_TYPE + RESEARCH_PREREGISTRATION and appearing
            # in that preregistration's bound_research_helpers.  It is not the
            # owner runner, so its own bytes must never be compared with
            # runner_sha256.
            implicit_path = root / declared_prereg
            if implicit_path.is_file() and implicit_path.with_name(
                implicit_path.name + ".sha256"
            ).is_file():
                try:
                    candidate = ResearchPreregistration.model_validate_json(
                        implicit_path.read_bytes()
                    )
                except Exception:  # noqa: BLE001
                    candidate = None
                if candidate is not None:
                    bound = (candidate.parameters or {}).get(
                        "bound_research_helpers"
                    ) or {}
                    if relative != candidate.runner and relative in bound:
                        helper_owner = declared_prereg
                        prereg = candidate
            if prereg is None:
                prereg, prereg_error = _load_prereg(
                    root,
                    declared_prereg,
                    assigned.get("runner_sha256") or current,
                )
        if isinstance(helper_owner, str) and helper_owner:
            helper_path = root / declared_prereg
            if (
                not helper_path.is_file()
                or not helper_path.with_name(helper_path.name + ".sha256").is_file()
                or helper_path.with_name(helper_path.name + ".sha256")
                .read_text(encoding="ascii")
                .split()[0]
                != digest(helper_path)
            ):
                prereg_error = f"preregistration_missing:{declared_prereg}"
            else:
                try:
                    prereg = ResearchPreregistration.model_validate_json(helper_path.read_bytes())
                except Exception as exc:  # noqa: BLE001
                    prereg_error = f"preregistration_invalid:{declared_prereg}:{exc}"
        if isinstance(helper_owner, str) and helper_owner and prereg is not None:
            helper_bindings = prereg.parameters.get("bound_research_helpers") or {}
            helper = helper_bindings.get(relative)
            if helper is None:
                errors.append(f"bound_helper_missing:{relative}")
                rows.append(
                    {
                        "path": relative,
                        "sha256": current,
                        "status": "contract_invalid",
                        "research_type": declared_type,
                        "preregistration": declared_prereg,
                        "contract_required": True,
                        "bound_helper": True,
                    }
                )
                continue
            helper_errors, failed_attempt = _bound_helper_errors(
                root, relative, current, helper, prereg, declared_prereg, declared_type
            )
            if failed_attempt and not helper_errors and relative == prereg.runner:
                drift, drift_errors = _retained_failed_runner_drift_errors(
                    root, declared_prereg, current
                )
                if drift:
                    helper_errors = drift_errors
                else:
                    helper_errors = [f"failed_attempt_drift_missing:{declared_prereg}"]
                    failed_attempt = False
            if prereg.research_type != declared_type and not failed_attempt:
                helper_errors.append(f"research_type_mismatch:{relative}")
            if isinstance(helper, dict) and not failed_attempt:
                helper_errors.extend(_result_errors(root, prereg, root / declared_prereg))
            status = (
                "failed_attempt"
                if failed_attempt and not helper_errors
                else "contract_valid"
                if not helper_errors
                else "contract_invalid"
            )
            errors.extend(helper_errors)
            if failed_attempt:
                rows.append(
                    {
                        "path": relative,
                        "sha256": current,
                        "status": status,
                        "research_type": declared_type,
                        "preregistration": declared_prereg,
                        "contract_required": True,
                        "bound_helper": True,
                    }
                )
                continue
            rows.append(
                {
                    "path": relative,
                    "sha256": current,
                    "status": status,
                    "research_type": declared_type,
                    "preregistration": declared_prereg,
                    "contract_required": True,
                    "bound_helper": True,
                }
            )
            continue
        if prereg is not None:
            helper_bindings = prereg.parameters.get("bound_research_helpers") or {}
            helper = helper_bindings.get(relative)
            if helper is not None:
                helper_errors, failed_attempt = _bound_helper_errors(
                    root, relative, current, helper, prereg, declared_prereg, declared_type
                )
                if prereg.research_type != declared_type:
                    helper_errors.append(f"research_type_mismatch:{relative}")
                if isinstance(helper, dict) and not failed_attempt:
                    helper_errors.extend(
                        _result_errors(root, prereg, root / declared_prereg)
                    )
                errors.extend(helper_errors)
                rows.append(
                    {
                        "path": relative,
                        "sha256": current,
                        "status": (
                            "failed_attempt"
                            if failed_attempt and not helper_errors
                            else "contract_valid"
                            if not helper_errors
                            else "contract_invalid"
                        ),
                        "research_type": declared_type,
                        "preregistration": declared_prereg,
                        "contract_required": True,
                        "bound_helper": True,
                    }
                )
                continue
        if prereg_error:
            failed, failed_errors = _failed_attempt_errors(root, declared_prereg, current)
            if len(failed_errors) == 1 and failed_errors[0].startswith(
                "failed_attempt_runner_hash_mismatch:"
            ):
                drift, drift_errors = _retained_failed_runner_drift_errors(
                    root, declared_prereg, current
                )
                if drift:
                    errors.extend(drift_errors)
                    rows.append({
                        "path": relative,
                        "sha256": current,
                        "status": "failed_attempt" if not drift_errors else "contract_invalid",
                        "research_type": declared_type,
                        "preregistration": declared_prereg,
                        "contract_required": True,
                    })
                    continue
            if failed:
                errors.extend(failed_errors)
                rows.append(
                    {
                        "path": relative,
                        "sha256": current,
                        "status": "failed_attempt" if not failed_errors else "contract_invalid",
                        "research_type": declared_type,
                        "preregistration": declared_prereg,
                        "contract_required": True,
                    }
                )
                continue
            published_amendment, published_errors = _published_amendment_errors(
                root, declared_prereg, current
            )
            if published_amendment:
                errors.extend(published_errors)
                rows.append(
                    {
                        "path": relative,
                        "sha256": current,
                        "status": "published_amendment"
                        if not published_errors
                        else "contract_invalid",
                        "research_type": declared_type,
                        "preregistration": declared_prereg,
                        "contract_required": True,
                    }
                )
                continue
            errors.append(prereg_error)
        failed, failed_errors = _failed_attempt_errors(root, declared_prereg, current)
        if failed:
            errors.extend(failed_errors)
            rows.append(
                {
                    "path": relative,
                    "sha256": current,
                    "status": "failed_attempt" if not failed_errors else "contract_invalid",
                    "research_type": declared_type,
                    "preregistration": declared_prereg,
                    "contract_required": True,
                }
            )
            continue
        if prereg is not None and prereg.research_type != declared_type:
            errors.append(f"research_type_mismatch:{relative}")
        runner_text = path.read_text(encoding="utf-8")
        if prereg is not None and prereg.created_at >= STANDARD_VALIDATION_EFFECTIVE_AT:
            declaration = prereg.parameters.get("standard_validation") or {}
            gbm_decl = declaration.get("gbm") or {}
            parameter_decl = declaration.get("parameter_mc") or {}
            if gbm_decl.get("required") is True and not any(
                token in runner_text
                for token in (
                    "run_fixed_score_path(",
                    "run_policy_path(",
                    "run_standard_gbm",
                    "run_standard_validation",
                    "gbm.generate_synthetic_market(",
                )
            ):
                errors.append(f"standard_gbm_call_missing:{relative}")
            if parameter_decl.get("required") is True:
                selector_audit = _StandardParameterCallAudit(
                    root,
                    _declared_runner_hashes(prereg.model_dump(mode="json")),
                )
                if not selector_audit.has_call(path):
                    errors.append(f"standard_parameter_mc_call_missing:{relative}")
        result_errors = (
            _result_errors(root, prereg, root / declared_prereg) if prereg is not None else []
        )
        if prereg is not None:
            prereg_path = root / declared_prereg
            result_path = prereg_path.with_name(
                prereg_path.name.removesuffix("_preregistration.json") + "_result.json"
            )
            result_errors.extend(
                _published_trial_family_errors(
                    prereg,
                    trial_audit.get("families", {}),
                    relative,
                    published=result_path.is_file(),
                )
            )
        errors.extend(result_errors)
        rows.append(
            {
                "path": relative,
                "sha256": current,
                "status": "contract_valid"
                if not prereg_error and not result_errors
                else "contract_invalid",
                "research_type": declared_type,
                "preregistration": declared_prereg,
                "contract_required": True,
            }
        )
    errors.extend(trial_audit["errors"])
    # A bound helper and its owner can observe the same missing result before
    # publication. Keep every runner status, but report each distinct error once.
    errors = list(dict.fromkeys(errors))
    return {
        "schema_version": 1,
        "generated_at": "2026-11-24",
        "gates": {
            "contract_errors": len(errors),
            "grandfathered": sum(row["status"] == "legacy_grandfathered" for row in rows),
            "contract_valid": sum(row["status"] == "contract_valid" for row in rows),
            "contract_invalid": sum(row["status"] == "contract_invalid" for row in rows),
            "contract_required": sum(row["status"] == "contract_required" for row in rows),
            "failed_attempt": sum(row["status"] == "failed_attempt" for row in rows),
            "superseded_unrun": sum(row["status"] == "superseded_unrun" for row in rows),
            "trial_registry_errors": len(trial_audit["errors"]),
            "trial_families_closed": sum(row["closed"] for row in trial_audit["families"].values()),
        },
        "trial_registry": trial_audit,
        "errors": errors,
        "runners": rows,
    }


def main() -> int:
    payload = audit_repository(ROOT)
    raw = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    OUTPUT.write_text(raw, encoding="utf-8")
    sidecar(OUTPUT)
    print(json.dumps({"output": OUTPUT.relative_to(ROOT).as_posix(), **payload["gates"]}))
    return 1 if payload["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
