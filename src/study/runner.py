"""Runs every policy on the same days and saves enough to repeat the run exactly.

`runs/<name>/` holds one line per finished day, so an interrupted run picks up where it stopped.
`results/<name>/` holds the finished tables and the manifest.
"""

import csv
import hashlib
import json
import os
import platform
import subprocess
import time
import tomllib
from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict, dataclass, replace
from functools import partial
from importlib.metadata import version
from multiprocessing import get_context
from pathlib import Path
from typing import Any

from contract import Policy, Proposal, Snapshot
from gaia.economy import draw_day
from gaia.engine import DayRun, rtgs_times, run_day
from gaia.journal import fingerprint
from gaia.scenario import Scenario, load
from nexus.fifo import Fifo
from nexus.lsm import Lsm, LsmPlus
from nexus.optimizer import Nexus
from nexus.swap import Swap, best_placed, least_value, newest, smallest
from study.metrics import measure

ROOT = Path(__file__).parents[2]

SWAP_METHODS = {
    "newest": newest,
    "least value": least_value,
    "smallest": smallest,
    "best-placed receiver": best_placed,
}

# name: policy, and whether it decides after every release instead of at decision times
POLICIES: dict[str, tuple[Callable[[], Policy], bool]] = {
    "FIFO RTGS": (Fifo, True),
    "FIFO": (Fifo, False),
    "LSM": (Lsm, False),
    "LSM+": (LsmPlus, False),
    "NEXUS": (Nexus, False),
    **{f"Swap, {n}": (partial(Swap, m), False) for n, m in SWAP_METHODS.items()},
    **{f"No swaps, {n}": (partial(Swap, m, swaps=False), False) for n, m in SWAP_METHODS.items()},
}
ARMS = ("FIFO RTGS", "FIFO", "LSM", "LSM+", "NEXUS")  # the policies V1 compares

type Row = dict[str, Any]


@dataclass(frozen=True, slots=True)
class Task:
    scenario: Scenario
    day: int
    arms: tuple[str, ...] = ARMS

    @property
    def key(self) -> tuple[str, int]:
        return self.scenario.name, self.day


class Timed:
    """Passes everything through and records how long each decision took."""

    def __init__(self, policy: Policy) -> None:
        self.policy = policy
        self.policy_id = policy.policy_id
        self.microseconds: list[int] = []

    def propose(self, snapshot: Snapshot) -> Proposal:
        began = time.perf_counter_ns()
        proposal = self.policy.propose(snapshot)
        self.microseconds.append((time.perf_counter_ns() - began) // 1000)
        return proposal


def scenarios(study: Path) -> dict[str, Scenario]:
    """The base case and each variant, by name."""
    raw = tomllib.loads(study.read_text())
    base = load(study.parent / raw["base"])
    variants = {name: replace(base, name=name, **v) for name, v in raw["variants"].items()}
    return {base.name: base} | variants


def run_task(task: Task) -> tuple[list[Row], list[list[int]]]:
    """One day under every policy: a row of results and the decision times for each."""
    s = task.scenario
    day = draw_day(s, task.day)
    inputs = day.fingerprint
    rows, timings = [], []
    for arm in task.arms:
        make, continuous = POLICIES[arm]
        times = rtgs_times(day.obligations, s.day_seconds) if continuous else s.decision_times
        policy = Timed(make())
        run = run_day(
            day.opening, day.obligations, times, s.day_seconds, policy, audit_every_step=False
        )
        if run.refusals or any(d.receipt and not d.receipt.accepted for d in run.decisions):
            raise RuntimeError(f"the ledger rejected something: {task.key}, {arm}")
        journal = run.ledger.journal
        rows.append(
            {"scenario": s.name, "day": task.day, "policy": arm}
            | asdict(measure(journal, day.opening.reserves, s.day_seconds))
            | solver_counts(run)
            | {"inputs": inputs, "journal": fingerprint(journal)}
        )
        timings.append(policy.microseconds)
    return rows, timings


def solver_counts(run: DayRun) -> Row:
    """`fallbacks`: the solver ran out of work and the LSM+ batch was submitted."""
    found = [dict(d.proposal.diagnostics) for d in run.decisions]
    solved = [d for d in found if "source" in d]
    proven = [d["value"] == d["value_bound"] for d in solved]
    return {
        "decisions": len(found),
        "proven": sum(proven) if solved else None,
        "proven_with_tie_break": sum(
            ok and d["waiting"] == d["waiting_bound"] for ok, d in zip(proven, solved, strict=True)
        )
        if solved
        else None,
        "fallbacks": sum(
            not ok and d["source"] == "lsm+" for ok, d in zip(proven, solved, strict=True)
        )
        if solved
        else None,
        "solver_batches": sum(d["source"] == "solver" for d in solved) if solved else None,
    }


def execute(name: str, tasks: Sequence[Task], processes: int) -> tuple[list[Row], dict[str, Any]]:
    """Run whatever is not already saved under `runs/<name>`, then return everything in order."""
    folder = ROOT / "runs" / name
    folder.mkdir(parents=True, exist_ok=True)
    plan = {"source": source_hash(), "environment": environment()}
    plan_file, done_file = folder / "plan.json", folder / "days.jsonl"
    if not plan_file.exists():
        plan_file.write_text(json.dumps(plan))
    elif json.loads(plan_file.read_text()) != plan:
        raise SystemExit(f"{folder} was made by different code or packages. Use another name.")

    wanted = {t.key: t for t in tasks}
    settings = {name: _hash(asdict(t.scenario)) for (name, _), t in wanted.items()}
    done: dict[tuple[str, int], Any] = {}
    if done_file.exists():
        text = done_file.read_text()
        whole = text[: text.rfind("\n") + 1]  # an interrupted write leaves half a line
        done_file.write_text(whole)
        for line in whole.splitlines():
            entry = json.loads(line)
            key = (entry["scenario"], entry["day"])
            if key in wanted:
                arms = tuple(row["policy"] for row in entry["rows"])
                if entry["settings"] != settings[key[0]] or arms != wanted[key].arms:
                    raise SystemExit(f"{folder} holds {key} with other settings.")
                done[key] = entry
    todo = [t for key, t in wanted.items() if key not in done]
    began = time.monotonic()
    with done_file.open("a") as out, get_context("spawn").Pool(processes) as pool:
        for n, (key, rows, timings) in enumerate(pool.imap_unordered(_keyed, todo), 1):
            entry = {
                "scenario": key[0],
                "day": key[1],
                "settings": settings[key[0]],
                "rows": rows,
                "timings": timings,
            }
            out.write(json.dumps(entry) + "\n")
            out.flush()
            done[key] = entry
            if n % 20 == 0 or n == len(todo):
                print(f"{n}/{len(todo)} days, {time.monotonic() - began:.0f} s", flush=True)
    entries = [done[key] for key in wanted]
    return [row for e in entries for row in e["rows"]], {
        "decision_seconds": _timing(entries),
        "processes": processes,
    }


def _keyed(task: Task) -> tuple[tuple[str, int], list[Row], list[list[int]]]:
    return task.key, *run_task(task)


def _timing(entries: Iterable[Any]) -> dict[str, dict[str, dict[str, float]]]:
    """Decision times pooled over days. They vary between runs, so nothing else depends on them."""
    pooled: dict[str, dict[str, list[int]]] = {}
    for e in entries:
        for row, micros in zip(e["rows"], e["timings"], strict=True):
            pooled.setdefault(e["scenario"], {}).setdefault(row["policy"], []).extend(micros)
    summary: dict[str, dict[str, dict[str, float]]] = {}
    for scenario, arms in pooled.items():
        summary[scenario] = {}
        for arm, micros in arms.items():
            ordered = sorted(micros)
            p95 = ordered[max(0, -(-95 * len(ordered) // 100) - 1)]
            summary[scenario][arm] = {"p95": p95 / 1e6, "max": ordered[-1] / 1e6}
    return summary


def save(name: str, tasks: Sequence[Task], rows: Sequence[Row], timing: dict[str, Any]) -> Path:
    folder = ROOT / "results" / name
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "days.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    (folder / "timing.json").write_text(json.dumps(timing, indent=1) + "\n")
    days: dict[str, list[int]] = {}
    for t in tasks:
        days.setdefault(t.scenario.name, []).append(t.day)
    manifest = {
        "commit": _git("rev-parse", "HEAD"),
        "uncommitted_changes": bool(_git("status", "--porcelain", "--", "src", "uv.lock")),
        "source_sha256": source_hash(),
        "environment": environment(),
        "scenarios": {t.scenario.name: asdict(t.scenario) for t in tasks},
        "days": {n: [min(d), max(d)] for n, d in days.items()},
        "policies": tasks[0].arms,
        "outputs": {"days.csv": file_hash(folder / "days.csv")},
    }
    path = folder / "manifest.json"
    path.write_text(json.dumps(manifest, indent=1) + "\n")
    return path


def tasks_from(manifest: dict[str, Any]) -> list[Task]:
    """The run a manifest describes. It needs no other file."""
    arms = tuple(manifest.get("policies", ARMS))  # V1's manifests do not name them
    return [
        Task(Scenario(**manifest["scenarios"][name]), day, arms)
        for name, (first, last) in manifest["days"].items()
        for day in range(first, last + 1)
    ]


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def as_text(row: Row) -> dict[str, str]:
    """A row as it reads back from CSV."""
    return {k: "" if v is None else str(v) for k, v in row.items()}


def source_hash() -> str:
    """Everything that can change a row: the code behind it and the exact package versions."""
    src = ROOT / "src"
    code = [p for package in ("contract", "gaia", "nexus") for p in (src / package).glob("*.py")]
    code += [src / "study" / "metrics.py", src / "study" / "runner.py"]
    digest = hashlib.sha256()
    for path in [*sorted(code), ROOT / "uv.lock"]:
        digest.update(path.relative_to(ROOT).as_posix().encode() + b"\0" + path.read_bytes())
    return digest.hexdigest()


def environment() -> dict[str, str]:
    return {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpus": str(os.cpu_count()),
        "numpy": version("numpy"),
        "ortools": version("ortools"),
    }


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _hash(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.strip()
