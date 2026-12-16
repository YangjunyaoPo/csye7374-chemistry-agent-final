"""Run identical offline scenarios against the frozen mini-project and current code."""

import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
REVISION = "79ea07a504568af94c822d35ed7f4c1222637b34"
ORIGINAL = {
    "agent_loop.py": "07bf7861feea781d48edadfb2d8dc13ff1ccf7343893c7e4492ef9e01de791a2",
    "chemistry_tools.py": "288a015e5ec9804595088b572e27c4489641a53acb76ee08b82d69f1efd6e49b",
    "teaching_notes.py": "65f96ce64d488f076dbd048b751007a438e6ce32e07109d840b95715c3c51805",
}


def extract_baseline(folder, archive):
    if archive is None:
        source = ROOT / "evaluation" / "mini-79ea07a"
        files = {name: (source / name).read_bytes() for name in ORIGINAL}
    else:
        with ZipFile(archive) as source:
            files = {name: source.read(name) for name in ORIGINAL}
    for name, expected in ORIGINAL.items():
        data = files[name]
        if sha256(data).hexdigest() != expected:
            raise ValueError(f"Unexpected baseline file: {name}")
        (folder / name).write_bytes(data)


def normalize_data(destination):
    """Both versions see the same JSON bytes. CSV support is tested separately."""
    rows = []
    with (ROOT / "examples" / "lab.csv").open(encoding="utf-8-sig", newline="") as src:
        for row in csv.DictReader(src):
            rows.append({
                "id": row["id"], "title": row["title"], "comparison_group": row["comparison_group"],
                "result": {k: row[k] or None for k in ("metric", "value", "unit")},
                "notes": [row["notes"]] if row["notes"] else [],
            })
    data = json.dumps({"records": rows}, sort_keys=True).encode("utf-8")
    destination.write_bytes(data)
    return sha256(data).hexdigest()


def score(source, data_path):
    # Run in a fresh Python process per version to isolate imports and globals.
    sys.path[:0] = [str(source), str(ROOT)]
    from agent_loop import run_agent
    from chemistry_tools import ChemistryRecords
    from evaluation.cases import CASES
    from evaluation.grading import grade
    from evaluation.simulation import ScenarioClient

    records = ChemistryRecords.from_path(data_path)
    rows = {}
    for case in CASES:
        client = ScenarioClient(case.expected["baseline"], case.expected["target"],
                                explain=case.category == "causal")
        trace = run_agent(records, case.question, client)
        failures = grade(records, case, trace)
        rows[case.id] = {
            "passed": not failures, "errors": failures, "status": trace["outcome"]["status"],
            "first_observation": trace["steps"][0]["observation"].get("code", "ok"),
        }
    print(json.dumps(rows))


def compare(archive):
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        extract_baseline(folder, archive)
        data_path = folder / "shared.json"
        digest = normalize_data(data_path)
        runs = []
        for src in (folder, ROOT):
            raw = subprocess.check_output([sys.executable, "-I", "-B", str(Path(__file__).resolve()),
                                           "--worker", str(src), str(data_path)])
            runs.append(json.loads(raw))
    old, new = runs
    if old.keys() != new.keys() or len(old) != 60:
        raise ValueError("The paired comparison requires the same 60 case IDs.")
    changes = {}
    for key in old:
        if old[key]["passed"] != new[key]["passed"]:
            changes[key] = {"mini": old[key], "final": new[key]}
    return {
        "design": "Paired offline simulation with known operands, identical JSON and the same grading rules.",
        "baseline_commit": REVISION, "data_sha256": digest,
        "cases": len(old), "mini_passed": sum(r["passed"] for r in old.values()),
        "final_passed": sum(r["passed"] for r in new.values()), "changes": changes,
        "unchanged_failures": [key for key in old if not old[key]["passed"] and not new[key]["passed"]],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, help="Optional alternative ZIP of the same three frozen modules.")
    parser.add_argument("--output", type=Path, help="Write the paired results to a new file.")
    parser.add_argument("--worker", nargs=2, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        score(*map(Path, args.worker))
        return
    results = compare(args.baseline)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as stream:
            json.dump(results, stream, indent=2)
            stream.write("\n")
    print("Paired offline simulation. No fresh model calls.")
    print(f"Mini {results['mini_passed']}/{results['cases']}, final {results['final_passed']}/{results['cases']}")
    print("Changed cases:", ", ".join(results["changes"]) or "none")


if __name__ == "__main__":
    main()
