"""Static consistency checks that do not need a display or the GUI stack.

Two classes of bug are easy to introduce in a large Qt code base and painful
to find at runtime, because they only fire when a particular widget is built:

1. a Qt class or helper used but never imported;
2. ``from app.x import Name`` where ``Name`` no longer exists.

This script catches both by parsing the AST - no imports are executed, so it
runs anywhere, including CI without PySide6 installed.

    python -m scripts.check_imports
"""

from __future__ import annotations

import ast
import builtins
import sys
from pathlib import Path
from typing import Dict, List, Set, Tuple

ROOT = Path(__file__).resolve().parents[1]
BUILTINS = set(dir(builtins)) | {"__file__", "__name__", "__doc__", "__spec__", "self", "cls"}


def python_files() -> List[Path]:
    files = []
    for path in sorted(ROOT.rglob("*.py")):
        if any(part in {".git", "build", "dist", "__pycache__", ".venv"} for part in path.parts):
            continue
        files.append(path)
    return files


class Collector(ast.NodeVisitor):
    """Collects every name bound anywhere in a module, plus every name read.

    A flat (module-wide) scope is intentional: it can miss a name that is
    defined in one function and used in another, but it never reports a false
    positive, which is what makes the output actionable.
    """

    def __init__(self) -> None:
        self.bound: Set[str] = set()
        self.used: Set[Tuple[str, int]] = set()

    # -- binding forms ------------------------------------------------------
    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            self.bound.add((alias.asname or alias.name).split(".")[0])
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        for alias in node.names:
            self.bound.add(alias.asname or alias.name)
        self.generic_visit(node)

    def visit_FunctionDef(self, node) -> None:
        self.bound.add(node.name)
        self._bind_args(node.args)
        self.generic_visit(node)

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Lambda(self, node: ast.Lambda) -> None:
        self._bind_args(node.args)
        self.generic_visit(node)

    def _bind_args(self, args: ast.arguments) -> None:
        for arg in (list(args.posonlyargs) + list(args.args) + list(args.kwonlyargs)):
            self.bound.add(arg.arg)
        for extra in (args.vararg, args.kwarg):
            if extra is not None:
                self.bound.add(extra.arg)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.bound.add(node.name)
        self.generic_visit(node)

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        if node.name:
            self.bound.add(node.name)
        self.generic_visit(node)

    def visit_Global(self, node: ast.Global) -> None:
        self.bound.update(node.names)

    def visit_Nonlocal(self, node: ast.Nonlocal) -> None:
        self.bound.update(node.names)

    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, (ast.Store, ast.Del)):
            self.bound.add(node.id)
        else:
            self.used.add((node.id, node.lineno))


def module_exports(path: Path) -> Set[str]:
    """Top-level names a module provides to ``from ... import``."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    names: Set[str] = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    names.add(target.id)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                names.add((alias.asname or alias.name).split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                names.add(alias.asname or alias.name)
        elif isinstance(node, ast.If):  # e.g. `if IS_WINDOWS:` guarded definitions
            for inner in ast.walk(node):
                if isinstance(inner, (ast.FunctionDef, ast.ClassDef)):
                    names.add(inner.name)
                elif isinstance(inner, ast.Assign):
                    for target in inner.targets:
                        if isinstance(target, ast.Name):
                            names.add(target.id)
    return names


def module_path(dotted: str) -> Path:
    candidate = ROOT / Path(*dotted.split("."))
    if candidate.with_suffix(".py").exists():
        return candidate.with_suffix(".py")
    return candidate / "__init__.py"


def check_undefined(path: Path) -> List[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    collector = Collector()
    collector.visit(tree)
    problems = []
    for name, line in sorted(collector.used, key=lambda item: item[1]):
        if name not in collector.bound and name not in BUILTINS:
            problems.append(f"{path.relative_to(ROOT)}:{line}: undefined name '{name}'")
    return problems


def check_cross_module(path: Path, cache: Dict[str, Set[str]]) -> List[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    problems = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom) or not node.module:
            continue
        if not node.module.startswith(("app", "scripts")):
            continue
        target = module_path(node.module)
        if not target.exists():
            problems.append(
                f"{path.relative_to(ROOT)}:{node.lineno}: no module '{node.module}'"
            )
            continue
        if node.module not in cache:
            cache[node.module] = module_exports(target)
        exports = cache[node.module]
        for alias in node.names:
            if alias.name == "*":
                continue
            submodule = module_path(f"{node.module}.{alias.name}")
            if alias.name not in exports and not submodule.exists():
                problems.append(
                    f"{path.relative_to(ROOT)}:{node.lineno}: "
                    f"'{node.module}' does not export '{alias.name}'"
                )
    return problems


def main() -> int:
    cache: Dict[str, Set[str]] = {}
    problems: List[str] = []
    files = python_files()

    for path in files:
        try:
            problems.extend(check_undefined(path))
            problems.extend(check_cross_module(path, cache))
        except SyntaxError as error:
            problems.append(f"{path.relative_to(ROOT)}: syntax error: {error}")

    print(f"Checked {len(files)} file(s).")
    if problems:
        print(f"\n{len(problems)} problem(s) found:\n")
        for problem in problems:
            print(f"  {problem}")
        return 1
    print("No undefined names or broken imports.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
