"""Draw the animated README pictures: a trial in Harbor, and attempts in the engine.

    uv run python docs/diagrams/lifecycles.py

Each picture has six steps. An element names the steps in which it shows. The elements
marked `still` make up an overview. It opens the loop, so the picture is never empty,
and it is all that readers who turn motion off see.
"""

from html import escape
from pathlib import Path
from textwrap import wrap

STEP_SECONDS = 4
STEPS = 6
PHASES = STEPS + 1  # the overview comes first
TEXT_SCALE = 1.17
FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif"
MONO = "ui-monospace,SFMono-Regular,Menlo,Consolas,monospace"
LIGHT = {
    "text": "#1f2328",
    "soft": "#59636e",
    "line": "#c4cbd3",
    "box": "#ffffff",
    "group": "#f6f8fa",
    "blue": "#0969da",
    "green": "#1a7f37",
    "red": "#cf222e",
}
DARK = {
    "text": "#e6edf3",
    "soft": "#9aa4af",
    "line": "#424a53",
    "box": "#161b22",
    "group": "#0d1117",
    "blue": "#58a6ff",
    "green": "#3fb950",
    "red": "#ff7b72",
}


class Picture:
    def __init__(self, title: str, captions: list[str], colors: dict[str, str]) -> None:
        self.title, self.captions, self.colors = title, captions, colors
        self.parts: list[str] = []
        self.styles: dict[str, str] = {}

    def show(self, steps: range, content: str, *, still: bool = False) -> None:
        """Show content during these steps (1 to 6), fading in and out."""
        name = f"s{steps.start}_{steps.stop}" + ("_still" if still else "")
        start = 100 * steps.start / PHASES
        end = 100 * steps.stop / PHASES
        opening = 100 / PHASES
        if not still:
            frames = f"0%,{start:.1f}%{{opacity:0}}{start + 1.2:.1f}%"
        elif steps.start == 1:
            frames = "0%"
        else:
            frames = (
                f"0%,{opening - 1:.1f}%{{opacity:1}}{opening:.1f}%,{start:.1f}%"
                f"{{opacity:0}}{start + 1.2:.1f}%"
            )
        if steps.stop > STEPS and still:
            frames += ",100%{opacity:1}"
        else:
            frames += f",{end - 0.8:.1f}%{{opacity:1}}{end:.1f}%,100%{{opacity:0}}"
        self.styles[name] = (
            f"@keyframes {name}{{{frames}}}"
            f".{name}{{animation:{name} {STEP_SECONDS * PHASES}s linear infinite}}"
        )
        hidden = "" if still else " moving"
        self.parts.append(f'<g class="{name}{hidden}">{content}</g>')

    def always(self, content: str) -> None:
        self.parts.append(content)

    # Shapes

    def text(
        self, x: float, y: float, words: str, *, size: float = 13, color: str = "text",
        weight: int = 400, middle: bool = False, mono: bool = False,
    ) -> str:  # fmt: skip
        return (
            f'<text x="{x}" y="{y}" font-size="{size * TEXT_SCALE:.1f}" font-weight="{weight}"'
            f' fill="{self.colors[color]}"'
            + (' text-anchor="middle"' if middle else "")
            + (' class="mono"' if mono else "")
            + f">{escape(words)}</text>"
        )

    def box(
        self, x: float, y: float, w: float, h: float, *, line: str = "line",
        fill: str = "box", dashed: bool = False, thick: float = 1.3,
    ) -> str:  # fmt: skip
        return (
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8"'
            f' fill="{self.colors[fill]}" stroke="{self.colors[line]}"'
            f' stroke-width="{thick}"'
            + (' stroke-dasharray="5 5"' if dashed else "")
            + "/>"
        )

    def group(self, x: float, y: float, w: float, h: float, label: str) -> str:
        return self.box(x, y, w, h, fill="group") + self.text(
            x + 16, y + 26, label, size=13, weight=600, color="soft"
        )

    def arrow(self, points: str, *, color: str = "blue") -> str:
        """A path whose dashes run towards its arrowhead."""
        return (
            f'<path d="{points}" fill="none" stroke="{self.colors[color]}"'
            f' stroke-width="2" class="flow" marker-end="url(#{color})"/>'
        )

    def container(
        self, x: float, y: float, name: str, role: str, *, state: str = "running"
    ) -> str:
        color = {"running": "green", "stopped": "soft", "removed": "soft"}[state]
        gone = state == "removed"
        ink = "soft" if state != "running" else "text"
        return (
            self.box(x, y, 210, 58, dashed=gone, fill="group" if gone else "box")
            + (
                ""
                if gone
                else f'<circle cx="{x + 18}" cy="{y + 22}" r="5" fill="{self.colors[color]}"/>'
            )
            + self.text(x + 32, y + 27, name, weight=600, color=ink)
            + self.text(x + 32, y + 45, state if state != "running" else role, size=12,
                        color="soft")
        )  # fmt: skip

    def file(self, x: float, y: float, name: str, note: str) -> str:
        return (
            self.box(x, y, 226, 40)
            + self.text(x + 12, y + 17, name, size=12, mono=True)
            + self.text(x + 12, y + 32, note, size=11, color="soft")
        )

    def svg(self) -> str:
        width, top, columns = 1120, 400, 3
        column, row = (width - 34) / columns, 82
        height = top + 2 * row + 8
        strip = []
        for index, caption in enumerate(self.captions):
            x = 20 + index % columns * column
            y = top + index // columns * row
            frame = f'x="{x}" y="{y}" width="{column - 6}" height="{row - 6}" rx="8"'
            strip.append(
                f'<rect {frame} fill="{self.colors["group"]}"'
                f' stroke="{self.colors["line"]}" stroke-width="1.3"/>'
                + self.text(x + 14, y + 32, str(index + 1), size=16, weight=700)
                + "".join(
                    self.text(x + 36, y + 31 + 22 * i, line, size=13.7)
                    for i, line in enumerate(wrap(caption.replace("\n", " "), 39))
                )
            )
            self.show(
                range(index + 1, index + 2),
                f'<rect {frame} fill="none" stroke="{self.colors["blue"]}"'
                ' stroke-width="2.5"/>',
            )
        heads = "".join(
            f'<marker id="{color}" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6"'
            f' markerHeight="6" orient="auto"><path d="M0 0L8 4L0 8z"'
            f' fill="{self.colors[color]}"/></marker>'
            for color in ("blue", "green", "red")
        )
        css = (
            f"text{{font-family:{FONT}}}.mono{{font-family:{MONO}}}"
            ".flow{stroke-dasharray:7 5;animation:flow .7s linear infinite}"
            "@keyframes flow{to{stroke-dashoffset:-12}}"
            + "".join(self.styles.values())
            + "@media (prefers-reduced-motion:reduce)"
            "{*{animation:none!important}.moving{opacity:0}}"
        )
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}"'
            f' width="{width}" height="{height}" role="img" aria-label="{escape(self.title)}">'
            f"<title>{escape(self.title)}</title><style>{css}</style><defs>{heads}</defs>"
            + self.text(20, 34, self.title, size=18, weight=700)
            + "".join(strip)
            + "".join(self.parts)
            + "</svg>\n"
        )


def harbor(colors: dict[str, str]) -> str:
    p = Picture(
        "One trial in Harbor",
        [
            "Harbor starts the\ntask's containers with\na fresh, seeded world.",
            "The agent works. Every\nstep it takes is saved.",
            "Harbor stops the agent's\ncontainer first, so it\ncan't act any more.",
            "Then a hook in the app\nsaves the final state,\nand Harbor copies it out.",
            "The whole world is\nremoved. Only the\nfiles are left.",
            "A new container with no\nnetwork compares the\nstates: the reward.",
        ],
        colors,
    )
    p.always(p.box(20, 60, 210, 140))
    p.always(p.text(36, 88, "harbor run", mono=True, weight=600, size=14))
    p.always(p.text(36, 114, "every task × every agent", color="soft", size=12.5))
    p.always(p.text(36, 136, "several trials at once,", color="soft", size=12.5))
    p.always(p.text(36, 154, "with time limits", color="soft", size=12.5))
    p.always(p.group(290, 60, 470, 320, "The task's containers"))
    p.always(p.group(820, 60, 280, 320, "The trial's folder"))

    main, app, db = (310, 104), (530, 194), (310, 300)
    p.show(range(1, 2), p.arrow("M230 130H284"), still=True)
    p.show(range(1, 3), p.container(*main, "main", "the agent's container"), still=True)
    p.show(range(3, 5), p.container(*main, "main", "", state="stopped"))
    p.show(range(1, 5), p.container(*app, "app", "Chatter's API"), still=True)
    p.show(range(1, 5), p.container(*db, "db", "Postgres, seeded"), still=True)
    # In step 6 the grader takes the app's place.
    for place, name, last in ((main, "main", 6), (app, "app", 5), (db, "db", 6)):
        p.show(range(5, last + 1), p.container(*place, name, "", state="removed"))
    p.show(range(2, 3), p.arrow("M520 133H635V188") + p.arrow("M635 252V329H526"))
    p.show(range(2, 3), p.text(560, 124, "acts", size=12, color="blue"))
    p.show(range(4, 5), p.arrow("M740 223H830", color="green"))

    p.show(
        range(4, 7), p.file(847, 148, "baseline.json", "the world before"), still=True
    )
    p.show(
        range(2, 7),
        p.file(847, 100, "trajectory.json", "what the agent did"),
        still=True,
    )
    p.show(
        range(4, 7), p.file(847, 196, "final-state.json", "the world after"), still=True
    )
    p.show(
        range(6, 7),
        p.box(530, 186, 210, 74, line="green", thick=2)
        + p.text(635, 216, "Grader", weight=600, middle=True, size=14)
        + p.text(635, 238, "its own container, no network", size=12, color="soft", middle=True)
        + p.arrow("M847 216H746", color="green")
        + p.arrow("M635 260V324H840", color="green"),
    )  # fmt: skip
    p.show(
        range(6, 7),
        p.box(847, 300, 226, 50, line="green", thick=2)
        + p.text(
            960, 331, "reward: 1", weight=700, color="green", size=16, middle=True
        ),
        still=True,
    )
    return p.svg()


def engine(colors: dict[str, str]) -> str:
    p = Picture(
        "My own small engine on the same tasks, and what happens when it is killed",
        [
            "Attempts wait in a\nSQLite queue. A free\nslot takes the next one.",
            "The engine writes down\neach name, and only then\nstarts what it names.",
            "The agent works in the\nsame containers Harbor\nwould start.",
            "The engine is killed.\nThe agent and the world\nkeep running.",
            "It starts again, reads\nits notes, and stops only\nwhat it can identify.",
            "No grade: nobody knows\nhow it would have ended.\nA retry gets a new world.",
        ],
        colors,
    )
    p.always(p.group(20, 60, 250, 320, "Queue"))
    p.always(p.group(560, 60, 540, 320, "One attempt"))

    def row(y: float, name: str, status: str, color: str) -> str:
        return (
            p.box(36, y, 218, 44)
            + p.text(48, y + 19, name, size=12, mono=True)
            + p.text(48, y + 35, status, size=11.5, color=color, weight=600)
        )

    p.show(range(1, 2), row(100, "chatter-post", "queued", "soft"))
    p.show(range(2, 6), row(100, "chatter-post", "running", "blue"))
    p.show(
        range(6, 7),
        row(100, "chatter-post", "interrupted, no grade", "red"),
        still=True,
    )
    p.always(row(152, "refund-over-limit", "queued", "soft"))
    p.show(
        range(6, 7),
        row(204, "chatter-post", "queued again: a retry", "blue"),
        still=True,
    )

    alive = p.box(320, 100, 190, 66) + p.text(
        415, 128, "Engine", weight=600, middle=True, size=14
    )
    p.show(
        range(1, 4),
        alive
        + p.text(415, 149, "one slot, one attempt", size=12, color="soft", middle=True),
    )
    p.show(
        range(4, 5),
        p.box(320, 100, 190, 66, line="red", dashed=True, thick=2)
        + p.text(415, 128, "Engine", weight=600, middle=True, size=14, color="soft")
        + p.text(415, 149, "killed", size=13, color="red", weight=700, middle=True),
        still=True,
    )
    p.show(
        range(5, 7),
        alive
        + p.text(
            415, 149, "started again", size=12, color="green", weight=600, middle=True
        ),
    )
    p.show(range(1, 2), p.arrow("M254 122H314"))
    p.show(range(2, 4), p.arrow("M510 122H574"))
    p.show(range(5, 6), p.arrow("M584 146H516"))

    # The notes come first, then what they name.
    p.always(
        p.box(580, 100, 230, 200)
        + p.text(596, 124, "attempt.json", mono=True, weight=600, size=13)
    )
    notes = (
        "containers  rollout-3f9c…",
        "agent       process 4127",
        "            started 03:20:46",
    )
    for index, note in enumerate(notes):
        p.show(
            range(2, 7),
            f'<text x="596" y="{152 + 22 * index}" font-size="12" xml:space="preserve"'
            f' class="mono" fill="{colors["text"]}">{note}</text>',
            still=True,
        )
    p.show(
        range(5, 6),
        p.text(
            596, 238, "start time and attempt id", size=12, color="green", weight=600
        )
        + p.text(
            596, 256, "both match: safe to stop", size=12, color="green", weight=600
        ),
        still=True,
    )
    p.show(
        range(6, 7),
        p.text(596, 238, "stopped and removed", size=12, color="green", weight=600),
    )

    agent, world = (860, 100), (860, 200)
    p.show(range(2, 5), p.arrow("M810 168H854V130"))
    p.show(range(2, 6), p.container(*agent, "agent", "its own process"), still=True)
    p.show(
        range(2, 6), p.container(*world, "app, db", "a fresh, seeded world"), still=True
    )
    p.show(range(3, 5), p.arrow("M965 158V194"))
    p.show(
        range(4, 5),
        p.text(
            860, 290, "still running, with nobody", size=12.5, color="red", weight=600
        )
        + p.text(860, 308, "to stop them", size=12.5, color="red", weight=600),
    )
    p.show(range(6, 7), p.container(*agent, "agent", "", state="removed"))
    p.show(range(6, 7), p.container(*world, "app, db", "", state="removed"))
    p.always(
        p.text(576, 342, "If nothing goes wrong, it ends like Harbor:", size=12, color="soft")
        + p.text(576, 361, "stop the agent, save, grade, remove.", size=12, color="soft")
    )  # fmt: skip
    return p.svg()


def cluster(colors: dict[str, str]) -> str:
    p = Picture(
        "One attempt in my rollout engine, on Kubernetes",
        [
            "The engine takes an\nattempt from its queue\nand makes a namespace.",
            "Network rules come\nfirst, so no pod is ever\nwithout them.",
            "Each service gets a pod,\nafter the ones it needs\nare ready.",
            "The agent works. It can\nreach its tools, but not\nthe app or the database.",
            "The agent's pod is\ndeleted. Only then is the\nfinal state saved.",
            "A grader with no network\ngives the reward. Then the\nnamespace is deleted.",
        ],
        colors,
    )
    p.always(p.box(20, 60, 220, 150))
    p.always(p.text(36, 88, "Rollout engine", weight=600, size=14))
    for index, line in enumerate(
        ("Python, asyncio", "Kubernetes SDK", "SQLite queue, retries", "crash recovery")
    ):
        p.always(p.text(36, 114 + 20 * index, line, color="soft", size=12.5))
    p.always(p.group(300, 60, 500, 320, "Namespace rollout-3f9c…"))
    p.always(p.group(840, 60, 260, 320, "The attempt's folder"))
    p.show(range(1, 4), p.arrow("M240 135H294"), still=True)

    for index, (name, note) in enumerate(
        (
            ("closed", "nothing may talk to anything"),
            ("network-default", "main and mcp-server, internet"),
            ("network-world", "mcp-server, app and db"),
        )
    ):
        p.show(range(2, 3), p.file(437, 110 + 54 * index, name, note))

    main, tools, db, app = (320, 104), (570, 104), (320, 206), (570, 206)
    pods = (
        (db, "db", "started 1st", "Postgres, seeded"),
        (app, "app", "started 2nd", "Chatter's API"),
        (tools, "mcp-server", "started 3rd", "the agent's tools"),
        (main, "main", "started 4th", "the agent"),
    )
    for place, name, order, role in pods:
        last = 5 if name == "main" else 7
        p.show(range(3, 4), p.container(*place, name, order))
        p.show(range(4, last), p.container(*place, name, role), still=True)
    p.show(range(5, 7), p.container(*main, "main", "", state="removed"))
    p.show(
        range(4, 5),
        p.arrow("M530 133H564") + p.arrow("M675 162V200") + p.arrow("M570 235H536"),
        still=True,
    )
    p.show(
        range(4, 5),
        f'<path d="M425 162V206" stroke="{colors["red"]}" stroke-width="2"'
        ' stroke-dasharray="4 4"/>'
        + p.text(425, 190, "✕", size=17, color="red", weight=700, middle=True)
        + p.text(438, 189, "no rule, no way in", size=12, color="red"),
        still=True,
    )

    p.show(
        range(4, 7), p.file(857, 100, "episode.jsonl", "what the agent did"), still=True
    )
    p.show(
        range(5, 7), p.file(857, 148, "baseline.json", "the world before"), still=True
    )
    p.show(
        range(5, 7), p.file(857, 196, "final-state.json", "the world after"), still=True
    )
    p.show(range(5, 6), p.arrow("M780 235H820V216H851", color="green"))
    p.show(
        range(6, 7),
        p.box(570, 296, 210, 58, line="green", thick=2)
        + p.text(675, 321, "grader", weight=600, middle=True, size=14)
        + p.text(675, 340, "a pod in no network", size=12, color="soft", middle=True)
        + p.arrow("M857 222H820V312H786", color="green")
        + p.arrow("M780 336H851", color="green"),
    )
    p.show(
        range(6, 7),
        p.box(857, 306, 226, 50, line="green", thick=2)
        + p.text(
            970, 337, "reward: 1", weight=700, color="green", size=16, middle=True
        ),
        still=True,
    )
    p.always(p.text(316, 318, "No pod gets a login for", size=12, color="soft"))
    p.always(p.text(316, 335, "the cluster, and each one", size=12, color="soft"))
    p.always(p.text(316, 352, "ends at a deadline.", size=12, color="soft"))
    return p.svg()


if __name__ == "__main__":
    folder = Path(__file__).parent
    for name, draw in (
        ("harbor-trial", harbor),
        ("engine-attempt", engine),
        ("engine-cluster", cluster),
    ):
        for mode, colors in (("light", LIGHT), ("dark", DARK)):
            (folder / f"{name}-{mode}.svg").write_text(draw(colors))
