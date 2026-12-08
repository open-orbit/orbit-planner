import argparse
import json
from pathlib import Path

from . import Agent


def main():
    parser = argparse.ArgumentParser(description="Inspect one explicitly selected local ORBIT snapshot.")
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("tool", help="Tool name, or discover")
    parser.add_argument("arguments", nargs="?", default="{}")
    parser.add_argument("--allow-proposals", action="store_true")
    args = parser.parse_args()
    role = {"read","propose"} if args.allow_proposals else {"read"}
    try:
        agent = Agent(args.snapshot.read_bytes(), role)
        answer = agent.discover() if args.tool == "discover" else agent.dispatch(args.tool, json.loads(args.arguments))
    except (OSError, ValueError, TypeError, PermissionError) as error:
        print(json.dumps({"ok":False,"error":str(error)}))
        return 1
    print(json.dumps({"ok":True,"result":answer},indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
