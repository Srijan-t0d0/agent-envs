"""Short-lived trusted database operations, killed with their owned process group."""

import argparse
import json
import os

from chatter.world import add_world_messages, drop_world, fresh_world
from chatter_rollout.scenario import SETUPS, snapshot


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=["create", "setup", "snapshot", "drop"],
        help="create a seeded world, apply a scenario setup, print a snapshot, or drop",
    )
    parser.add_argument(
        "--database", required=True, help="database name for world creation"
    )
    parser.add_argument(
        "--owner", required=True, help="attempt ownership marker for process tracking"
    )
    parser.add_argument("--setup", choices=sorted(SETUPS), help="setup to apply")
    args = parser.parse_args()
    if args.action == "create":
        fresh_world(database=args.database, prune_templates=False)
    elif args.action == "setup":
        add_world_messages(os.environ["CHATTER_WORLD_URL"], SETUPS[args.setup])
    elif args.action == "drop":
        drop_world(os.environ["CHATTER_WORLD_URL"])
    else:
        print(json.dumps(snapshot(os.environ["CHATTER_WORLD_URL"])))


if __name__ == "__main__":
    main()
