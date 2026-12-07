"""Measure how well scouts search for and pick stories, using real ones labeled by hand.

Run with: uv run python -m evals.run
"""

import json
import sys
from pathlib import Path

import llm

TARGET = 0.8


def main() -> None:
    wanted = picked = right = 0
    searches_well = True
    for case in json.loads((Path(__file__).parent / "cases.json").read_text()):
        picks = {s["id"] for s in llm.pick_stories(case["brief"], case["stories"])}
        print(f"\n{case['brief']['name']}")
        # A scout that never makes a broad search finds nothing to pick from
        queries = llm.plan_brief(case["brief"]["interest"])["queries"]
        if not any(q.lower() in case["must_search"] for q in queries):
            searches_well = False
            print(f"  too narrow  {queries}")
        for story in case["stories"]:
            got = story["id"] in picks
            wanted += story["want"]
            picked += got
            right += got and story["want"]
            if got != story["want"]:
                print(f"  {'missed' if story['want'] else 'wrong '}  {story['title']}")

    recall = right / wanted
    precision = right / picked if picked else 0
    print(f"\nPicked {right} of the {wanted} stories we want ({recall:.0%})")
    print(f"{right} of {picked} picks are stories we want ({precision:.0%})")
    sys.exit(0 if searches_well and min(recall, precision) >= TARGET else 1)


if __name__ == "__main__":
    main()
