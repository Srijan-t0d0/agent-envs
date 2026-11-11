"""Short-lived trusted database operations, killed with their owned process group."""

import argparse
import json
import os

from chatter.world import drop_world, fresh_world
from chatter_rollout.scenario import snapshot


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=["create", "snapshot", "drop"],
        help="create a seeded world, print its snapshot, or drop it",
    )
    parser.add_argument(
        "--database", required=True, help="database name for world creation"
    )
    parser.add_argument(
        "--owner", required=True, help="attempt ownership marker for process tracking"
    )
    args = parser.parse_args()
    if args.action == "create":
        fresh_world(database=args.database, prune_templates=False)
    elif args.action == "drop":
        drop_world(os.environ["CHATTER_WORLD_URL"])
    else:
        print(json.dumps(snapshot(os.environ["CHATTER_WORLD_URL"])))


if __name__ == "__main__":
    main()
