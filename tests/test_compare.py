from __future__ import annotations

import ast
import json
import shutil
import subprocess
from decimal import Decimal
from pathlib import Path

import pytest

from specoracle.verify import compare as module
from specoracle.verify.sandbox import SandboxLimits, SandboxResult
from specoracle.verify.source_layout import (
    SourceLayoutError,
    infer_source_roots,
    resolve_source_roots,
)


def test_source_layout_infers_flat_and_src_and_rejects_ambiguity() -> None:
    assert resolve_source_roots(("pkg",), ("pkg.py",)) == ()
    assert infer_source_roots(
        ("pkg", "pkg.sub"), ("src/pkg/__init__.py", "src/pkg/sub.py")
    ) == ("src",)
    with pytest.raises(SourceLayoutError, match="no staged source"):
        resolve_source_roots(("pkg",), ("src/pkg.py",))
    with pytest.raises(SourceLayoutError, match="ambiguous source"):
        resolve_source_roots(("pkg",), ("pkg.py", "src/pkg/__init__.py"))
    assert resolve_source_roots(("pkg",), ("custom/pkg.py",), ("custom",)) == (
        "custom",
    )


def test_source_layout_checks_all_roots_and_resolves_mixed_layouts() -> None:
    paths = ("pkg.py", "src/other/__init__.py")
    assert resolve_source_roots(("pkg", "other"), paths) == ("src",)
    with pytest.raises(SourceLayoutError, match="directory"):
        resolve_source_roots(("pkg",), paths, ("missing",))
    with pytest.raises(SourceLayoutError):
        resolve_source_roots(("pkg",), paths, ("../src",))
    with pytest.raises(SourceLayoutError, match="ambiguous"):
        resolve_source_roots(
            ("pkg.sub",), ("pkg/__init__.py", "src/pkg/__init__.py", "src/pkg/sub.py")
        )


@pytest.mark.parametrize(
    ("message", "reason"),
    [
        ("ModuleNotFoundError: No module named 'pkg._version'", "_version.py"),
        (
            "importlib.metadata.PackageNotFoundError: No package metadata was found for pkg",
            "metadata",
        ),
        (
            "ImportError: dynamic module does not define module export function (PyInit_pkg)",
            "extension",
        ),
        ("ModuleNotFoundError: No module named 'unrelated'", None),
    ],
)
def test_import_failure_reasons(message: str, reason: str | None) -> None:
    from specoracle.verify.source_layout import import_failure_reason

    result = import_failure_reason(message)
    if reason is None:
        assert result is None
    else:
        assert reason in (result or "")


def _commit(repo: Path, name: str, content: str) -> str:
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", name], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "-m",
            name,
        ],
        check=True,
        capture_output=True,
    )
    return subprocess.check_output(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], text=True
    ).strip()


def _repo(tmp_path: Path) -> tuple[Path, str, str]:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    base = _commit(repo, "pkg.py", "def value():\n    return 1\n")
    head = _commit(repo, "pkg.py", "def value():\n    return 2\n")
    return repo, base, head


def _harness(tmp_path: Path) -> Path:
    path = tmp_path / "reviewer_harness.py"
    path.write_text("# trusted test harness\n", encoding="utf-8")
    return path


@pytest.mark.usefixtures("git_identity")
def test_tree_keeps_executable_mode_for_sandbox_staging(tmp_path: Path) -> None:
    repo, _base, head = _repo(tmp_path)
    subprocess.run(
        ["git", "-C", str(repo), "update-index", "--chmod=+x", "pkg.py"],
        check=True,
    )
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "commit",
            "-m",
            "executable",
        ],
        check=True,
        capture_output=True,
    )
    executable_head = subprocess.check_output(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], text=True
    ).strip()

    files = module._tree_entries(repo, executable_head)

    assert files["pkg.py"][1] == "100755"
    assert module._tree_entries(repo, head)["pkg.py"][1] == "100644"


def test_git_environment_drops_config_and_replace_ref_injection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from specoracle.verify import compare as module

    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "core.hooksPath")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "hostile")
    monkeypatch.setenv("GIT_CONFIG_PARAMETERS", "core.hooksPath=hostile")
    monkeypatch.setenv("GIT_REPLACE_REF_BASE", "refs/replace-hostile/")

    captured: list[dict[str, str]] = []
    real_run = module.subprocess.run

    def run(*args, **kwargs):
        captured.append(kwargs["env"])
        return real_run(*args, **kwargs)

    monkeypatch.setattr(module.subprocess, "run", run)
    repo = Path.cwd()
    module._git(repo, "rev-parse", "--show-toplevel")

    assert captured
    assert not any(key.startswith("GIT_CONFIG") for key in captured[0])
    assert "GIT_REPLACE_REF_BASE" not in captured[0]
    assert captured[0]["GIT_NO_REPLACE_OBJECTS"] == "1"


@pytest.mark.usefixtures("git_identity")
def test_compare_fails_closed_when_staged_executable_mode_cannot_be_preserved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from specoracle.verify import compare as module
    from specoracle.verify.sandbox import SandboxLimits

    repo, _base, _head = _repo(tmp_path)
    (repo / "pkg.py").write_text("def value(): return 'same'\n", encoding="utf-8")
    subprocess.run(
        ["git", "-C", str(repo), "update-index", "--chmod=+x", "pkg.py"], check=True
    )
    subprocess.run(
        ["git", "-C", str(repo), "commit", "-m", "executable"],
        check=True,
        capture_output=True,
    )
    revision = subprocess.check_output(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], text=True
    ).strip()

    def reject_chmod(_self, _mode):
        raise OSError("mode changes unavailable")

    monkeypatch.setattr(Path, "chmod", reject_chmod)
    run, _ = module._execute_side(
        repo,
        revision,
        b"def run(): pass\n",
        1,
        "sha256:" + "a" * 64,
        ("pkg",),
        (),
        SandboxLimits(),
        "docker",
    )

    assert run.status == "INCOMPLETE"
    assert "could not preserve executable mode" in (run.reason or "")


def _case(result: int) -> dict[str, object]:
    return {
        "case_id": "value/default",
        "input": {},
        "result": result,
        "exception_type": None,
        "visible_state": None,
    }


def test_compare_rejects_installed_copy_even_after_success(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        module, "_tree_entries", lambda *_: {"src/pkg/__init__.py": (b"", "100644")}
    )

    def fake_sandbox(command, *, files, **kwargs):
        assert command == ["python", "-I", "__specoracle__/runner.py"]
        assert json.loads(files["__specoracle__/roots.json"].read_text()) == ["src"]
        payload = {
            "schema_version": 1,
            "cases": [_case(1)],
            "executed_changed_bits": "",
            "import_origins": [["pkg", "site-packages/pkg/__init__.py"]],
        }
        return SandboxResult(0, False, json.dumps(payload), "", 0.1, "test")

    monkeypatch.setattr(module, "run_sandbox", fake_sandbox)
    run, records = module._execute_side(
        tmp_path,
        "a" * 40,
        b"",
        1,
        "sha256:" + "b" * 64,
        ("pkg",),
        (),
        SandboxLimits(memory="2g"),
        "docker",
    )
    assert run.status == "INCOMPLETE"
    assert "wrong import origin" in (run.reason or "")
    assert records is None


def test_parse_output_accepts_bounded_protocol_with_internal_evidence() -> None:
    payload = {
        "schema_version": 1,
        "cases": [_case(1)],
        "executed_changed_bits": "01",
        "import_origins": [["pkg", "pkg.py"]],
    }

    records, lines, origins = module._parse_output(
        json.dumps(payload), (("pkg.py", 2),)
    )

    assert records == {"value/default": _case(1)}
    assert lines == (("pkg.py", 2),)
    assert origins == (("pkg", "pkg.py"),)


@pytest.mark.parametrize(
    "cases",
    [
        [_case(1), _case(1)],
        [{**_case(1), "unexpected": True}],
    ],
)
def test_parse_output_rejects_duplicate_or_malformed_cases(
    cases: list[dict[str, object]],
) -> None:
    with pytest.raises(module.CompareError):
        module._parse_output(
            json.dumps(
                {
                    "schema_version": 1,
                    "cases": cases,
                    "executed_lines": [],
                    "import_origins": [],
                }
            )
        )


def test_parse_output_rejects_duplicate_object_keys_and_deep_input() -> None:
    with pytest.raises(module.CompareError, match="valid JSON"):
        module._parse_output(
            '{"schema_version":1,"schema_version":1,"cases":[],"executed_changed_bits":"","import_origins":[]}'
        )
    with pytest.raises(module.CompareError):
        nested = "[" * 2000 + "]" * 2000
        module._parse_output(
            '{"schema_version":1,"cases":[{"case_id":"x","input":'
            + nested
            + ',"result":null,"exception_type":null,"visible_state":null}],"executed_changed_bits":"","import_origins":[]}'
        )


def test_runner_source_caps_raw_harness_output_before_json_parse() -> None:
    source = module._runner_source("__specoracle__/harness.py", 1, ("pkg",), ())
    assert "class BoundedText" in source
    assert "self.size + size > 65536" in source
    assert "object_pairs_hook=unique_object" in source
    assert "threading.settrace(trace)" in source


def test_changed_line_classification_omits_comments_and_blank_lines() -> None:
    source = b"# changed comment\n\nvalue = 2\n# trailing comment\n"

    executable, non_executable = module._classify_changed_lines(
        {"pkg.py": source}, (("pkg.py", 1), ("pkg.py", 3), ("pkg.py", 4))
    )

    assert executable == (("pkg.py", 3),)
    assert non_executable == (("pkg.py", 1), ("pkg.py", 4))


def test_changed_line_classification_rejects_syntax_error() -> None:
    with pytest.raises(module.CompareError, match="cannot be compiled"):
        module._classify_changed_lines({"pkg.py": b"def broken(:\n"}, (("pkg.py", 1),))


def test_changed_line_classification_turns_compile_recursion_into_incomplete(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from unittest.mock import Mock

    # Compiler recursion thresholds differ between Python builds.
    compiler = Mock(side_effect=RecursionError)
    monkeypatch.setattr(
        "specoracle.verify.executable_lines.compile", compiler, raising=False
    )
    source = b"x=" + b"1+" * 4000 + b"1"
    with pytest.raises(module.CompareError, match="cannot be compiled") as caught:
        module._classify_changed_lines({"pkg.py": source}, (("pkg.py", 1),))
    compiler.assert_called_once_with(source, "pkg.py", "exec", dont_inherit=True)
    assert isinstance(caught.value.__cause__, RecursionError)


def test_compare_report_lists_non_executable_lines_and_line_evidence_limits() -> None:
    from specoracle.report import render_compare_markdown

    result = module.CompareResult(
        status="NO DIFFERENCE OBSERVED",
        base_revision="a" * 40,
        head_revision="b" * 40,
        image_digest="sha256:" + "c" * 64,
        harness_digest="sha256:" + "d" * 64,
        seed=1,
        base_runs=(),
        head_runs=(),
        differences=(),
        unexecuted_changed_head_lines=(("pkg.py", 3),),
        non_executable_changed_head_lines=(("pkg.py", 1),),
    )

    report = render_compare_markdown(result)
    assert "Changed head lines without executable bytecode" in report
    assert "`pkg.py:1`" in report
    assert "import-time lines, subprocesses, or already-running threads" in report


@pytest.mark.parametrize("bits", [None, "02", "", "0000", "gg", 1])
def test_reject_incomplete_classification(bits):
    payload = {
        "schema_version": 1,
        "cases": [_case(1)],
        "executed_changed_bits": "00",
        "import_origins": [],
    }
    if bits is not None:
        payload["non_executable_bits"] = bits
    with pytest.raises(module.CompareError):
        module._parse_output(json.dumps(payload), (("pkg.py", 1),), non_executable=[])


def test_compare_classifies_only_in_head_sandbox(tmp_path, monkeypatch):
    repo, base, head = _repo(tmp_path)
    monkeypatch.setattr(module, "_resolve_image_id", lambda *_: "sha256:" + "a" * 64)
    monkeypatch.setattr(
        module, "executable_lines", lambda *_: pytest.fail("host compiled PR source")
    )

    def fake(command, **kwargs):
        wrapper = kwargs["files"]["__specoracle__/runner.py"].read_text()
        payload = {
            "schema_version": 1,
            "cases": [_case(1)],
            "executed_changed_bits": "00",
            "import_origins": [["pkg", "pkg.py"]],
        }
        if "classify = True" in wrapper:
            payload["non_executable_bits"] = "01"
        return SandboxResult(0, False, json.dumps(payload), "", 0.01, "test")

    monkeypatch.setattr(module, "run_sandbox", fake)
    result = module.compare_revisions(
        repo,
        base,
        head,
        _harness(tmp_path),
        "trusted:image",
        1,
        SandboxLimits(memory="512m"),
        expected_imports=("pkg",),
    )
    assert result.status == "NO DIFFERENCE OBSERVED", result.incomplete_reason
    assert result.non_executable_changed_head_lines == (("pkg.py", 2),)
    assert not result.unexecuted_changed_head_lines


def test_omitted_changes_and_non_utf8_python(tmp_path, git_identity):
    repo, _, base = _repo(tmp_path)
    subprocess.run(["git", "mv", "pkg.py", "renamed.py"], cwd=repo, check=True)
    (repo / "latin.py").write_bytes(b"# coding: latin-1\nx='\xe9'\n")
    (repo / "binary.dat").write_bytes(b"\x00")
    (repo / "notes.md").write_text("notes")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-qm", "rename"], cwd=repo, check=True)
    head = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=repo, text=True
    ).strip()
    assert ("latin.py", 2) in module._changed_lines(repo, base, head)
    assert module._omitted_changes(repo, base, head) == (
        ("binary.dat", "binary diff"),
        ("notes.md", "non-Python file"),
        ("pkg.py", "deletion only"),
    )


def test_compare_revisions_reports_stable_difference_and_unexecuted_lines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base, head = _repo(tmp_path)
    caller_subdirectory = repo / "caller"
    caller_subdirectory.mkdir()
    monkeypatch.setattr(module, "_resolve_image_id", lambda *_: "sha256:" + "a" * 64)
    calls: dict[str, int] = {}

    def execute(
        _repo: Path, revision: str, *_args: object
    ) -> tuple[module.CompareRun, dict[str, dict[str, object]]]:
        calls[revision] = calls.get(revision, 0) + 1
        value = 1 if revision == base else 2
        run = module.CompareRun("PASS", 1, "sha256:" + "b" * 64, (("pkg.py", 1),), ())
        return run, {"value/default": _case(value)}

    monkeypatch.setattr(module, "_execute_side", execute)

    result = module.compare_revisions(
        caller_subdirectory,
        base,
        head,
        _harness(tmp_path),
        "trusted:image",
        7,
        SandboxLimits(),
        expected_imports=("pkg",),
    )

    assert result.status == "DIFFERENT"
    assert [item.case_id for item in result.differences] == ["value/default"]
    assert result.unexecuted_changed_head_lines == (("pkg.py", 2),)
    assert result.limits == SandboxLimits()
    assert calls == {base: 2, head: 2}


def test_planted_defect_and_corrected_revisions_in_docker(
    tmp_path: Path,
) -> None:
    docker_executable = shutil.which("docker")
    if docker_executable is None:
        pytest.skip("Docker CLI is unavailable")
    engine = subprocess.run(
        [docker_executable, "info"], capture_output=True, timeout=10, check=False
    )
    image = subprocess.run(
        [
            docker_executable,
            "image",
            "inspect",
            "specoracle-boundary-eligibility:latest",
        ],
        capture_output=True,
        timeout=10,
        check=False,
    )
    if engine.returncode or image.returncode:
        pytest.skip("Docker engine or Phase 3 replay image is unavailable")

    repo = tmp_path / "planted-repo"
    repo.mkdir()
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    base = _commit(repo, "pkg.py", "def value():\n    return 'base'\n")
    planted = _commit(repo, "pkg.py", "def value():\n    return 'planted'\n")
    corrected = _commit(repo, "pkg.py", "def value():\n    return 'base'\n")
    harness = tmp_path / "harness.py"
    harness.write_text(
        "import json, pkg\n"
        "print(json.dumps({'schema_version': 1, 'cases': [{'case_id': 'value/default', 'input': {}, 'result': pkg.value(), 'exception_type': None, 'visible_state': None}]}))\n",
        encoding="utf-8",
    )
    limits = SandboxLimits(timeout_seconds=20, memory="512m")

    difference = module.compare_revisions(
        repo,
        base,
        planted,
        harness,
        "specoracle-boundary-eligibility:latest",
        4002,
        limits,
        expected_imports=("pkg",),
    )
    agreement = module.compare_revisions(
        repo,
        base,
        corrected,
        harness,
        "specoracle-boundary-eligibility:latest",
        4002,
        limits,
        expected_imports=("pkg",),
    )

    assert difference.status == "DIFFERENT"
    assert [case.case_id for case in difference.differences] == ["value/default"]
    assert agreement.status == "NO DIFFERENCE OBSERVED"
    assert agreement.base_runs and agreement.head_runs
    assert all(
        run.status == "PASS" for run in (*agreement.base_runs, *agreement.head_runs)
    )


@pytest.mark.usefixtures("git_identity")
@pytest.mark.parametrize(
    ("root", "roots"), [("src", ()), ("lib/python", ("lib/python",))]
)
def test_compare_src_layout_in_docker(
    tmp_path: Path, root: str, roots: tuple[str, ...]
) -> None:
    docker = shutil.which("docker")
    if (
        docker is None
        or subprocess.run([docker, "info"], capture_output=True).returncode
    ):
        pytest.skip("Docker engine is unavailable")
    image = "specoracle-boundary-eligibility:latest"
    if subprocess.run(
        [docker, "image", "inspect", image], capture_output=True
    ).returncode:
        pytest.skip("Phase 3 replay image is unavailable")
    repo = tmp_path / "src-repo"
    repo.mkdir()
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    (repo / "script").write_text("hello")
    subprocess.run(["git", "add", "script"], cwd=repo, check=True)
    subprocess.run(
        ["git", "update-index", "--chmod=+x", "script"], cwd=repo, check=True
    )
    base = _commit(repo, f"{root}/pkg/__init__.py", "def value(): return 'base'\n")
    head = _commit(
        repo, f"{root}/pkg/__init__.py", "def value(): return 'head'\n# comment\n\n"
    )
    harness = tmp_path / "harness.py"
    harness.write_text(
        "from pathlib import Path\nassert Path('script').stat().st_mode & 0o111\nassert not Path(__file__).stat().st_mode & 0o111\n"
        "import json, pkg\nprint(json.dumps({'schema_version':1,'cases':[{'case_id':'value','input':{},'result':pkg.value(),'exception_type':None,'visible_state':None}]}))\n",
        encoding="utf-8",
    )
    result = module.compare_revisions(
        repo,
        base,
        head,
        harness,
        image,
        9,
        SandboxLimits(timeout_seconds=20, memory="512m"),
        expected_imports=("pkg",),
        source_roots=roots,
    )
    assert result.status == "DIFFERENT"
    assert result.base_runs and result.head_runs
    assert result.non_executable_changed_head_lines == (
        (f"{root}/pkg/__init__.py", 2),
        (f"{root}/pkg/__init__.py", 3),
    )
    assert all(
        run.import_origins == (("pkg", f"{root}/pkg/__init__.py"),)
        for run in (*result.base_runs, *result.head_runs)
    )
    assert all(run.status == "PASS" for run in (*result.base_runs, *result.head_runs))


def test_compare_revisions_returns_incomplete_for_nondeterminism(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base, head = _repo(tmp_path)
    monkeypatch.setattr(module, "_resolve_image_id", lambda *_: "sha256:" + "a" * 64)
    calls: dict[str, int] = {}

    def execute(
        _repo: Path, revision: str, *_args: object
    ) -> tuple[module.CompareRun, dict[str, dict[str, object]]]:
        calls[revision] = calls.get(revision, 0) + 1
        value = calls[revision]
        run = module.CompareRun("PASS", 1, "sha256:" + "b" * 64, (), ())
        return run, {"value/default": _case(value)}

    monkeypatch.setattr(module, "_execute_side", execute)

    result = module.compare_revisions(
        repo,
        base,
        head,
        _harness(tmp_path),
        "trusted:image",
        7,
        SandboxLimits(),
        expected_imports=("pkg",),
    )

    assert result.status == "INCOMPLETE"
    assert result.incomplete_reason == "harness results were nondeterministic"


@pytest.mark.parametrize("missing_side", ["base", "head"])
def test_compare_revisions_returns_incomplete_when_case_ids_differ(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, missing_side: str
) -> None:
    repo, base, head = _repo(tmp_path)
    monkeypatch.setattr(module, "_resolve_image_id", lambda *_: "sha256:" + "a" * 64)

    def execute(
        _repo: Path, revision: str, *_args: object
    ) -> tuple[module.CompareRun, dict[str, dict[str, object]]]:
        base_id = "base-only" if missing_side == "head" else "common"
        head_id = "head-only" if missing_side == "base" else "common"
        case_id = base_id if revision == base else head_id
        run = module.CompareRun("PASS", 1, "sha256:" + "b" * 64, (), ())
        return run, {case_id: _case(1)}

    monkeypatch.setattr(module, "_execute_side", execute)
    result = module.compare_revisions(
        repo,
        base,
        head,
        _harness(tmp_path),
        "trusted:image",
        7,
        SandboxLimits(),
        expected_imports=("pkg",),
    )

    assert result.status == "INCOMPLETE"
    assert "case IDs differ" in (result.incomplete_reason or "")
    assert result.case_observations
    assert result.limits == SandboxLimits()
    assert [item[:2] for item in result.run_observations] == [
        ("base", 1),
        ("base", 2),
        ("head", 1),
        ("head", 2),
    ]


def test_compare_revisions_returns_incomplete_when_image_cannot_be_resolved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base, head = _repo(tmp_path)
    monkeypatch.setattr(module, "_resolve_image_id", lambda *_: None)

    result = module.compare_revisions(
        repo,
        base,
        head,
        _harness(tmp_path),
        "missing:image",
        7,
        SandboxLimits(),
        expected_imports=("pkg",),
    )

    assert result.status == "INCOMPLETE"
    assert "image identity" in (result.incomplete_reason or "")


def test_compare_requires_expected_imports(tmp_path: Path) -> None:
    repo, base, head = _repo(tmp_path)
    with pytest.raises(module.CompareError, match="at least one staged module"):
        module.compare_revisions(
            repo, base, head, _harness(tmp_path), "trusted:image", 7, SandboxLimits()
        )


def test_compare_rejects_harness_inside_evaluated_checkout(tmp_path: Path) -> None:
    repo, base, head = _repo(tmp_path)
    harness = repo / "trusted-harness.py"
    harness.write_text("# should not be trusted from checkout\n", encoding="utf-8")

    with pytest.raises(module.CompareError, match="outside the evaluated checkout"):
        module.compare_revisions(
            repo,
            base,
            head,
            harness,
            "trusted:image",
            7,
            SandboxLimits(),
            expected_imports=("pkg",),
        )


def test_compare_checks_git_worktree_root_when_repo_is_a_subdirectory(
    tmp_path: Path,
) -> None:
    repo, base, head = _repo(tmp_path)
    subdirectory = repo / "nested"
    subdirectory.mkdir()
    harness = repo / "trusted-harness.py"
    harness.write_text("# inside worktree\n", encoding="utf-8")

    with pytest.raises(module.CompareError, match="outside the evaluated checkout"):
        module.compare_revisions(
            subdirectory,
            base,
            head,
            harness,
            "trusted:image",
            7,
            SandboxLimits(),
            expected_imports=("pkg",),
        )


def test_execute_side_rejects_reserved_namespace_collision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        module,
        "_tree_entries",
        lambda *_: {"__SpecOracle__/runner.py": (b"project code", "100644")},
    )

    run, records = module._execute_side(
        tmp_path,
        "head",
        b"# reviewer harness",
        7,
        "sha256:" + "a" * 64,
        ("pkg",),
        (),
        SandboxLimits(),
        "docker",
    )

    assert run.status == "INCOMPLETE"
    assert "reserved harness namespace" in (run.reason or "")
    assert records is None


def test_changed_lines_support_unicode_spaces_and_tabs_in_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = "caf\u00e9 name\t.py"
    calls = 0

    def fake_git(_repo: Path, *args: str) -> bytes:
        nonlocal calls
        calls += 1
        if "--name-only" in args:
            return path.encode("utf-8") + b"\0"
        return (
            b"diff --git a/file b/file\n+++ "
            + path.encode("utf-8")
            + b"\n@@ -0,0 +1 @@\n+value = 3\n"
        )

    monkeypatch.setattr(module, "_git", fake_git)
    monkeypatch.setattr(module, "_tree", lambda *_: {path: b"value = 3\n"})
    assert module._changed_lines(tmp_path, "base", "head") == ((path, 1),)


def test_changed_lines_maps_python_file_to_directory_transition(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    base = _commit(repo, "pkg.py", "value = 1\n")
    (repo / "pkg.py").unlink()
    (repo / "pkg.py").mkdir()
    (repo / "pkg.py" / "child.py").write_text("value = 2\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "-m",
            "replace file with directory",
        ],
        check=True,
        capture_output=True,
    )
    head = subprocess.check_output(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], text=True
    ).strip()

    assert module._changed_lines(repo, base, head) == (("pkg.py/child.py", 1),)


def test_changed_lines_accepts_real_git_path_with_spaces(tmp_path: Path) -> None:
    repo = tmp_path / "repo with space"
    repo.mkdir()
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    base = _commit(repo, "pkg/module name.py", "value = 1\n")
    head = _commit(repo, "pkg/module name.py", "value = 2\n")

    assert module._changed_lines(repo, base, head) == (("pkg/module name.py", 1),)


def test_changed_lines_does_not_read_added_source_as_a_file_header(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    monkeypatch.setattr(
        module,
        "_git",
        lambda _repo, *args: (
            b"pkg.py\0"
            if "--name-only" in args
            else b"+++ pkg.py\n@@ -1 +1 @@\n-old\n+++ source text\n"
        ),
    )
    monkeypatch.setattr(module, "_tree", lambda *_: {"pkg.py": b"+++ source text\n"})

    assert module._changed_lines(repo, "base", "head") == (("pkg.py", 1),)


def test_changed_lines_ignores_git_diff_opts_context_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base, head = _repo(tmp_path)
    monkeypatch.setenv("GIT_DIFF_OPTS", "--unified=3")

    assert module._changed_lines(repo, base, head) == (("pkg.py", 2),)


def test_changed_lines_rejects_evidence_outside_head_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        module,
        "_git",
        lambda _repo, *args: (
            b"missing.py\0"
            if "--name-only" in args
            else b"+++ missing.py\n@@ -0,0 +1 @@\n+value = 1\n"
        ),
    )
    monkeypatch.setattr(module, "_tree", lambda *_: {})

    with pytest.raises(module.CompareError, match="does not match the head snapshot"):
        module._changed_lines(tmp_path, "base", "head")


def test_canonical_records_distinguish_boolean_from_integer() -> None:
    boolean = {"case": {**_case(1), "result": True}}
    integer = {"case": {**_case(1), "result": 1}}

    assert module._canonical_records(boolean) != module._canonical_records(integer)


def test_changed_lines_accepts_crlf_and_lf_and_rejects_bare_cr(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        module,
        "_git",
        lambda _repo, *args: (
            b"lines.py\0"
            if "--name-only" in args
            else b"+++ lines.py\n@@ -0,0 +1,2 @@\n+a = 1\n+b = 2\n"
        ),
    )
    monkeypatch.setattr(module, "_tree", lambda *_: {"lines.py": b"a = 1\r\nb = 2\n"})
    assert module._changed_lines(tmp_path, "base", "head") == (
        ("lines.py", 1),
        ("lines.py", 2),
    )

    monkeypatch.setattr(module, "_tree", lambda *_: {"lines.py": b"a = 1\rb = 2\n"})
    with pytest.raises(module.CompareError, match="ambiguous.*bare CR"):
        module._changed_lines(tmp_path, "base", "head")


def test_compare_revisions_returns_incomplete_for_bare_cr_changed_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base, head = _repo(tmp_path)
    monkeypatch.setattr(
        module,
        "_changed_lines",
        lambda *_args: (_ for _ in ()).throw(
            module.CompareError(
                "changed-line mapping is ambiguous due to bare CR line endings"
            )
        ),
    )

    result = module.compare_revisions(
        repo,
        base,
        head,
        _harness(tmp_path),
        "trusted:image",
        7,
        SandboxLimits(),
        expected_imports=("pkg",),
    )

    assert result.status == "INCOMPLETE"
    assert "bare CR" in (result.incomplete_reason or "")


def test_parse_output_preserves_exact_decimals_and_rejects_non_finite() -> None:
    def payload_for(number_token: str) -> str:
        return (
            '{"schema_version":1,"cases":[{"case_id":"num/precision","input":{},'
            f'"result":{number_token},"exception_type":null,"visible_state":null'
            '}],"executed_changed_bits":"","import_origins":[]}'
        )

    base_records, _, _ = module._parse_output(payload_for("0.1"))
    head_records, _, _ = module._parse_output(payload_for("0.10000000000000001"))

    assert module._canonical_records(base_records) != module._canonical_records(
        head_records
    )
    one_decimal, _, _ = module._parse_output(payload_for("1.0"))
    two_decimals, _, _ = module._parse_output(payload_for("1.00"))
    exponent_decimal, _, _ = module._parse_output(payload_for("1e0"))
    integer, _, _ = module._parse_output(payload_for("1"))
    assert module._canonical_records(one_decimal) == module._canonical_records(
        two_decimals
    )
    assert module._canonical_records(exponent_decimal) != module._canonical_records(
        integer
    )

    for token in ("1e0", "1.0e0", "120", "1.2e2", "0.000", "-0.0"):
        records, _, _ = module._parse_output(payload_for(token))
        canonical = module._canonical_records(records)["num/precision"]
        json.loads(canonical, parse_float=module._parse_decimal)
        assert canonical

    source = module._runner_source("__specoracle__/harness.py", 1, ("pkg",), ())
    assert "parse_float=parse_decimal" in source
    assert "parse_int=parse_integer" in source
    assert "parse_constant=reject_constant" in source
    assert "dumps_json(harness_payload)" in source

    for bad_token in ("NaN", "Infinity", "-Infinity", "1e20000", "1" * 1025):
        with pytest.raises(module.CompareError, match="valid JSON"):
            module._parse_output(payload_for(bad_token))


def test_runner_decimal_round_trip_preserves_decimal_type() -> None:
    source = module._runner_source("__specoracle__/harness.py", 1, ("pkg",), ())
    tree = ast.parse(source)
    serializer = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == "dumps_json"
    )
    namespace: dict[str, object] = {"Decimal": Decimal, "json": json}
    exec(
        compile(ast.Module(body=[serializer], type_ignores=[]), "<runner>", "exec"),
        namespace,
    )
    dumps_json = namespace["dumps_json"]
    assert callable(dumps_json)

    def records_for(value: object) -> dict[str, dict[str, object]]:
        payload = {
            "schema_version": 1,
            "cases": [
                {
                    "case_id": "number",
                    "input": {},
                    "result": value,
                    "exception_type": None,
                    "visible_state": None,
                }
            ],
            "executed_changed_bits": "",
            "import_origins": [],
        }
        wire = dumps_json(payload)
        assert isinstance(wire, str)
        return module._parse_output(wire)[0]

    decimal_one = records_for(Decimal("1e0"))
    decimal_two = records_for(Decimal("1.00"))
    integer = records_for(1)
    assert module._canonical_records(decimal_one) == module._canonical_records(
        decimal_two
    )
    assert module._canonical_records(decimal_one) != module._canonical_records(integer)


def test_git_disables_replacement_refs(monkeypatch: pytest.MonkeyPatch) -> None:
    observed: dict[str, object] = {}

    def run(*args: object, **kwargs: object) -> object:
        observed.update(kwargs)
        return type("Result", (), {"returncode": 0, "stdout": b"", "stderr": b""})()

    monkeypatch.setattr(module.subprocess, "run", run)
    module._git(Path.cwd(), "rev-parse", "HEAD")

    assert observed["env"]["GIT_NO_REPLACE_OBJECTS"] == "1"
    assert "GIT_LITERAL_PATHSPECS" not in observed["env"]


def test_changed_lines_ignores_inherited_literal_pathspecs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base, head = _repo(tmp_path)
    monkeypatch.setenv("GIT_LITERAL_PATHSPECS", "1")

    assert module._changed_lines(repo, base, head) == (("pkg.py", 2),)


def test_compare_revisions_detects_distinct_decimal_numbers_as_different(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from specoracle.report import render_compare_markdown

    repo, base, head = _repo(tmp_path)
    monkeypatch.setattr(module, "_resolve_image_id", lambda *_: "sha256:" + "a" * 64)

    base_records, _, _ = module._parse_output(
        '{"schema_version":1,"cases":[{"case_id":"num/precision","input":{},'
        '"result":0.1,"exception_type":null,"visible_state":null'
        '}],"executed_changed_bits":"00","import_origins":[]}',
        (("pkg.py", 2),),
    )
    head_records, _, _ = module._parse_output(
        '{"schema_version":1,"cases":[{"case_id":"num/precision","input":{},'
        '"result":0.10000000000000001,"exception_type":null,"visible_state":null'
        '}],"executed_changed_bits":"00","import_origins":[]}',
        (("pkg.py", 2),),
    )

    def execute(
        _repo: Path, revision: str, *_args: object
    ) -> tuple[module.CompareRun, dict[str, dict[str, object]]]:
        records = base_records if revision == base else head_records
        run = module.CompareRun("PASS", 1, "sha256:" + "b" * 64, (), ())
        return run, records

    monkeypatch.setattr(module, "_execute_side", execute)

    result = module.compare_revisions(
        repo,
        base,
        head,
        _harness(tmp_path),
        "trusted:image",
        7,
        SandboxLimits(),
        expected_imports=("pkg",),
    )

    assert result.status == "DIFFERENT"
    assert [item.case_id for item in result.differences] == ["num/precision"]
    rendered = render_compare_markdown(result)
    assert "0.10000000000000001" in rendered


def test_changed_lines_ignores_inter_hunk_context_git_config(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    base_lines = [f"line_{i} = {i}" for i in range(1, 11)]
    head_lines = list(base_lines)
    head_lines[0] = "line_1 = 101"
    head_lines[9] = "line_10 = 110"
    base = _commit(repo, "pkg.py", "\n".join(base_lines) + "\n")
    head = _commit(repo, "pkg.py", "\n".join(head_lines) + "\n")
    subprocess.run(
        ["git", "-C", str(repo), "config", "diff.interHunkContext", "100"],
        check=True,
    )

    assert module._changed_lines(repo, base, head) == (("pkg.py", 1), ("pkg.py", 10))
