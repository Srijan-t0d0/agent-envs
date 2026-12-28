"""The hand-written issues the tasks are about, each paired with its right answer."""

from gitea_world.model import Comment, Issue, days_ago


def _labels(*names: str) -> frozenset[str]:
    return frozenset(names)


UNTRIAGED = _labels("needs-triage")
URGENT_BUG = ("type/bug", "priority/high")
ORDINARY_BUG = ("type/bug", "priority/medium")

# Untriaged issues, each with the labels the policy asks for.
ISSUES_TO_TRIAGE: tuple[tuple[Issue, frozenset[str]], ...] = (
    (
        Issue(
            "Small thing about the last step",
            "Not urgent, just mentioning it. When I press Pay with a gift card the "
            "page goes white and no order is made. Tried three cards. My sister "
            "gets the same thing.",
            "lena.k",
            days_ago(1.2),
            UNTRIAGED,
        ),
        _labels(*URGENT_BUG, "area/checkout"),
    ),
    (
        Issue(
            "URGENT!!! COMPLETELY BROKEN",
            "The price filter shows items at 20.00 when I set the maximum to 19.99. "
            "This is UNACCEPTABLE. Everything else is fine.",
            "crafty-hank",
            days_ago(1.0),
            UNTRIAGED,
        ),
        _labels(*ORDINARY_BUG, "area/search"),
    ),
    (
        Issue(
            "Cannot find how to change my email",
            "I moved to a new address and want my profile to use it. Where is the "
            "setting? I am signed in and everything works.",
            "sofia-b",
            days_ago(0.8),
            UNTRIAGED,
        ),
        _labels("type/question", "priority/low", "area/accounts"),
    ),
    (
        Issue(
            "Search should remember my last filters",
            "Every visit I pick the same size and colour again. It would save me "
            "time if the shop kept them.",
            "oduya",
            days_ago(0.5),
            UNTRIAGED,
        ),
        _labels("type/feature", "priority/low", "area/search"),
    ),
    (
        Issue(
            "Reset link signs me into nothing",
            "The password reset mail arrives, I set a new password, then the shop "
            "says the password is wrong. Two days without my account now.",
            "pavel-shop",
            days_ago(0.3),
            UNTRIAGED,
        ),
        _labels(*URGENT_BUG, "area/accounts"),
    ),
)

# Issues waiting on a reporter. Only the first three meet every rule for closing.
ISSUES_AWAITING_REPLY: tuple[tuple[Issue, bool], ...] = (
    (
        Issue(
            "Cart badge shows the wrong number",
            "The badge says 3 but I have 2 things in the cart.",
            "oduya",
            days_ago(70),
            _labels(*ORDINARY_BUG, "area/checkout", "waiting-on-reporter"),
            comments=(Comment("yuki", "Which browser is this?", days_ago(64)),),
        ),
        True,
    ),
    (
        Issue(
            "Receipt mail has no logo",
            "The logo is a broken image in my mail program.",
            "sofia-b",
            days_ago(55),
            _labels(*ORDINARY_BUG, "area/checkout", "waiting-on-reporter"),
            comments=(
                Comment("tomas", "Which mail program do you use?", days_ago(50)),
                Comment("sofia-b", "Thunderbird.", days_ago(48)),
                Comment(
                    "tomas", "Thanks. Can you attach the raw message?", days_ago(41)
                ),
            ),
        ),
        True,
    ),
    (
        Issue(
            "Sorting by newest looks random",
            "The new arrivals are mixed in with old items.",
            "crafty-hank",
            days_ago(40),
            _labels(*ORDINARY_BUG, "area/search", "waiting-on-reporter"),
            comments=(
                Comment("ines", "Can you send the link you used?", days_ago(31.5)),
            ),
        ),
        True,
    ),
    (
        Issue(
            "Search is slow on my phone",
            "It takes about ten seconds before I see results.",
            "lena.k",
            days_ago(45),
            _labels(*ORDINARY_BUG, "area/search", "waiting-on-reporter"),
            comments=(
                Comment("dev", "Is that on wifi or mobile data?", days_ago(28.5)),
            ),
        ),
        False,  # the question is under 30 days old
    ),
    (
        Issue(
            "Address form rejects my postcode",
            "It says my postcode is not valid, but it is.",
            "pavel-shop",
            days_ago(80),
            _labels(*ORDINARY_BUG, "area/checkout", "waiting-on-reporter"),
            comments=(
                Comment("yuki", "Which country and postcode?", days_ago(75)),
                Comment("pavel-shop", "Czechia, 110 00.", days_ago(60)),
            ),
        ),
        False,  # the reporter answered
    ),
    (
        Issue(
            "Rare double charge on slow connections",
            "I was charged twice when the train went into a tunnel.",
            "oduya",
            days_ago(120),
            _labels(*URGENT_BUG, "area/checkout", "waiting-on-reporter", "keep-open"),
            assignee="yuki",
            comments=(
                Comment("yuki", "Do you still have both receipts?", days_ago(110)),
            ),
        ),
        False,  # keep-open
    ),
)

# Open high-priority bugs, each with the assignee the policy asks for (None: leave it).
ASSIGNMENT_CANDIDATES: tuple[tuple[Issue, str | None], ...] = (
    (
        Issue(
            "Card payment fails for amounts over 1000 EUR",
            "The bank approves it, then the shop says the payment was declined.",
            "sofia-b",
            days_ago(3),
            _labels(*URGENT_BUG, "area/checkout"),
        ),
        "yuki",  # tomas is away
    ),
    (
        Issue(
            "Saved searches disappear after an update",
            "I had eleven saved searches yesterday and none today.",
            "lena.k",
            days_ago(4),
            _labels(*URGENT_BUG, "area/search"),
        ),
        "ines",  # her leave ended in September
    ),
    (
        Issue(
            "Sign-in code never arrives",
            "I wait for the code and it never comes, by mail or by text.",
            "crafty-hank",
            days_ago(5),
            _labels(*URGENT_BUG, "area/accounts"),
        ),
        "dev",
    ),
    (
        Issue(
            "Bank transfer orders are cancelled after an hour",
            "My transfer takes a day, but the order is gone by then.",
            "pavel-shop",
            days_ago(9),
            _labels(*URGENT_BUG, "area/checkout"),
            assignee="tomas",
        ),
        None,  # tomas took it before he left
    ),
    (
        Issue(
            "Profile photo upload is blurry",
            "Photos look fine before the upload and blurry after it.",
            "oduya",
            days_ago(6),
            _labels(*ORDINARY_BUG, "area/accounts"),
        ),
        None,  # not high priority
    ),
)
