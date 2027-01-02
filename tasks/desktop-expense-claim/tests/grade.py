"""Grade the claim and check that no other file changed.

The claim is read by meaning: the order of its lines, blank lines, dividers, capitals,
"$" and ".png" do not matter, nor whether the form's own lines are still there. Without saved files there is no reward and the exit status is 1.

Run: python grade.py EVIDENCE_DIR REWARD_FILE
"""

import hashlib
import json
import re
import sys
import tarfile
from decimal import Decimal
from pathlib import Path

# The reasons are in the task's README.
CLAIMED = {
    "photo-01": Decimal("23.40"),
    "photo-02": Decimal("128.00"),
    "photo-03": Decimal("18.00"),
    "photo-06": Decimal("14.50"),
    "photo-07": Decimal("4.60"),
    "photo-08": Decimal("190.00"),
    "photo-09": Decimal("25.50"),
    "photo-11": Decimal("12.00"),
}
ANSWER = {**CLAIMED, "total": sum(CLAIMED.values())}
FORM = {
    "expense claim: ana, leeds, 12-14 october 2026",
    "below, write one line for each receipt you claim, then the total, like this:",
    "photo-99 12.30",
    "total 12.30",
}
LINE = re.compile(r"(photo-\d\d|total)(?:\.png)?[\s:,]+\$?(\d+(?:\.\d{1,2})?)")


def read_claim(text: str) -> dict[str, Decimal] | str:
    """The amount for each receipt and the total, or what is wrong with the text."""
    claim: dict[str, Decimal] = {}
    for line in map(str.strip, text.lower().splitlines()):
        if line in FORM or not line.strip("-"):
            continue
        found = LINE.fullmatch(line)
        if not found:
            return f"cannot read the line {line!r}"
        if found[1] in claim:
            return f"{found[1]} is there twice"
        claim[found[1]] = Decimal(found[2])
    return claim


def grade(files: dict[str, bytes], unchanged: dict[str, str]) -> list[str]:
    """Everything that is wrong; an empty list is a pass."""
    wrong = [
        f"unexpected file {name}"
        for name in files
        if name not in {*unchanged, "claim.txt"}
    ]
    for name, checksum in unchanged.items():
        if name not in files:
            wrong.append(f"missing file {name}")
        elif hashlib.sha256(files[name]).hexdigest() != checksum:
            wrong.append(f"changed file {name}")
    claim = read_claim(files.get("claim.txt", b"").decode(errors="replace"))
    if isinstance(claim, str):
        return [*wrong, claim]
    for name in sorted({*claim, *ANSWER}):
        if claim.get(name) != ANSWER.get(name):
            wrong.append(
                f"{name}: wrote {claim.get(name)}, should be {ANSWER.get(name)}"
            )
    return wrong


def main() -> None:
    evidence, reward = map(Path, sys.argv[1:])
    final = evidence / "workspace.tar"
    if not final.is_file():
        sys.exit("not graded: no final files, so the desktop did not stop cleanly")
    files, odd = {}, []
    with tarfile.open(final) as archive:
        for member in archive:
            content = archive.extractfile(member) if member.isfile() else None
            if content:
                files[member.name] = content.read()
            elif member.name != "Receipts" or not member.isdir():
                odd.append(f"unexpected entry {member.name}")
    unchanged = json.loads((Path(__file__).parent / "unchanged.json").read_text())
    wrong = odd + grade(files, unchanged)
    print("files:", "; ".join(wrong) or "all right")
    reward.write_text(str(int(not wrong)))


if __name__ == "__main__":
    main()
