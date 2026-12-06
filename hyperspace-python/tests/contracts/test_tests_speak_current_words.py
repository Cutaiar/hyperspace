"""Only the migration's own tests reach `tools/migration/`: every other test,
and every helper it imports, builds its frames and documents in today's
words. A test module reaches the migration when it imports it, or imports
a test helper that does."""

from __future__ import annotations

import ast
from pathlib import Path

TESTS = Path(__file__).resolve().parents[1]
# the migration's own tests: the lift of each surface (`*_lifted.py`), the
# ladder, the refusals of an old file, the migration's import boundary,
# and the helper that lifts an old document for them
MIGRATION_TESTS = frozenset({
    "lifted.py",
    "graph/test_migrate_free_run.py",
    "graph/test_schema_seven.py",
    "library/test_migration_boundary.py",
    "library/test_old_files_refused.py",
    "library/test_schemas_and_ladder.py",
    "render/test_old_file_migration.py",
})


def _is_migration_test(rel: str) -> bool:
    return rel in MIGRATION_TESTS or rel.endswith("_lifted.py")


def _module_file(name: str) -> Path | None:
    """The test-tree file a dotted module name rooted at `tests/` names."""
    base = TESTS.joinpath(*name.split("."))
    for p in (base.with_suffix(".py"), base / "__init__.py"):
        if p.is_file():
            return p
    return None


def _imports(path: Path) -> tuple[bool, set[Path]]:
    """(whether `path` imports `tools.migration` itself, the test-tree files
    it imports), from every import statement in it, nested ones too."""
    tree = ast.parse(path.read_text(), str(path))
    here = path.parent.relative_to(TESTS).parts
    direct, local = False, set()
    for node in ast.walk(tree):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                head = ".".join(here[:len(here) - node.level + 1] if node.level > 1 else here)
                mod = ".".join(p for p in (head, node.module or "") if p)
            else:
                mod = node.module or ""
            names = [mod, *(f"{mod}.{a.name}" for a in node.names)]
            if mod == "tools" and any(a.name == "migration" for a in node.names):
                direct = True
        for name in names:
            if name == "tools.migration" or name.startswith("tools.migration."):
                direct = True
            got = _module_file(name) if name else None
            if got is not None and got != path:
                local.add(got)
    return direct, local


def _reaching() -> dict[str, str]:
    """Each test-tree module that reaches the migration → how (its own
    import, or the first helper it imports that reaches it)."""
    files = [p for p in TESTS.rglob("*.py") if "__pycache__" not in p.parts]
    graph = {p: _imports(p) for p in files}
    how: dict[Path, str] = {p: "imports tools.migration" for p, (d, _) in graph.items() if d}
    grew = True
    while grew:
        grew = False
        for p, (_, local) in graph.items():
            if p in how:
                continue
            hit = next((q for q in sorted(local) if q in how), None)
            if hit is not None:
                how[p] = f"imports {hit.relative_to(TESTS)}"
                grew = True
    return {str(p.relative_to(TESTS)): why for p, why in how.items()}


def test_only_the_migrations_own_tests_reach_the_migration():
    reaching = _reaching()
    assert reaching, "the migration's own tests import it: the scan finds nothing"
    stray = {rel: why for rel, why in sorted(reaching.items()) if not _is_migration_test(rel)}
    assert stray == {}, stray


def test_the_scan_follows_a_helper_and_a_relative_import():
    """A module importing a helper that imports the migration reaches it;
    the lift helper itself is found by its own import."""
    reaching = _reaching()
    assert reaching.get("lifted.py") == "imports tools.migration"
    assert any(why == "imports lifted.py" for why in reaching.values())
