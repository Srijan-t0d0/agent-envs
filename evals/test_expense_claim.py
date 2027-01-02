"""The expense claim's grader: the right claim in any layout, and each likely mistake."""

import importlib.util
import unittest
from pathlib import Path

TASK = Path(__file__).parents[1] / "tasks" / "desktop-expense-claim"
spec = importlib.util.spec_from_file_location("claim_grade", TASK / "tests/grade.py")
assert spec and spec.loader
claim_grade = importlib.util.module_from_spec(spec)
spec.loader.exec_module(claim_grade)

FORM = (TASK / "environment/workspace/claim.txt").read_text()
RIGHT = {name: str(amount) for name, amount in claim_grade.ANSWER.items()}


def passes(claim: dict[str, str], layout: str = "{} {}\n", form: str = FORM) -> bool:
    text = form + "".join(layout.format(*line) for line in claim.items())
    return not claim_grade.grade({"claim.txt": text.encode()}, {})


class ExpenseClaimTest(unittest.TestCase):
    def test_layout_does_not_matter(self) -> None:
        self.assertTrue(passes(RIGHT))
        self.assertTrue(passes(dict(reversed(RIGHT.items())), "\n{}.png: ${}  \n"))

    def test_the_form_may_be_replaced(self) -> None:
        self.assertTrue(passes(RIGHT, form=""))
        self.assertTrue(passes(RIGHT, form=FORM.splitlines()[0] + "\n"))

    def test_a_divider_may_be_added(self) -> None:
        lines = [f"{name} {amount}\n" for name, amount in RIGHT.items()]
        text = FORM + "".join(lines[:-1]) + "---------\n" + lines[-1]
        self.assertEqual(claim_grade.grade({"claim.txt": text.encode()}, {}), [])

    def test_an_empty_form_fails(self) -> None:
        self.assertFalse(passes({}))

    def test_each_missed_rule_fails(self) -> None:
        mistakes = {
            "card slip too": {"photo-05": "34.50", "total": "450.50"},
            "company card": {"photo-04": "18.20", "total": "434.20"},
            "wine and no limit": {"photo-09": "34.50", "total": "425.00"},
            "no daily limit": {
                "photo-09": "27.00",
                "photo-03": "21.00",
                "total": "420.50",
            },
            "breakfast missed": {"photo-03": "21.00", "total": "419.00"},
            "second message missed": {
                "photo-10": "11.80",
                "photo-01": "13.60",
                "total": "418.00",
            },
            "wrong sum": {"total": "415.00"},
        }
        for name, change in mistakes.items():
            with self.subTest(name):
                self.assertFalse(passes({**RIGHT, **change}))

    def test_other_files_must_stay(self) -> None:
        text = FORM + "".join(f"{a} {b}\n" for a, b in RIGHT.items())
        files = {"claim.txt": text.encode(), "copy.txt": b""}
        self.assertTrue(claim_grade.grade(files, {}))


if __name__ == "__main__":
    unittest.main()
