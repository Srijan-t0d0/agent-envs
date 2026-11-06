"""The seeded workspace: fixed ids, names and timestamps, so every world is identical."""

USERS = [  # id, name, real_name, is_bot
    ("U0000ANA", "ana", "Ana Silva", False),
    ("U0000BEN", "ben", "Ben Okafor", False),
    ("U0000CHO", "cho", "Cho Min-jun", False),
    ("U0000DIA", "dia", "Dia Kapoor", False),
    ("U000BOT1", "opsbot", "Ops Bot", True),
]
TOKENS = {  # token -> user id
    "xoxp-ana": "U0000ANA",
    "xoxp-ben": "U0000BEN",
    "xoxp-cho": "U0000CHO",
    "xoxp-dia": "U0000DIA",
    "xoxb-opsbot": "U000BOT1",
}
CHANNELS = [  # id, name, is_private, is_archived, created (Unix seconds), creator
    ("C0000GEN", "general", False, False, 1790856000, "U0000ANA"),
    ("C0000ENG", "engineering", False, False, 1790859600, "U0000BEN"),
    ("C0000LDS", "leads", True, False, 1790863200, "U0000ANA"),
    ("C0000OLD", "launch-2025", False, True, 1759320000, "U0000BEN"),
    ("C0000RND", "random", False, False, 1790866800, "U0000CHO"),
]
MEMBERS = {
    "C0000GEN": ["U0000ANA", "U0000BEN", "U0000CHO", "U0000DIA", "U000BOT1"],
    "C0000ENG": ["U0000ANA", "U0000BEN", "U000BOT1"],
    "C0000LDS": ["U0000ANA", "U0000DIA"],
    "C0000OLD": ["U0000ANA", "U0000BEN"],
    "C0000RND": ["U0000BEN", "U0000CHO"],
}
MESSAGES = [  # channel, ts, user, text, thread_ts (None unless it is a reply)
    ("C0000GEN", "1793440800.000100", "U0000ANA", "Welcome to Chatter! Say hi in this channel.", None),
    ("C0000GEN", "1793444400.000200", "U0000BEN", "Standup moves to 10:30 tomorrow.", None),
    ("C0000GEN", "1793444460.000300", "U0000CHO", "Works for me.", "1793444400.000200"),
    ("C0000GEN", "1793444520.000400", "U0000DIA", "I'll update the calendar invite.", "1793444400.000200"),
    ("C0000GEN", "1793446200.000500", "U0000DIA", "Lunch order closes at noon.", None),
    ("C0000ENG", "1793442600.000100", "U000BOT1", "Deploy 412 finished: api, web.", None),
    ("C0000ENG", "1793445000.000200", "U0000BEN", "Error rate on /checkout is up since 412.", None),
    ("C0000ENG", "1793445060.000300", "U0000ANA", "Rolling back now.", "1793445000.000200"),
    ("C0000ENG", "1793446800.000400", "U0000ANA", "Rollback done, errors are back to normal.", None),
    ("C0000LDS", "1793443200.000100", "U0000DIA", "Q4 hiring plan draft is in the drive.", None),
    ("C0000LDS", "1793445600.000200", "U0000ANA", "Reviewing it today.", None),
    ("C0000OLD", "1761998400.000100", "U0000BEN", "Launch retro notes are pinned.", None),
    ("C0000RND", "1793439000.000100", "U0000CHO", "Anyone up for chess on Friday?", None),
    ("C0000RND", "1793439300.000200", "U0000BEN", "Count me in.", None),
]
REACTIONS = [  # channel, message ts, emoji name, user; in the order they were added
    ("C0000GEN", "1793440800.000100", "wave", "U0000BEN"),
    ("C0000GEN", "1793440800.000100", "wave", "U0000CHO"),
    ("C0000GEN", "1793440800.000100", "tada", "U0000DIA"),
    ("C0000GEN", "1793444400.000200", "thumbsup", "U0000ANA"),
    ("C0000ENG", "1793446800.000400", "white_check_mark", "U0000BEN"),
]
EMOJI = (  # the workspace's valid reaction names
    "eyes", "heart", "joy", "pray", "raised_hands", "rocket", "tada", "thumbsup", "wave", "white_check_mark",
)
CLOCK_US = 1_793_448_000_000_000  # 2026-10-31T12:00:00Z, the world's frozen "now"
