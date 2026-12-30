from __future__ import annotations

import pytest

from specoracle.verify.dependency_views import (
    DependencyViewError,
    compare_watched_paths,
    project_dependency_view,
    pytest_config_changed,
    pytest_config_projection,
    raw_projection,
    setup_cfg_projection,
)


def test_pyproject_projection_is_typed_and_keeps_list_order() -> None:
    content = b"""[project]
name = 'identity'
requires-python = '>=3.11'
dependencies = ['one', 'two']
dynamic = ['version']
[tool.uv]
custom-field = 'ignored'
"""
    view = project_dependency_view("pyproject.toml", content)
    assert view["project.requires-python"] == ">=3.11"
    assert view["project.dependencies"] == ["one", "two"]
    assert view["project.dynamic"] == ["version"]
    assert not any(key.startswith("tool.uv.") for key in view)
    assert view["project.name"] == "identity"


def test_pyproject_absent_and_empty_are_distinct() -> None:
    assert project_dependency_view("pyproject.toml", b"[project]\n") == {}
    assert project_dependency_view(
        "pyproject.toml", b"[project]\ndependencies = []\n"
    ) == {"project.dependencies": []}


def test_dynamic_dependency_declaration_is_unverifiable() -> None:
    with pytest.raises(DependencyViewError, match="dynamic project dependencies"):
        project_dependency_view(
            "pyproject.toml", b"[project]\ndynamic=['dependencies']\n"
        )


def test_malformed_dynamic_list_is_reported_without_type_error() -> None:
    with pytest.raises(DependencyViewError, match="malformed project.dynamic list"):
        project_dependency_view(
            "pyproject.toml", b"[project]\ndynamic=[{bad='shape'}]\n"
        )


def test_malformed_watched_toml_is_rejected() -> None:
    with pytest.raises(DependencyViewError, match="malformed watched TOML"):
        project_dependency_view("pyproject.toml", b"[project\n")


def test_setup_cfg_projection_selects_dependency_fields() -> None:
    view = setup_cfg_projection(
        b"[options]\ninstall_requires = package>=1\npython_requires = >=3.11\n"
        b"[options.extras_require]\ntest = pytest\n"
    )
    assert view == {
        "options.install_requires": "package>=1",
        "options.python_requires": ">=3.11",
        "options.extras_require.test": "pytest",
    }


@pytest.mark.parametrize("value", ["%(requirements)s", "file:requirements.in"])
def test_setup_cfg_dependency_indirections_are_rejected(value: str) -> None:
    content = f"[options]\ninstall_requires = {value}\n".encode()
    with pytest.raises(DependencyViewError, match="dependency indirection"):
        setup_cfg_projection(content)


def test_setup_py_and_locks_use_raw_bytes_without_execution() -> None:
    content = b"not parsed\x00"
    assert project_dependency_view("setup.py", content) == content
    assert project_dependency_view("poetry.lock", content) == content
    assert raw_projection(content) == content


def test_config_only_views_capture_pytest_and_raw_ini() -> None:
    assert pytest_config_projection(
        "pyproject.toml", b"[tool.pytest.ini_options]\naddopts='-q'\n"
    ) == {"tool.pytest.ini_options": {"addopts": "-q"}}
    assert pytest_config_projection(
        "tox.ini", b"[pytest]\naddopts=-q\n[other]\na=b\n"
    ) == {"pytest": {"addopts": "-q"}}


def test_pytest_config_change_ignores_non_pytest_edits_and_nested_manifests() -> None:
    before = {
        "pyproject.toml": b"[project]\nname='x'\n[tool.ruff]\nline-length=80\n",
        "docs/pyproject.toml": b"bad toml [[",
        "tox.ini": b"[pytest]\naddopts=-q\n[other]\nx=1\n",
    }
    after = {
        "pyproject.toml": b"[project]\nname='x'\n[tool.ruff]\nline-length=100\n",
        "docs/pyproject.toml": b"also bad [[",
        "tox.ini": b"[pytest]\naddopts = -q\n[other]\nx=2\n",
    }
    assert not pytest_config_changed(before, after)


def test_pytest_config_change_detects_relevant_root_setting() -> None:
    assert pytest_config_changed(
        {"pyproject.toml": b"[tool.pytest.ini_options]\naddopts='-q'\n"},
        {"pyproject.toml": b"[tool.pytest.ini_options]\naddopts='-v'\n"},
    )


def test_watched_comparison_distinguishes_deletion_and_empty() -> None:
    assert compare_watched_paths({"a": {}}, {"a": []}, {"a", "b"}) == ("a",)
    assert compare_watched_paths({"a": {}}, {}, {"a"}) == ("a",)


def test_pytest_config_change_detects_conftest_add_edit_delete() -> None:
    assert pytest_config_changed({}, {"nested/conftest.py": b"x"})
    assert pytest_config_changed(
        {"nested/conftest.py": b"x"}, {"nested/conftest.py": b"y"}
    )
    assert pytest_config_changed({"nested/conftest.py": b"x"}, {})
    assert not pytest_config_changed({"README.md": b"a"}, {"README.md": b"b"})


def test_setup_cfg_normalizes_dashed_dependency_options() -> None:
    assert setup_cfg_projection(b"[options]\ninstall-requires = package>=1\n") == {
        "options.install_requires": "package>=1"
    }


def test_poetry_ignores_description_but_tracks_dependencies_and_sources() -> None:
    content = b"""[tool.poetry]
description = 'before'
[tool.poetry.dependencies]
example = '1'
[[tool.poetry.source]]
name = 'private'
url = 'https://example.org/simple'
"""
    view = project_dependency_view("pyproject.toml", content)
    assert view == project_dependency_view(
        "pyproject.toml", content.replace(b"before", b"after")
    )
    assert view != project_dependency_view(
        "pyproject.toml", content.replace(b"'1'", b"'2'")
    )
    assert view != project_dependency_view(
        "pyproject.toml", content.replace(b".org", b".net")
    )


@pytest.mark.parametrize(
    "path", ["pytest.ini", ".pytest.ini", "pytest.toml", ".pytest.toml"]
)
def test_empty_pytest_file_addition_and_removal(path: str) -> None:
    assert pytest_config_changed({}, {path: b""})
    assert pytest_config_changed({path: b""}, {})


@pytest.mark.parametrize(
    ("path", "section"), [("pytest.toml", "pytest"), ("pyproject.toml", "tool.pytest")]
)
def test_native_pytest_settings_change(path: str, section: str) -> None:
    before = f"[{section}]\naddopts = ['-q']\n".encode()
    assert pytest_config_changed({path: before}, {path: before.replace(b"-q", b"-v")})


@pytest.mark.parametrize("tool", ["uv", "pdm", "hatch"])
def test_tool_metadata_does_not_change_dependencies(tool: str) -> None:
    content = f"[tool.{tool}]\ndescription = 'before'\n".encode()
    view = project_dependency_view("pyproject.toml", content)
    assert view == project_dependency_view(
        "pyproject.toml", content.replace(b"before", b"after")
    )
    assert view == project_dependency_view("pyproject.toml", b"")


@pytest.mark.parametrize(
    "setting",
    [
        "poetry.group.test.dependencies.example = 'old'",
        "poetry.group.test.include-groups = ['old']",
        "uv.sources.example = { path = 'old' }",
        "uv.index = [{ url = 'https://old.example.org' }]",
        "uv.workspace.members = ['old']",
        "uv.dev-dependencies = ['old']",
        "pdm.source = [{ url = 'https://old.example.org' }]",
        "pdm.dev-dependencies.test = ['old']",
        "hatch.envs.test.dependencies = ['old']",
        "hatch.envs.test.features = ['old']",
        "hatch.metadata.hooks.old = {}",
    ],
)
def test_tool_dependency_changes_are_retained(setting: str) -> None:
    content = f"tool.{setting}\n".encode()
    assert project_dependency_view(
        "pyproject.toml", content
    ) != project_dependency_view("pyproject.toml", content.replace(b"old", b"new"))


@pytest.mark.parametrize(
    ("path", "metadata", "settings"),
    [
        ("pyproject.toml", b"[project]\nname='example'\n", b"[tool.pytest]\n"),
        ("setup.cfg", b"[metadata]\nname=example\n", b"[tool:pytest]\n"),
    ],
)
def test_shared_manifest_presence_only_warns_for_pytest_sections(
    path: str, metadata: bytes, settings: bytes
) -> None:
    manifest = {path: metadata}
    configured = {path: metadata + settings}
    assert not pytest_config_changed({}, manifest)
    assert not pytest_config_changed(manifest, {})
    assert pytest_config_changed(manifest, configured)
    assert pytest_config_changed(configured, manifest)


@pytest.mark.parametrize(
    "table",
    [
        "tool.poetry.scripts",
        "tool.poetry.group.dev.scripts",
        "tool.hatch.envs.default.scripts",
        "tool.pdm.scripts",
        "tool.uv.custom",
    ],
)
def test_unrelated_tool_edits_are_ignored(table: str) -> None:
    content = f"[{table}]\nrun = 'before'\n".encode()
    view = project_dependency_view("pyproject.toml", content)
    assert view == project_dependency_view(
        "pyproject.toml", content.replace(b"before", b"after")
    )
    assert view == project_dependency_view("pyproject.toml", b"")
