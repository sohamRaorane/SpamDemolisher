"""Verification: isolated execution of staged source and tests."""

from .fixture import run_boundary_fixture
from .api_adapter import run_wsgi_check, run_wsgi_plan
from .adapter_plans import AdapterPlan, SqlitePlan, WsgiPlan, parse_adapter_plan
from .adapter_result import (
    AdapterOutcome,
    AdapterStatus,
    classify_adapter_result,
    render_adapter_outcome,
)
from .database_adapter import run_sqlite_check, run_sqlite_plan
from .database_fixtures import run_database_fixture
from .mutation import Mutant, generate_mutants
from .sandbox import (
    DEFAULT_IMAGE,
    SandboxError,
    SandboxLimits,
    SandboxResult,
    build_docker_command,
    run_sandbox,
)
from .project_runs import ProjectRun, ProjectRunError, run_project_tests
from .compare import (
    BehaviorDifference,
    CompareError,
    CompareResult,
    CompareRun,
    compare_revisions,
)

__all__ = [
    "DEFAULT_IMAGE",
    "AdapterOutcome",
    "AdapterPlan",
    "AdapterStatus",
    "Mutant",
    "SandboxError",
    "SandboxLimits",
    "SandboxResult",
    "ProjectRun",
    "ProjectRunError",
    "BehaviorDifference",
    "CompareError",
    "CompareResult",
    "CompareRun",
    "compare_revisions",
    "run_project_tests",
    "SqlitePlan",
    "WsgiPlan",
    "build_docker_command",
    "generate_mutants",
    "classify_adapter_result",
    "parse_adapter_plan",
    "run_database_fixture",
    "run_sqlite_check",
    "run_sqlite_plan",
    "run_wsgi_check",
    "run_wsgi_plan",
    "render_adapter_outcome",
    "run_boundary_fixture",
    "run_sandbox",
]
