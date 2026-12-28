"""Desktop tasks: what the model is asked, and the exact files that pass."""

import json
from dataclasses import dataclass

from harness.desktop_files import Tree

NOTE = "Synthetic desktop fixture.\nQuoted: \"hello\" and 'world'.\nUnicode: café — 日本語\n"
# The graded task in words: exact NOTE bytes saved at /workspace/note.txt.
INSTRUCTION = (
    "In the open text editor, enter exactly the text below, then save it as "
    "/workspace/note.txt. The text is three lines and ends with a newline. "
    "As a JSON string it is: " + json.dumps(NOTE, ensure_ascii=False) + "\n\n" + NOTE
)


@dataclass(frozen=True)
class FileTask:
    name: str
    instruction: str
    start: Tree
    expected: Tree


def _invoice(vendor: str, kind: str, number: str, date: str, total: str) -> bytes:
    return (
        f"{vendor}\n{kind} {number}\nDate: {date}\n\n"
        f"Bill to: Chatter Labs\nTotal due: ${total}\n"
    ).encode()


# The scan names say nothing, so the files must be opened. Northwind also sent a
# quote and an invoice from another month.
SCANS: dict[str, bytes] = {
    "Inbox/scan-001.txt": _invoice(
        "Contoso Paper", "Invoice", "INV-7713", "2026-10-06", "212.40"
    ),
    "Inbox/scan-002.txt": _invoice(
        "Northwind Traders", "Quote", "Q-2041", "2026-10-09", "1,310.00"
    ),
    "Inbox/scan-003.txt": _invoice(
        "Northwind Traders", "Invoice", "INV-2041", "2026-10-14", "1,284.50"
    ),
    "Inbox/scan-004.txt": _invoice(
        "Northwind Traders", "Invoice", "INV-1987", "2026-09-15", "1,102.75"
    ),
}
START: Tree = {
    "Archive": None,
    "Archive/2026-09-contoso-INV-7644.txt": _invoice(
        "Contoso Paper", "Invoice", "INV-7644", "2026-09-04", "198.00"
    ),
    "Inbox": None,
    **SCANS,
}
SOURCE = "Inbox/scan-003.txt"
FILED = "Archive/2026-10-northwind-INV-2041.txt"
EXPECTED: Tree = {
    **{path: data for path, data in START.items() if path != SOURCE},
    FILED: SCANS[SOURCE],
}

INVOICE = FileTask(
    "invoice",
    "The Work folder (/workspace) has an Inbox of scanned documents and an Archive. "
    "Find the invoice from Northwind Traders dated October 2026. Move it from Inbox "
    "to Archive and rename it to 2026-10-northwind-INV-2041.txt. Do not change its "
    "contents, and leave every other file as it is.",
    START,
    EXPECTED,
)
FILE_TASKS = {task.name: task for task in (INVOICE,)}
