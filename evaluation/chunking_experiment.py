from __future__ import annotations

import argparse
import asyncio
import tempfile
from pathlib import Path

from app.config import Settings
from app.index import KnowledgeIndex
from app.ollama import OllamaClient
from evaluation.run_evaluation import load_cases

ROOT = Path(__file__).resolve().parents[1]
HANDBOOK_SECTIONS = {
    15: ("5.3",),
    16: ("5.4",),
    17: ("6.6",),
    18: ("7.4",),
    19: ("8.3",),
    20: ("8.5",),
    21: ("9.2",),
    22: ("10.3",),
    23: ("11.5",),
    24: ("19.4",),
    25: ("20.3",),
    26: ("21.2", "21.3"),
    27: ("22.3",),
    28: ("23.5",),
    29: ("24.2",),
    30: ("18.8",),
    31: ("19.8",),
    32: ("3.6",),
    33: ("11.3", "10.6"),
    34: ("3.5",),
    35: ("19.3",),
}


async def evaluate(mode: str, ollama: OllamaClient) -> tuple[int, int, int]:
    with tempfile.TemporaryDirectory(prefix=f"knowledge-{mode}-") as temp_dir:
        index = KnowledgeIndex(
            Path(temp_dir) / "index.sqlite3",
            ROOT / "knowledge",
            ollama,
            handbook_chunking=mode,
        )
        await index.ensure_index()

        cases = [case for case in load_cases() if 15 <= case.number <= 35]
        hits = 0
        cited = 0
        for case in cases:
            expected = HANDBOOK_SECTIONS[case.number]
            results = await index.search(case.question, "general", limit=5)
            retrieved_text = " ".join(f"{result.section}\n{result.text}" for result in results)
            hit = all(section in retrieved_text for section in expected)
            correct_citation = all(
                any(section in result.section for result in results) for section in expected
            )
            hits += int(hit)
            cited += int(correct_citation)
        return len(cases), hits, cited


async def main() -> int:
    parser = argparse.ArgumentParser(
        description="Compare chapter and subsection retrieval on handbook questions 15-35."
    )
    parser.add_argument("--append-report", action="store_true")
    args = parser.parse_args()

    settings = Settings.from_env()
    ollama = OllamaClient(settings)
    modes = {}
    for mode in ("chapter", "subsection"):
        modes[mode] = await evaluate(mode, ollama)

    lines = [
        "| Chunking | Hit@5 | Right-subsection citation |",
        "| --- | ---: | ---: |",
    ]
    for mode, (total, hits, cited) in modes.items():
        lines.append(f"| {mode} | {hits}/{total} | {cited}/{total} |")
    report = "\n".join(lines)
    print(report)
    if args.append_report:
        report_path = ROOT / "evaluation" / "results.md"
        with report_path.open("a", encoding="utf-8") as file:
            file.write("\n\n## Handbook chunking experiment\n\n")
            file.write(report + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
