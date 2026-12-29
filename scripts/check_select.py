#!/usr/bin/env python3
"""Pick the backend test files a change can affect, from the import graph of ai-backend.

`select_backend_tests(root, files)` returns a sorted list of test file paths (relative to ai-backend/) or None
when the whole suite must run. The rule is sound for plain Python changes and falls back to the whole suite for
everything it cannot follow: the two dependency files, the settings schema, the test setup, a deleted module.
Any other committed file under `ai-backend/` is data — a fixture, a phrase table, a cassette — and is followed by
the modules and tests that name it by file name, like the code that loads it; data no module or test names still
means the whole suite. An image outside the web assets is a screenshot or frame: named it is followed like data,
unnamed it is scratch and selects only the source readers (an emulator frame committed by a run does not cost the
gate its whole suite). Web assets and the example config keep their own rule below.
"""
from __future__ import annotations

import ast
from pathlib import Path, PurePosixPath

BACKEND_DIR = "ai-backend"
SRC_DIR = f"{BACKEND_DIR}/src"
TESTS_DIR = f"{BACKEND_DIR}/tests"
PACKAGE = "utubot"
TEST_PACKAGE = "tests"
EVERYTHING_UNDER = ("ai/settings/",)
# A dependency change can reach any test, so these two never narrow: the whole suite runs for them.
EVERYTHING_FILES = (f"{BACKEND_DIR}/pyproject.toml", f"{BACKEND_DIR}/uv.lock")
BACKEND_DOCS = (".md",)
WEB_ASSETS = f"{SRC_DIR}/{PACKAGE}/web/"
# Screenshots and frames outside the web assets: named by a module or test they are data, unnamed they are scratch.
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp")
# The wire contract is read by name; a change to it reaches the tests that mention it.
CONTRACT_FILE = "ai/CONTRACT.md"
CONTRACT_READERS = ("CONTRACT",)
JS_TESTS = f"{BACKEND_DIR}/tests/js/"
# A change to a web asset or the example config reaches the tests that serve or read it.
ASSET_READERS = ("webui", "web/", "/ui", "static", "config.example")
# A test that reads the source tree as text sees every change, so it always runs when anything is selected.
SOURCE_READERS = ("rglob(", "os.walk(", "inspect.getsource(", ".glob(")


def _module_of(root: Path, path: Path) -> str | None:
    """Dotted module name of a Python file under ai-backend/src or ai-backend/tests."""
    for base in (root / SRC_DIR, root / BACKEND_DIR):
        try:
            parts = list(path.relative_to(base).with_suffix("").parts)
        except ValueError:
            continue
        if base.name == "src" or parts[0] == TEST_PACKAGE:
            if parts[-1] == "__init__":
                parts.pop()
            return ".".join(parts) or None
    return None


def _imports(tree: ast.AST, module: str, is_package: bool) -> set[str]:
    """Every dotted name a module imports, relative imports resolved and `from a import b` as a.b."""
    package = module if is_package else module.rpartition(".")[0]
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base_parts = package.split(".")
                base_parts = base_parts[: len(base_parts) - (node.level - 1)]
                base = ".".join(base_parts + ([node.module] if node.module else []))
            else:
                base = node.module or ""
            if base:
                names.add(base)
                names.update(f"{base}.{alias.name}" for alias in node.names)
    return names


def build_graph(root: Path) -> tuple[dict[str, str], dict[str, set[str]]]:
    """(module name -> file path relative to the root, module name -> modules it imports that exist)."""
    paths: dict[str, str] = {}
    for base in (root / SRC_DIR, root / TESTS_DIR):
        for path in base.rglob("*.py"):
            module = _module_of(root, path)
            if module:
                paths[module] = path.relative_to(root).as_posix()
    graph: dict[str, set[str]] = {}
    for module, rel in paths.items():
        try:
            tree = ast.parse((root / rel).read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            graph[module] = set()
            continue
        found = _imports(tree, module, rel.endswith("__init__.py"))
        edges = {name for name in found if name in paths}
        for name in list(edges):
            parts = name.split(".")
            edges.update(".".join(parts[:i]) for i in range(1, len(parts)) if ".".join(parts[:i]) in paths)
        graph[module] = edges - {module}
    return paths, graph


def _mentions(text: str, name: str) -> bool:
    """A test names a file by its name, or imports a Python script by its module name."""
    if name in text:
        return True
    if name.endswith(".py"):
        stem = name[: -len(".py")]
        return f"import {stem}" in text or f"from {stem} import" in text
    return False


def _is_test_file(rel: str) -> bool:
    name = rel.rsplit("/", 1)[-1]
    return rel.startswith(TESTS_DIR + "/") and name.startswith("test_") and name.endswith(".py")


def select_backend_tests(root: Path, files: list[str] | None) -> list[str] | None:
    """Test files (relative to ai-backend/) for the changed files, or None for the whole suite."""
    if files is None:
        return None
    changed_modules: set[str] = set()
    named: set[str] = set()
    data_files: list[str] = []
    image_files: list[str] = []
    touches_assets = False
    touches_contract = False
    for rel in files:
        if rel.startswith(EVERYTHING_UNDER):
            return None
        if rel == CONTRACT_FILE:
            touches_contract = True
        elif rel.startswith(JS_TESTS):
            continue  # run by `node --test`, not by pytest
        elif rel.startswith(BACKEND_DIR + "/"):
            inner = rel[len(BACKEND_DIR) + 1 :]
            if rel in EVERYTHING_FILES:
                return None
            elif rel.endswith(".py") and (rel.startswith(SRC_DIR + "/") or rel.startswith(TESTS_DIR + "/")):
                if inner == "tests/conftest.py" or inner == "tests/__init__.py":
                    return None
                if not (root / rel).exists():
                    return None
                module = _module_of(root, root / rel)
                if module is None:
                    return None
                changed_modules.add(module)
            elif rel.endswith(BACKEND_DOCS) or rel.startswith(f"{BACKEND_DIR}/scripts/"):
                named.add(PurePosixPath(rel).name)
            elif rel.startswith(WEB_ASSETS) or inner == "config.example.toml":
                touches_assets = True
            elif PurePosixPath(rel).suffix.lower() in IMAGE_SUFFIXES:
                image_files.append(rel)  # a screenshot or frame: scratch unless a module or test names it
            else:
                data_files.append(rel)  # a fixture, a phrase table, a cassette: followed by the name it is read by
        else:
            named.add(PurePosixPath(rel).name)
    paths, graph = build_graph(root)
    for rel in data_files:
        base = PurePosixPath(rel).name
        loaders = {
            module
            for module, mrel in paths.items()
            if base in (root / mrel).read_text(encoding="utf-8", errors="replace")
        }
        if not loaders:
            return None  # data no module or test reads by name: the whole suite, as before
        changed_modules |= loaders
        named.add(base)
    for rel in image_files:
        base = PurePosixPath(rel).name
        loaders = {
            module
            for module, mrel in paths.items()
            if base in (root / mrel).read_text(encoding="utf-8", errors="replace")
        }
        if loaders:
            changed_modules |= loaders
            named.add(base)
    reverse: dict[str, set[str]] = {module: set() for module in graph}
    for module, edges in graph.items():
        for edge in edges:
            reverse[edge].add(module)
    affected = set(changed_modules)
    queue = list(changed_modules)
    while queue:
        for dependant in reverse.get(queue.pop(), ()):
            if dependant not in affected:
                affected.add(dependant)
                queue.append(dependant)
    selected: set[str] = set()
    for module, rel in paths.items():
        if not _is_test_file(rel):
            continue
        text = (root / rel).read_text(encoding="utf-8", errors="replace")
        if (
            module in affected
            or any(marker in text for marker in SOURCE_READERS)
            or any(_mentions(text, name) for name in named)
            or (touches_assets and any(marker in text for marker in ASSET_READERS))
            or (touches_contract and any(marker in text for marker in CONTRACT_READERS))
        ):
            selected.add(rel[len(BACKEND_DIR) + 1 :])
    return sorted(selected)
