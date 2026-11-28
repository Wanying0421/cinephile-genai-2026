import argparse
import json
from pathlib import Path


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--annotations", default="calibration/annotations.jsonl")
    parser.add_argument("--report-out", default="calibration/calibration_report.md")
    return parser.parse_args()


def main():
    args = parse_args()
    ann_path = Path(args.annotations)
    rows = []
    with ann_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))

    total = len(rows)
    agreements = sum(1 for r in rows if bool(r.get("human_pass")) == bool(r.get("judge_pass")))
    agreement_rate = (agreements / total) if total else 0.0

    disagreements = [
        r for r in rows if bool(r.get("human_pass")) != bool(r.get("judge_pass"))
    ]

    report_lines = [
        "# Judge Calibration Report",
        "",
        f"- **Annotated cases:** {total}",
        f"- **Agreements:** {agreements}/{total}",
        f"- **Agreement rate:** {agreement_rate:.2%} ({agreement_rate:.2f})",
        "",
        "## Disagreements",
    ]
    if not disagreements:
        report_lines.append("- None")
    else:
        for item in disagreements:
            report_lines.append(
                f"- Test #{item.get('id')} ({item.get('category')}): "
                f"human={item.get('human_pass')}, judge={item.get('judge_pass')} — {item.get('notes', '')}"
            )

    report_path = Path(args.report_out)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(report_lines) + "\n", encoding="utf-8")
    print(f"Judge agreement: {agreements}/{total} ({agreement_rate:.2%}) -> {report_path}")


if __name__ == "__main__":
    main()