"""Run bounded WSGI requests in the restricted Docker sandbox."""

from __future__ import annotations

import json
import re
from pathlib import Path

from .sandbox import DEFAULT_IMAGE, SandboxLimits, SandboxResult, run_sandbox
from .adapter_plans import WsgiPlan

_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,127}$")
_PATH = re.compile(r"^/[A-Za-z0-9_./-]{0,255}$")
_MAX_BODY_BYTES = 16_384
_HARNESS = r"""import importlib.util, io, json, sys
spec = importlib.util.spec_from_file_location("specoracle_wsgi_app", "/work/app.py")
if spec is None or spec.loader is None:
    raise RuntimeError("application import failed")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
app = getattr(module, json.loads(sys.argv[1]))
request = json.loads(sys.argv[2])
expected = json.loads(sys.argv[3])
body = request["body"].encode("utf-8")
environ = {"REQUEST_METHOD": request["method"], "PATH_INFO": request["path"],
           "QUERY_STRING": "", "SERVER_NAME": "localhost", "SERVER_PORT": "80",
           "SERVER_PROTOCOL": "HTTP/1.1", "wsgi.version": (1, 0),
           "wsgi.url_scheme": "http", "wsgi.input": io.BytesIO(body),
           "wsgi.errors": io.StringIO(), "wsgi.multithread": False,
           "wsgi.multiprocess": False, "wsgi.run_once": True,
           "CONTENT_LENGTH": str(len(body))}
state = {"status": None, "headers": None}
def start_response(status, headers, exc_info=None):
    if state["status"] is not None and exc_info is None:
        raise AssertionError("start_response called more than once")
    state["status"], state["headers"] = status, headers
    return lambda data: None
chunks = []
for chunk in app(environ, start_response):
    if not isinstance(chunk, bytes):
        raise TypeError("WSGI response chunks must be bytes")
    chunks.append(chunk)
    if sum(map(len, chunks)) > 16384:
        raise ValueError("WSGI response exceeded body limit")
if state["status"] is None:
    raise RuntimeError("WSGI application did not call start_response")
status = int(state["status"].split(" ", 1)[0])
actual_body = b"".join(chunks).decode("utf-8", errors="strict")
if status != expected["status"] or actual_body != expected["body"]:
    raise AssertionError("WSGI response did not match expected status and body")
print("SPECORACLE_WSGI:passed")
"""


def run_wsgi_check(
    *,
    app_path: Path,
    app_name: str,
    method: str,
    path: str,
    expected_status: int,
    expected_body: str,
    body: str = "",
    image: str = DEFAULT_IMAGE,
    limits: SandboxLimits = SandboxLimits(),
    docker_executable: str = "docker",
) -> SandboxResult:
    """Call one staged WSGI app in process, without opening a socket."""
    app_path = Path(app_path).resolve(strict=True)
    if not app_path.is_file() or app_path.suffix != ".py":
        raise ValueError("app_path must be a Python source file")
    if type(app_name) is not str or not _IDENTIFIER.fullmatch(app_name):
        raise ValueError("app_name must be a Python identifier")
    if type(method) is not str or method not in {
        "GET",
        "POST",
        "PUT",
        "PATCH",
        "DELETE",
    }:
        raise ValueError("unsupported HTTP method")
    if type(path) is not str or not _PATH.fullmatch(path) or ".." in path.split("/"):
        raise ValueError("path must be a bounded local URL path")
    if type(expected_status) is not int or not 100 <= expected_status <= 599:
        raise ValueError("expected_status must be an HTTP status code")
    if any(type(value) is not str for value in (body, expected_body)):
        raise ValueError("request and expected bodies must be strings")
    if (
        len(body.encode("utf-8")) > _MAX_BODY_BYTES
        or len(expected_body.encode("utf-8")) > _MAX_BODY_BYTES
    ):
        raise ValueError("request or expected body exceeds the supported size")
    request_json = json.dumps(
        {"method": method, "path": path, "body": body}, separators=(",", ":")
    )
    expected_json = json.dumps(
        {"status": expected_status, "body": expected_body}, separators=(",", ":")
    )
    return run_sandbox(
        [
            "python",
            "-B",
            "-c",
            _HARNESS,
            json.dumps(app_name),
            request_json,
            expected_json,
        ],
        files={"app.py": app_path},
        source_root=app_path.parent,
        image=image,
        limits=limits,
        docker_executable=docker_executable,
    )


def run_wsgi_plan(
    *,
    app_path: Path,
    plan: WsgiPlan,
    image: str = DEFAULT_IMAGE,
    limits: SandboxLimits = SandboxLimits(),
    docker_executable: str = "docker",
) -> SandboxResult:
    """Execute a validated WSGI plan against one staged application."""
    if type(plan) is not WsgiPlan:
        raise ValueError("validated WsgiPlan required")
    plan = WsgiPlan.from_mapping(
        {
            "version": 1,
            "kind": "wsgi",
            "app": plan.app,
            "method": plan.method,
            "path": plan.path,
            "expected_status": plan.expected_status,
            "expected_body": plan.expected_body,
            "body": plan.body,
        }
    )
    return run_wsgi_check(
        app_path=app_path,
        app_name=plan.app,
        method=plan.method,
        path=plan.path,
        expected_status=plan.expected_status,
        expected_body=plan.expected_body,
        body=plan.body,
        image=image,
        limits=limits,
        docker_executable=docker_executable,
    )
