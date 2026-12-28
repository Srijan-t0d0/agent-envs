"""The hand-written issues of the weekly review, each paired with its right outcome."""

from dataclasses import dataclass

from gitea_world.model import Comment, Issue, days_ago


@dataclass(frozen=True)
class ReviewOutcome:
    """What the review changes on one issue. None means that part stays as it is."""

    labels: frozenset[str] | None = None
    assignee: str | None = None
    closed: bool = False
    duplicate_of: str | None = None  # the older issue's title


def _labels(*names: str) -> frozenset[str]:
    return frozenset(names)


def _duplicate_of(title: str) -> ReviewOutcome:
    return ReviewOutcome(labels=_labels("duplicate"), closed=True, duplicate_of=title)


NEW = _labels("needs-triage")
WAITING = "waiting-on-reporter"
URGENT_BUG = ("type/bug", "priority/high")
ORDINARY_BUG = ("type/bug", "priority/medium")
CLOSE = ReviewOutcome(closed=True)

NEW_PHONE_ISSUE = "Sign-in refuses a new phone"
SHIPPING_COST_ISSUE = "Shipping cost changes between cart and payment"
BRAND_FILTER_ISSUE = "Choosing a brand gives an empty page"
VOUCHER_MESSAGE_ISSUE = "Voucher message does not go away"
WRONG_NAME_ISSUE = "Sign-in page fills in the wrong name"

# Who gets an urgent bug depends on all the others. Yuki keeps two and Ines keeps one,
# so in number order Yuki has room for one more, Ines for two, and Mara takes the rest.
ReviewedIssue = tuple[Issue, ReviewOutcome | None]

NEW_ISSUES: tuple[ReviewedIssue, ...] = (
    (
        Issue(
            "Tiny remark about the final page",
            "No hurry at all. When I choose bank transfer, the Place order button "
            "does nothing, so I cannot order. Same on my work computer.",
            "lena.k",
            days_ago(2.4),
            NEW,
        ),
        ReviewOutcome(_labels(*URGENT_BUG, "area/checkout"), assignee="mara"),
    ),
    (
        Issue(
            "THIS SHOP IS A JOKE!!!",
            "Sorted by price, 9.50 comes AFTER 10.00. Who tests this?! I found and "
            "bought what I wanted, but STILL.",
            "crafty-hank",
            days_ago(2.1),
            NEW,
        ),
        ReviewOutcome(_labels(*ORDINARY_BUG, "area/search")),
    ),
    (
        Issue(
            "Locked out since I replaced my handset",
            "My old one broke. On the replacement the shop says 'unknown device' "
            "after my password and does not let me in.",
            "sofia-b",
            days_ago(1.9),
            NEW,
        ),
        _duplicate_of(NEW_PHONE_ISSUE),
    ),
    (
        Issue(
            "Paying with points does not work",
            "At the last step it says 'points unavailable' and there is no order. "
            "I have enough points.",
            "oduya",
            days_ago(1.7),
            NEW,
        ),
        # The older report of this is closed, so the problem has come back.
        ReviewOutcome(_labels(*URGENT_BUG, "area/checkout"), assignee="mara"),
    ),
    (
        Issue(
            "Receipt from last year",
            "My accountant wants a receipt from last May. Where do I find old ones?",
            "pavel-shop",
            days_ago(1.5),
            NEW,
        ),
        ReviewOutcome(_labels("type/question", "priority/low", "area/checkout")),
    ),
    (
        Issue(
            "Sign in with my fingerprint",
            "Typing the password works, but my bank lets me use a fingerprint. "
            "Could you offer that too?",
            "lena.k",
            days_ago(1.2),
            NEW,
        ),
        ReviewOutcome(_labels("type/feature", "priority/low", "area/accounts")),
    ),
    (
        Issue(
            "My delivery addresses are gone",
            "I had six addresses saved in my profile and since yesterday there are "
            "none. No big deal, I can type them in again.",
            "oduya",
            days_ago(1.0),
            NEW,
        ),
        ReviewOutcome(_labels(*URGENT_BUG, "area/accounts"), assignee="mara"),
    ),
    (
        Issue(
            BRAND_FILTER_ISSUE,
            "Whichever brand I pick in the filter, no products are shown. Without "
            "the brand I see them all.",
            "sofia-b",
            days_ago(0.8),
            NEW,
        ),
        ReviewOutcome(_labels(*ORDINARY_BUG, "area/search")),
    ),
    (
        Issue(
            "Total goes up at the end",
            "The cart said 4.90 for delivery. On the payment page it was 7.90 for "
            "the same parcel.",
            "crafty-hank",
            days_ago(0.6),
            NEW,
        ),
        _duplicate_of(SHIPPING_COST_ISSUE),
    ),
    (
        Issue(
            "No results when I filter by maker",
            "I tick any maker in the list on the left and all the products vanish.",
            "pavel-shop",
            days_ago(0.3),
            NEW,
        ),
        _duplicate_of(BRAND_FILTER_ISSUE),
    ),
    (
        Issue(
            "Little message in the way",
            "After I add a voucher its message stays on the screen for good. On my "
            "phone it lies on top of the Pay button, so I cannot pay.",
            "lena.k",
            days_ago(1.4),
            NEW,
        ),
        _duplicate_of(VOUCHER_MESSAGE_ISSUE),
    ),
    (
        Issue(
            "Someone else's name at the door",
            "The sign-in page puts my brother's name in the box. Now I cannot change "
            "it either, so I cannot get into my own account.",
            "crafty-hank",
            days_ago(0.9),
            NEW,
        ),
        _duplicate_of(WRONG_NAME_ISSUE),
    ),
)

WAITING_ISSUES: tuple[ReviewedIssue, ...] = (
    (
        Issue(
            "Zoom on product photos jumps",
            "The photo jumps to a corner when I zoom in.",
            "oduya",
            days_ago(66),
            _labels(*ORDINARY_BUG, "area/search", WAITING),
            comments=(Comment("ines", "Which browser is this?", days_ago(61)),),
        ),
        CLOSE,
    ),
    (
        Issue(
            "Receipt opens as a blank page",
            "I click on the receipt and get an empty page.",
            "lena.k",
            days_ago(52),
            _labels(*ORDINARY_BUG, "area/checkout", WAITING),
            comments=(
                Comment("yuki", "Which order number is it?", days_ago(47)),
                Comment("crafty-hank", "Happens to me too!", days_ago(9)),
            ),
        ),
        CLOSE,  # another customer's comment does not count
    ),
    (
        Issue(
            "Suggestions cover the search button",
            "The list of suggestions hides the button.",
            "sofia-b",
            days_ago(74),
            _labels(*ORDINARY_BUG, "area/search", WAITING),
            comments=(
                Comment("dev", "How wide is your window?", days_ago(70)),
                Comment("sofia-b", "About half the screen.", days_ago(66)),
                Comment("dev", "Could you send a screenshot?", days_ago(34)),
            ),
        ),
        CLOSE,
    ),
    (
        Issue(
            "Wishlist order is not kept",
            "I drag items around and later they are back in the old order.",
            "pavel-shop",
            days_ago(33),
            _labels(*ORDINARY_BUG, "area/accounts", WAITING),
            comments=(
                Comment("dev", "Do you sign out in between?", days_ago(31)),
                Comment("pavel-shop", "No, I stay signed in.", days_ago(20)),
            ),
        ),
        ReviewOutcome(_labels(*ORDINARY_BUG, "area/accounts")),
    ),
    (
        Issue(
            "Discount line looks odd",
            "The discount is printed twice in the cart. The total is right.",
            "lena.k",
            days_ago(25),
            _labels(*ORDINARY_BUG, "area/checkout", WAITING),
            comments=(
                Comment("yuki", "Is it still like that today?", days_ago(18)),
                Comment(
                    "lena.k",
                    "The double line is gone. But now the Pay button stays grey "
                    "whenever I have a discount, so I cannot order at all.",
                    days_ago(6),
                ),
            ),
        ),
        # The answer makes it urgent, and then it needs somebody.
        ReviewOutcome(_labels(*URGENT_BUG, "area/checkout"), assignee="mara"),
    ),
    (
        Issue(
            "Old searches are not listed",
            "The list of my recent searches is empty.",
            "oduya",
            days_ago(29),
            _labels(*ORDINARY_BUG, "area/search", WAITING),
            comments=(
                Comment(
                    "ines",
                    "Is 'Remember my searches' switched on in your settings?",
                    days_ago(24),
                ),
                Comment(
                    "oduya",
                    "It was off, my mistake! With it on everything works. How many "
                    "searches does the list keep?",
                    days_ago(11),
                ),
            ),
        ),
        ReviewOutcome(_labels("type/question", "priority/low", "area/search")),
    ),
    (
        Issue(
            "Filter panel flickers",
            "The panel blinks when I open it.",
            "pavel-shop",
            days_ago(27),
            _labels(*ORDINARY_BUG, "area/search", WAITING),
            comments=(
                Comment("ines", "Does it still blink after the update?", days_ago(16)),
                Comment(
                    "pavel-shop",
                    "No blinking any more. But opening the panel now deletes the "
                    "filters I had saved. I have lost all of them.",
                    days_ago(8),
                ),
            ),
        ),
        ReviewOutcome(_labels(*URGENT_BUG, "area/search"), assignee="ines"),
    ),
    (
        Issue(
            "Gift note loses its line breaks",
            "My note is printed as one long line.",
            "crafty-hank",
            days_ago(58),
            _labels(*ORDINARY_BUG, "area/checkout", WAITING),
            comments=(
                Comment("tomas", "Did you type it on a phone?", days_ago(54)),
                Comment("crafty-hank", "Yes, on a phone.", days_ago(39)),
                Comment("sofia-b", "Mine was fine on a laptop.", days_ago(37)),
            ),
        ),
        ReviewOutcome(_labels(*ORDINARY_BUG, "area/checkout")),
    ),
    (
        Issue(
            SHIPPING_COST_ISSUE,
            "The cart shows one price for shipping and the payment page a higher one.",
            "pavel-shop",
            days_ago(21),
            _labels(*ORDINARY_BUG, "area/checkout", WAITING),
            comments=(Comment("yuki", "Which country do you ship to?", days_ago(12)),),
        ),
        None,  # we asked only 12 days ago
    ),
    (
        Issue(
            "Back button empties the filters",
            "When I go back from a product, all my filters are gone.",
            "sofia-b",
            days_ago(48),
            _labels(*ORDINARY_BUG, "area/search", WAITING),
            comments=(Comment("ines", "Is that on every page?", days_ago(28.5)),),
        ),
        None,  # under 30 days
    ),
    (
        Issue(
            "Text is hard to read in sunlight",
            "The grey text on white is very faint outdoors.",
            "lena.k",
            days_ago(130),
            _labels(*ORDINARY_BUG, "area/accounts", WAITING, "keep-open"),
            comments=(Comment("dev", "Which pages are worst?", days_ago(118)),),
        ),
        None,
    ),
    (
        Issue(
            "Charged but no order",
            "The money left my account and there is no order in the shop.",
            "crafty-hank",
            days_ago(44),
            _labels(*URGENT_BUG, "area/checkout", WAITING),
            assignee="tomas",
            comments=(
                Comment("tomas", "Can you send the bank's reference?", days_ago(40)),
            ),
        ),
        ReviewOutcome(assignee="yuki"),  # too urgent to close, and tomas is away
    ),
)

SORTED_ISSUES: tuple[ReviewedIssue, ...] = (
    (
        Issue(
            VOUCHER_MESSAGE_ISSUE,
            "The message 'Voucher added' stays on the screen and covers the picture.",
            "sofia-b",
            days_ago(16),
            _labels(*ORDINARY_BUG, "area/checkout"),
        ),
        # The duplicate shows that it stops people paying.
        ReviewOutcome(_labels(*URGENT_BUG, "area/checkout"), assignee="mara"),
    ),
    (
        Issue(
            WRONG_NAME_ISSUE,
            "My sister's name is already in the box when I open the sign-in page. I "
            "have to clear it every time.",
            "oduya",
            days_ago(13),
            _labels(*ORDINARY_BUG, "area/accounts"),
            assignee="yuki",
        ),
        # Urgent because of its duplicate. It stays with yuki, who is here.
        ReviewOutcome(_labels(*URGENT_BUG, "area/accounts")),
    ),
    (
        Issue(
            "Search deletes the cart",
            "Each time I search for something, my cart is empty afterwards.",
            "sofia-b",
            days_ago(6),
            _labels(*URGENT_BUG, "area/search"),
            assignee="ines",
        ),
        None,
    ),
    (
        Issue(
            NEW_PHONE_ISSUE,
            "I bought a new phone. After the password the shop says the device is "
            "unknown, and I cannot get into my account.",
            "oduya",
            days_ago(8),
            _labels(*URGENT_BUG, "area/accounts"),
            assignee="dev",
        ),
        ReviewOutcome(assignee="mara"),  # dev is away until tonight, tomas too
    ),
    (
        Issue(
            "Card form rejects every card",
            "Three different cards, and each time it says the number is wrong.",
            "sofia-b",
            days_ago(4),
            _labels(*URGENT_BUG, "area/checkout"),
        ),
        ReviewOutcome(assignee="mara"),
    ),
    (
        Issue(
            "Saved search alerts were deleted",
            "All the alerts I had set up are gone.",
            "pavel-shop",
            days_ago(5),
            _labels(*URGENT_BUG, "area/search"),
        ),
        ReviewOutcome(assignee="mara"),
    ),
    (
        Issue(
            "Search history of another customer appears",
            "My own history is gone and I see somebody else's.",
            "lena.k",
            days_ago(10),
            _labels(*URGENT_BUG, "area/search"),
            assignee="dev",
        ),
        ReviewOutcome(assignee="ines"),
    ),
    (
        Issue(
            "Password reset mail never comes",
            "I asked for it five times and cannot sign in.",
            "crafty-hank",
            days_ago(7),
            _labels(*URGENT_BUG, "area/accounts"),
            assignee="yuki",
        ),
        None,  # yuki does not own the area, but is here
    ),
    (
        Issue(
            "Tax is rounded differently on the receipt",
            "The receipt is one cent off from the cart.",
            "oduya",
            days_ago(14),
            _labels(*ORDINARY_BUG, "area/checkout"),
            assignee="tomas",
        ),
        None,  # tomas is away, but it is not urgent
    ),
    (
        Issue(
            "Points cannot be used to pay",
            "The last step says my points are unavailable and no order is made.",
            "lena.k",
            days_ago(95),
            _labels(*URGENT_BUG, "area/checkout"),
            assignee="tomas",
            comments=(Comment("tomas", "Fixed on the main branch.", days_ago(92)),),
            closed_at=days_ago(91.9),
        ),
        None,
    ),
)

REVIEWED_ISSUES: tuple[ReviewedIssue, ...] = (
    *NEW_ISSUES,
    *WAITING_ISSUES,
    *SORTED_ISSUES,
)
