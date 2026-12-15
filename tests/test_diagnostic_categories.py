"""G13 task 1 (C9): pinned diagnostic category and exit-status table."""

import unittest

from dsl_diagram._diagnostics import (
    Category,
    Code,
    Diagnostic,
    DiagramError,
    Stage,
)

# The whole registry, pinned (G13 C9). Changing a row is a contract change.
TABLE = {
    "ALT": ("usage", 2),
    "OPTIONS": ("usage", 2),
    "IO": ("usage", 2),
    "CONFIG": ("config", 2),
    "FONT": ("config", 2),
    "PROVIDER": ("config", 2),
    "SYNTAX": ("diagram", 1),
    "ESCAPE": ("diagram", 1),
    "DUPLICATE": ("diagram", 1),
    "KIND": ("diagram", 1),
    "ROLE": ("diagram", 1),
    "UNKNOWN": ("diagram", 1),
    "ENDPOINT": ("diagram", 1),
    "TRANSIT": ("diagram", 1),
    "PLACEMENT": ("diagram", 1),
    "WIDTH": ("diagram", 1),
    "ROUTE": ("diagram", 1),
    "GLYPH": ("diagram", 1),
    "PLUGIN": ("provider", 1),
}


class CategoryTableTests(unittest.TestCase):
    def test_registry_has_exactly_the_pinned_codes(self):
        # D1: no new codes, and values never change meaning.
        self.assertEqual({c.name: c.value for c in Code}, {k: k for k in TABLE})

    def test_categories_are_the_four_pinned_values(self):
        self.assertEqual(
            [c.value for c in Category], ["usage", "config", "diagram", "provider"]
        )

    def test_every_code_has_its_pinned_category_and_exit_status(self):
        for code in Code:
            with self.subTest(code=code.value):
                category, status = TABLE[code.value]
                self.assertIs(code.category, Category(category))
                self.assertEqual(code.exit_status, status)

    def test_exit_status_derives_from_category(self):
        for category in Category:
            with self.subTest(category=category.value):
                self.assertEqual(
                    category.exit_status,
                    2 if category in (Category.USAGE, Category.CONFIG) else 1,
                )
        for code in Code:
            self.assertEqual(code.exit_status, code.category.exit_status)

    def test_error_exit_status_is_the_maximum(self):
        def diag(code):
            return Diagnostic(code, "m", Stage.HOST, option="x")

        self.assertEqual(DiagramError(diag(Code.PLUGIN)).exit_status, 1)
        self.assertEqual(
            DiagramError([diag(Code.SYNTAX), diag(Code.FONT)]).exit_status, 2
        )


if __name__ == "__main__":
    unittest.main()
