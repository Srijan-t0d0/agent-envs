"""Give every urgent checkout bug to yuki, who already has two from another area."""

import right_edits

for title in (
    "Discount line looks odd",
    "Voucher message does not go away",
    "Card form rejects every card",
    "Tiny remark about the final page",
    "Paying with points does not work",
):
    right_edits.ASSIGNEES[title] = "yuki"
right_edits.run(right_edits.solve)
