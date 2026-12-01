from __future__ import annotations

import ast
from pathlib import Path

FORBIDDEN_TOP_LEVEL_PACKAGES = {
    "fastapi",
    "starlette",
    "sqlalchemy",
    "pydantic",
    "pydantic_settings",
    "litellm",
    "httpx",
    "yaml",
    "alembic",
    "pgvector",
}


def test_domain_has_no_framework_imports() -> None:
    domain_dir = Path(__file__).resolve().parents[2] / "src" / "signal_stack" / "domain"
    py_files = list(domain_dir.rglob("*.py"))
    assert py_files, "Expected domain Python files to exist"

    violations: list[str] = []
    for file_path in py_files:
        tree = ast.parse(file_path.read_text(encoding="utf-8"), filename=str(file_path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    if top in FORBIDDEN_TOP_LEVEL_PACKAGES:
                        violations.append(f"{file_path.name}: import {alias.name}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".")[0]
                if top in FORBIDDEN_TOP_LEVEL_PACKAGES:
                    violations.append(f"{file_path.name}: from {node.module} import ...")

    assert not violations, f"Framework imports found in domain layer: {violations}"
