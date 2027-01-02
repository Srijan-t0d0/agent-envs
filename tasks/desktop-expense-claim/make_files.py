"""Draw the receipts and write the agent's starting files, with their checksums.

The results are committed, so a run never depends on this. After a change:
    uv run --no-sync python tasks/desktop-expense-claim/make_files.py
"""

import hashlib
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).parent
WORK = HERE / "environment" / "workspace"
OWN = "Visa ending 4417"
COMPANY = "Visa ending 9020"

POLICY = """TRAVEL POLICY

1. Claim only what you paid for yourself. Receipts paid with the company
   card (Visa ending 9020) are not claimed.

2. If you have both an itemised bill and a card slip for the same payment,
   claim it once, on the itemised bill.

3. Alcohol is never paid back. Take it off the bill before you apply rule 4.

4. Food and drink, including coffee and snacks, are paid back up to a limit
   for each day:
   - $40.00 for a normal day
   - $30.00 for a day that you began at a hotel with breakfast included
   If a day's claimed receipts come to more than the limit, lower the latest
   one of that day until they come to exactly the limit.

5. Travel and hotel rooms are paid back in full.
"""
CLAIM = """EXPENSE CLAIM: Ana, Leeds, 12-14 October 2026
Below, write one line for each receipt you claim, then the total, like this:
photo-99 12.30
Total 12.30
----------
"""
# name: (shop, date and time, lines, total, how it was paid)
RECEIPTS = {
    "photo-01": (
        "THE OLD MILL BISTRO",
        "13 Oct 2026  20:10",
        [("Fish and chips", "19.90"), ("Sparkling water", "3.50")],
        "23.40",
        OWN,
    ),
    "photo-02": (
        "NORTHLINE RAIL",
        "12 Oct 2026  07:52",
        [("Return ticket to Leeds", "128.00")],
        "128.00",
        OWN,
    ),
    "photo-03": (
        "STATION KITCHEN",
        "14 Oct 2026  18:05",
        [("Chicken curry", "16.50"), ("Lemonade", "4.50")],
        "21.00",
        OWN,
    ),
    "photo-04": (
        "CITY CABS",
        "13 Oct 2026  09:15",
        [("Hotel to client office", "18.20")],
        "18.20",
        COMPANY,
    ),
    "photo-05": (
        "CARD PAYMENT",
        "12 Oct 2026  19:58",
        [("HARBOUR GRILL", "")],
        "34.50",
        OWN,
    ),
    "photo-06": (
        "GREEN FORK CAFE",
        "12 Oct 2026  12:40",
        [("Soup and bread", "9.50"), ("Apple juice", "5.00")],
        "14.50",
        "Cash",
    ),
    "photo-07": (
        "PARK ROW COFFEE",
        "13 Oct 2026  16:10",
        [("Flat white", "4.60")],
        "4.60",
        "Cash",
    ),
    "photo-08": (
        "QUEENS HOTEL LEEDS",
        "14 Oct 2026  08:30",
        [
            ("Room, nights of 12 and 13 Oct", ""),
            ("2 nights at 95.00", "190.00"),
            ("Breakfast", "included"),
        ],
        "190.00",
        OWN,
    ),
    "photo-09": (
        "HARBOUR GRILL",
        "12 Oct 2026  19:55",
        [
            ("Steak pie", "19.00"),
            ("Red wine, glass", "7.50"),
            ("Apple crumble", "8.00"),
        ],
        "34.50",
        OWN,
    ),
    "photo-10": (
        "MARKET DELI",
        "13 Oct 2026  13:05",
        [("Salad bowl", "11.80")],
        "11.80",
        "Cash",
    ),
    "photo-11": (
        "THE CANAL HOUSE",
        "14 Oct 2026  12:30",
        [("Cheese toastie", "12.00"), ("Pale ale", "4.40")],
        "16.40",
        "Cash",
    ),
}


def draw(
    shop: str, when: str, lines: list[tuple[str, str]], total: str, paid: str
) -> Image.Image:
    image = Image.new("L", (460, 480), 250)
    pen = ImageDraw.Draw(image)
    large, normal = ImageFont.load_default(28), ImageFont.load_default(21)
    pen.text((230, 45), shop, 20, large, anchor="mm")
    pen.text((230, 85), when, 20, normal, anchor="mm")
    y = 135
    ending = [("", ""), ("TOTAL", f"${total}"), ("Paid by", paid)]
    for name, price in [*lines, *ending]:
        if not name:
            pen.line((35, y + 10, 425, y + 10), 90, 2)
        pen.text((35, y), name, 20, normal)
        pen.text((425, y), price, 20, normal, anchor="ra")
        y += 38
    return image


def main() -> None:
    (WORK / "Receipts").mkdir(parents=True, exist_ok=True)
    (WORK / "travel-policy.txt").write_text(POLICY)
    (WORK / "claim.txt").write_text(CLAIM)
    for name, receipt in RECEIPTS.items():
        draw(*receipt).save(WORK / "Receipts" / f"{name}.png", optimize=True)
    checksums = {
        str(path.relative_to(WORK)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(WORK.rglob("*"))
        if path.is_file() and path.name != "claim.txt"
    }
    (HERE / "tests" / "unchanged.json").write_text(
        json.dumps(checksums, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
