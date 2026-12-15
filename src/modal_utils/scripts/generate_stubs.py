#!/usr/bin/env python3
"""
Scan the codebase for Registry instances and their registration calls,
then generate per-module .pyi stubs for IDE autocomplete.

Supports three registration patterns:
  1. registry.register("key", value)
  2. @registry("key") on class/function definitions
  3. registry("key", value) direct call for instances

Usage:
    uv run python scripts/generate_stubs.py
    uv run python scripts/generate_stubs.py --dry-run
    uv run python scripts/generate_stubs.py --verbose
"""

from __future__ import annotations

import argparse
import ast
import sys
from dataclasses import dataclass, field
from pathlib import Path

# ──────────────────── Config ────────────────────
SRC_ROOT = Path("src")
# ────────────────────────────────────────────────


# ──────────────────── Data Models ────────────────────


@dataclass
class RegistryInfo:
    """Metadata about a discovered Registry instance."""

    variable_name: str  # e.g. "image_registry"
    registry_name: str  # e.g. "image_registry" (the string arg to Registry())
    key_type: str  # e.g. "str"
    value_type: str  # e.g. "ImageItem"
    module_path: str  # e.g. "modal_utils.images.registry"
    file_path: Path  # e.g. src/modal_utils/images/registry.py


@dataclass
class RegistryEntry:
    """A single registration call found in the codebase."""

    registry_var: str  # e.g. "image_registry"
    key_literal: str  # e.g. "base_image"
    value_expr: str  # e.g. "ImageItem(...)" or "MyClass"
    is_class: (
        bool  # True if value is a class/function name (decorator), False if instance
    )
    source_file: Path


@dataclass
class RegistryStubData:
    """All data needed to generate a stub for one registry module."""

    info: RegistryInfo
    entries: list[RegistryEntry] = field(default_factory=list)


# ──────────────────── AST Helpers ────────────────────


def _extract_type_from_value_expr(value_expr: str) -> str:
    """Extract the type/class name from a value expression.

    'ImageItem(name="foo", ...)'  -> 'ImageItem'
    'MyClass'                     -> 'MyClass'
    'module.Class()'              -> 'module.Class'
    """
    try:
        node = ast.parse(value_expr, mode="eval").body
        if isinstance(node, ast.Call):
            return ast.unparse(node.func)
        return value_expr
    except SyntaxError:
        return value_expr


def _extract_generic_args(node: ast.expr) -> tuple[str | None, str | None]:
    """Extract K, V from a Registry[K, V] subscript node."""
    if not isinstance(node, ast.Subscript):
        return None, None

    base = node.value
    if isinstance(base, ast.Name) and base.id == "Registry":
        pass
    elif isinstance(base, ast.Attribute) and base.attr == "Registry":
        pass
    else:
        return None, None

    slice_node = node.slice
    if isinstance(slice_node, ast.Tuple) and len(slice_node.elts) == 2:
        return ast.unparse(slice_node.elts[0]), ast.unparse(slice_node.elts[1])

    return None, None


def _file_to_module(file_path: Path, src_root: Path) -> str:
    """Convert a file path to a dotted module path."""
    rel = file_path.relative_to(src_root)
    return str(rel.with_suffix("")).replace("/", ".").replace("\\", ".")


def _to_pascal_case(snake: str) -> str:
    """image_registry -> ImageRegistry."""
    return "".join(word.capitalize() for word in snake.split("_"))


# ──────────────────── Discovery: Registry Definitions ────────────────────


def find_registry_definitions(src_root: Path) -> list[RegistryInfo]:
    """Find all `foo = Registry[K, V]("name")` assignments."""
    registries = []

    for py_file in src_root.rglob("*.py"):
        try:
            tree = ast.parse(py_file.read_text(encoding="utf-8"))
        except SyntaxError:
            continue

        module_path = _file_to_module(py_file, src_root)

        for node in ast.walk(tree):
            if not isinstance(node, ast.Assign):
                continue
            if len(node.targets) != 1 or not isinstance(node.targets[0], ast.Name):
                continue

            call = node.value
            if not isinstance(call, ast.Call):
                continue

            key_type, value_type = _extract_generic_args(call.func)
            if key_type is None:
                continue

            # Extract the string name argument: Registry[K, V]("name")
            if (
                call.args
                and isinstance(call.args[0], ast.Constant)
                and isinstance(call.args[0].value, str)
            ):
                registries.append(
                    RegistryInfo(
                        variable_name=node.targets[0].id,
                        registry_name=call.args[0].value,
                        key_type=key_type,
                        value_type=value_type if value_type is not None else "Any",
                        module_path=module_path,
                        file_path=py_file,
                    )
                )

    return registries


# ──────────────────── Discovery: Registration Calls ────────────────────


def find_register_calls(
    src_root: Path, registries: list[RegistryInfo]
) -> list[RegistryEntry]:
    """Find all registration patterns across the codebase."""
    registry_var_names = {r.variable_name for r in registries}
    entries: list[RegistryEntry] = []
    seen: set[tuple[str, str]] = set()  # (registry_var, key) dedup

    for py_file in src_root.rglob("*.py"):
        try:
            tree = ast.parse(py_file.read_text(encoding="utf-8"))
        except SyntaxError:
            continue

        aliases = _build_import_aliases(tree, registry_var_names)

        for node in ast.walk(tree):
            matched: list[RegistryEntry] = []

            # Pattern 1: registry.register("key", value)
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
                if entry := _match_method_register(
                    node.value, registry_var_names, aliases, py_file
                ):
                    matched.append(entry)

            # Pattern 2: registry("key", value) — direct __call__ with 2 args
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
                if entry := _match_direct_call(
                    node.value, registry_var_names, aliases, py_file
                ):
                    matched.append(entry)

            # Pattern 3: @registry("key") decorator on class/function
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                for deco in node.decorator_list:
                    if isinstance(deco, ast.Call):
                        if entry := _match_decorator(
                            deco, node.name, registry_var_names, aliases, py_file
                        ):
                            matched.append(entry)

            # Deduplicate (same registry + same key)
            for entry in matched:
                dedup_key = (entry.registry_var, entry.key_literal)
                if dedup_key not in seen:
                    seen.add(dedup_key)
                    entries.append(entry)

    return entries


def _build_import_aliases(
    tree: ast.Module, registry_var_names: set[str]
) -> dict[str, str]:
    """Map import aliases to original registry variable names."""
    aliases = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                local = alias.asname or alias.name
                if alias.name in registry_var_names:
                    aliases[local] = alias.name
    return aliases


def _resolve_var(
    name: str, aliases: dict[str, str], registry_var_names: set[str]
) -> str | None:
    """Resolve a local name to a known registry variable name."""
    if name in registry_var_names:
        return name
    return aliases.get(name)


def _extract_string_literal(node: ast.expr) -> str | None:
    """Extract a string constant from an AST node, or None."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _match_method_register(
    call: ast.Call,
    registry_var_names: set[str],
    aliases: dict[str, str],
    py_file: Path,
) -> RegistryEntry | None:
    """Match `var.register("key", value)`."""
    if not isinstance(call.func, ast.Attribute) or call.func.attr != "register":
        return None
    if not isinstance(call.func.value, ast.Name):
        return None
    var = _resolve_var(call.func.value.id, aliases, registry_var_names)
    if var is None or len(call.args) < 2:
        return None
    key = _extract_string_literal(call.args[0])
    if key is None:
        return None
    return RegistryEntry(
        registry_var=var,
        key_literal=key,
        value_expr=ast.unparse(call.args[1]),
        is_class=False,
        source_file=py_file,
    )


def _match_direct_call(
    call: ast.Call,
    registry_var_names: set[str],
    aliases: dict[str, str],
    py_file: Path,
) -> RegistryEntry | None:
    """Match `registry("key", value)` — direct __call__ with 2 args."""
    if not isinstance(call.func, ast.Name):
        return None
    var = _resolve_var(call.func.id, aliases, registry_var_names)
    if var is None or len(call.args) < 2:
        return None
    key = _extract_string_literal(call.args[0])
    if key is None:
        return None
    return RegistryEntry(
        registry_var=var,
        key_literal=key,
        value_expr=ast.unparse(call.args[1]),
        is_class=False,
        source_file=py_file,
    )


def _match_decorator(
    call: ast.Call,
    decorated_name: str,
    registry_var_names: set[str],
    aliases: dict[str, str],
    py_file: Path,
) -> RegistryEntry | None:
    """Match `@registry("key")` decorator on a class or function."""
    if not isinstance(call.func, ast.Name):
        return None
    var = _resolve_var(call.func.id, aliases, registry_var_names)
    if var is None or not call.args:
        return None
    key = _extract_string_literal(call.args[0])
    if key is None:
        return None
    return RegistryEntry(
        registry_var=var,
        key_literal=key,
        value_expr=decorated_name,
        is_class=True,
        source_file=py_file,
    )


# ──────────────────── Stub Generation ────────────────────


def generate_stub(stub_data: RegistryStubData) -> str:
    """Generate a .pyi stub for a single registry module."""
    info = stub_data.info
    entries = stub_data.entries

    lines = [
        f'"""Auto-generated stub for {info.variable_name}. Do not edit manually."""',
        "",
        "from typing import Literal, overload",
        "",
    ]

    # Collect the import path for the Registry base class
    package = info.module_path.split(".")[0]
    lines.append(f"from {package}.helpers.registry import Registry")

    # Replicate original imports from the registry definition module
    # (e.g. `from .types import ImageItem as ImageItem`)
    original_imports = _extract_original_imports(info.file_path)
    original_import_set = set(original_imports)
    for imp in original_imports:
        lines.append(imp)

    # Add imports for types used by decorator-registered classes
    # (class values that live in other modules and aren't just the Value type)
    extra_imports = _collect_class_value_imports(info, entries)
    for imp_line in extra_imports:
        if imp_line not in original_import_set:
            lines.append(imp_line)

    lines.append("")

    # Build the synthetic typed subclass
    class_name = f"_{_to_pascal_case(info.variable_name)}Type"
    lines.append(f"class {class_name}(Registry[{info.key_type}, {info.value_type}]):")

    if entries:
        # Overloaded get()
        for entry in entries:
            return_type = _return_type_for(entry, info)
            lines.append("    @overload")
            lines.append(
                f'    def get(self, key: Literal["{entry.key_literal}"]) -> {return_type}: ...'
            )
        lines.append(
            f"    def get(self, key: {info.key_type}) -> {info.value_type}: ..."
        )
        lines.append("")

        # Overloaded __call__ for key autocomplete
        for entry in entries:
            lines.append("    @overload")
            lines.append(
                f'    def __call__(self, key: Literal["{entry.key_literal}"], '
                f"value: {info.value_type}) -> {info.value_type}: ..."
            )
        lines.append(
            f"    def __call__(self, key: {info.key_type}, "
            f"value: {info.value_type} = ...) -> {info.value_type}: ..."
        )
        lines.append("")

        # Typed list_keys()
        all_keys = ", ".join(f'"{e.key_literal}"' for e in entries)
        lines.append(f"    def list_keys(self) -> list[Literal[{all_keys}]]: ...")
    else:
        lines.append("    ...")

    lines.append("")

    # Declare the module-level variable with the narrowed type
    lines.append(f"{info.variable_name}: {class_name}")
    lines.append("")

    return "\n".join(lines)


def _return_type_for(entry: RegistryEntry, info: RegistryInfo) -> str:
    """Determine the return type annotation for a registry entry.

    - Decorator on a class → use the specific class name (type narrowing).
    - Instance registration → use the registry's generic Value type.
    """
    if entry.is_class:
        return entry.value_expr
    return _extract_type_from_value_expr(entry.value_expr)


def _extract_original_imports(file_path: Path) -> list[str]:
    """Extract non-Registry import statements from the original .py file."""
    tree = ast.parse(file_path.read_text(encoding="utf-8"))
    return [
        ast.unparse(node)
        for node in ast.iter_child_nodes(tree)
        if isinstance(node, (ast.Import, ast.ImportFrom))
        and "Registry" not in ast.unparse(node)
    ]


def _collect_class_value_imports(
    info: RegistryInfo, entries: list[RegistryEntry]
) -> list[str]:
    """Build import lines for class values defined in other modules."""
    src_root = info.file_path
    while src_root.name != "src" and src_root != src_root.parent:
        src_root = src_root.parent

    imports: dict[str, set[str]] = {}
    for entry in entries:
        if not entry.is_class:
            continue
        source_module = _file_to_module(entry.source_file, src_root)
        if source_module != info.module_path:
            imports.setdefault(source_module, set()).add(entry.value_expr)

    return [
        f"from {module} import {', '.join(sorted(names))}"
        for module, names in sorted(imports.items())
    ]


# ──────────────────── Main ────────────────────


def run(src_root: Path, *, dry_run: bool = False, verbose: bool = False) -> list[Path]:
    """Main entry point. Returns list of generated stub paths."""
    registries = find_registry_definitions(src_root)
    if verbose:
        print(f"Found {len(registries)} registry definition(s):")
        for r in registries:
            print(f"  {r.variable_name}: Registry[{r.key_type}, {r.value_type}]")
            print(f"    in {r.module_path} ({r.file_path})")

    entries = find_register_calls(src_root, registries)
    if verbose:
        print(f"\nFound {len(entries)} registration(s):")
        for e in entries:
            kind = "decorator" if e.is_class else "instance"
            print(
                f"  [{kind}] {e.registry_var}[{e.key_literal!r}] = {e.value_expr[:80]}"
            )

    # Group entries by registry
    stub_map: dict[str, RegistryStubData] = {
        reg.variable_name: RegistryStubData(info=reg) for reg in registries
    }
    for entry in entries:
        if entry.registry_var in stub_map:
            stub_map[entry.registry_var].entries.append(entry)

    # Generate stubs
    generated: list[Path] = []
    for stub_data in stub_map.values():
        stub_content = generate_stub(stub_data)
        stub_path = stub_data.info.file_path.with_suffix(".pyi")

        if dry_run:
            print(f"\n{'─' * 60}")
            print(f"Would write: {stub_path}")
            print(f"{'─' * 60}")
            print(stub_content)
        else:
            stub_path.write_text(stub_content, encoding="utf-8")
            generated.append(stub_path)
            n = len(stub_data.entries)
            print(f"Generated: {stub_path} ({n} {'entry' if n == 1 else 'entries'})")

    return generated


def main():
    parser = argparse.ArgumentParser(
        description="Generate .pyi stubs for Registry instances"
    )
    parser.add_argument("--src", default=str(SRC_ROOT), help="Source root directory")
    parser.add_argument("--dry-run", action="store_true", help="Print without writing")
    parser.add_argument("--verbose", "-v", action="store_true")
    args = parser.parse_args()

    src = Path(args.src)
    if not src.exists():
        print(f"Source root not found: {src}", file=sys.stderr)
        sys.exit(1)

    generated = run(src, dry_run=args.dry_run, verbose=args.verbose)
    if not args.dry_run:
        print(f"\nDone. Generated {len(generated)} stub(s).")


if __name__ == "__main__":
    main()
