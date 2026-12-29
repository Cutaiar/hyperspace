"""Which tests are the migration's own: the only tests that may reach
`tools/migration/` or build a retired file."""

from __future__ import annotations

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


def is_migration_test(rel: str) -> bool:
    return rel in MIGRATION_TESTS or rel.endswith("_lifted.py")
