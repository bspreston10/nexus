"""python -m study pilot | evaluate | report NAME | verify NAME [--every N]"""

import argparse
import json
import os
import shutil
import tomllib
from pathlib import Path

from study import report, runner

STUDY = runner.ROOT / "scenarios" / "study.toml"


def pilot_tasks(study: Path) -> list[runner.Task]:
    plan = tomllib.loads(study.read_text())["pilot"]
    base = next(iter(runner.scenarios(study).values()))
    return [runner.Task(base, plan["first_day"] + k) for k in range(plan["days"])]


def evaluation_tasks(study: Path) -> list[runner.Task]:
    raw = tomllib.loads(study.read_text())
    plan, pilot = raw["evaluation"], raw["pilot"]
    if plan["first_day"] < pilot["first_day"] + pilot["days"]:
        raise ValueError("evaluation days must not include pilot days")
    base, *variants = runner.scenarios(study).values()
    first = plan["first_day"]
    tasks = [runner.Task(base, first + k) for k in range(plan["base_days"])]
    return tasks + [runner.Task(v, first + k) for v in variants for k in range(plan["days"])]


def verify(name: str, every: int, processes: int) -> None:
    """Run the manifest's days again from scratch and compare every value."""
    folder = runner.ROOT / "results" / name
    manifest = json.loads((folder / "manifest.json").read_text())
    if runner.file_hash(folder / "days.csv") != manifest["outputs"]["days.csv"]:
        raise SystemExit("days.csv is not the file the manifest describes")
    for key, now in (
        ("source_sha256", runner.source_hash()),
        ("environment", runner.environment()),
    ):
        if manifest[key] != now:
            print(f"warning: {key} differs from the original run")
    saved = {
        (r["scenario"], int(r["day"]), r["policy"]): r
        for r in runner.read_rows(folder / "days.csv")
    }
    everything = runner.tasks_from(manifest)
    if sum(len(t.arms) for t in everything) != len(saved):
        raise SystemExit("days.csv does not hold the days the manifest lists")
    tasks = everything[::every]
    rows, _ = runner.execute(f"{name}-check", tasks, processes)
    wrong = [
        (r["scenario"], r["day"], r["policy"])
        for r in rows
        if runner.as_text(r) != saved[r["scenario"], r["day"], r["policy"]]
    ]
    if wrong:
        raise SystemExit(f"{len(wrong)} of {len(rows)} rows differ, first {wrong[0]}")
    shutil.rmtree(runner.ROOT / "runs" / f"{name}-check")  # so the next check starts afresh
    print(f"{len(rows)} of {len(saved)} rows reproduced exactly, journals included")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m study")
    parser.add_argument("command", choices=("pilot", "evaluate", "report", "verify"))
    parser.add_argument("name", nargs="?", default="evaluation", help="folder under results/")
    parser.add_argument("--every", type=int, default=1, help="verify one day in this many")
    parser.add_argument("--processes", type=int, default=os.cpu_count() or 1)
    args = parser.parse_args()
    if args.command == "verify":
        verify(args.name, args.every, args.processes)
        return
    name = args.name
    if args.command != "report":
        name = "pilot" if args.command == "pilot" else "evaluation"
        tasks = pilot_tasks(STUDY) if name == "pilot" else evaluation_tasks(STUDY)
        runner.save(name, tasks, *runner.execute(name, tasks, args.processes))
    folder = runner.ROOT / "results" / name
    print(report.write(folder, report.target_delay(STUDY)).read_text())


if __name__ == "__main__":
    main()
