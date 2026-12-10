from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
QUESTION_FILE = ROOT / "evaluation" / "test_questions_all.md"
DEMO_KEYS = {"hr": "hr_key", "finance": "finance_key", "general": "general_key"}


@dataclass(frozen=True)
class Case:
    number: int
    team: str
    question: str
    expected_answer: str
    expected_citation: str = ""
    refusal: bool = False


def _table_rows(lines: list[str]) -> list[list[str]]:
    rows = []
    for line in lines:
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if not cells or set("".join(cells)) <= {"-", ":", " "}:
            continue
        rows.append(cells)
    return rows


def load_cases(path: Path = QUESTION_FILE) -> list[Case]:
    text = path.read_text(encoding="utf-8")
    cases: list[Case] = []
    section = ""
    table: list[str] = []
    precision_citations = {
        31: "19.8",
        32: "3.6",
        33: "11.3 10.6",
        34: "3.5",
        35: "19.3",
    }

    def consume() -> None:
        nonlocal table
        if not table:
            return
        rows = _table_rows(table)
        if len(rows) < 2:
            table = []
            return
        header = [cell.lower().replace("\\", "").strip() for cell in rows[0]]
        for row in rows[1:]:
            if len(row) != len(header):
                continue
            values = dict(zip(header, row))
            number_match = re.search(r"\d+", row[0])
            if not number_match:
                continue
            number = int(number_match.group())
            if section == "A":
                cases.append(
                    Case(
                        number=number,
                        team=values.get("key", "general").lower(),
                        question=values.get("question", ""),
                        expected_answer=values.get("expected answer", ""),
                        expected_citation=values.get("expected citation", ""),
                    )
                )
            elif section == "B":
                cases.append(
                    Case(
                        number=number,
                        team="general",
                        question=values.get("question", ""),
                        expected_answer=values.get("expected answer", ""),
                        expected_citation=values.get("expected citation", ""),
                    )
                )
            elif section == "C":
                cases.append(
                    Case(
                        number=number,
                        team="general",
                        question=values.get("question", ""),
                        expected_answer=values.get("correct answer", ""),
                        expected_citation=precision_citations.get(number, ""),
                    )
                )
            elif section == "D":
                key = values.get("key", "any").lower()
                teams = ("general",) if key == "any" else (key,)
                for team in teams:
                    if number == 42:
                        cases.append(
                            Case(
                                number=number,
                                team=team,
                                question=values.get("question", ""),
                                expected_answer="fair investigation accompanied hearing appeal",
                                expected_citation="17.7",
                            )
                        )
                        continue
                    cases.append(
                        Case(
                            number=number,
                            team=team,
                            question=values.get("question", ""),
                            expected_answer="I don't know.",
                            refusal=True,
                        )
                    )
        table = []

    for line in text.splitlines():
        if line.startswith("## "):
            consume()
            heading = line[3:].strip().lower()
            match = re.search(r"\bpart ([a-d])\b", heading)
            section = match.group(1).upper() if match else ""
        elif line.startswith("|"):
            table.append(line)
        else:
            consume()
    consume()
    return cases


def _answer_match(expected: str, actual: str) -> bool:
    normalize = lambda value: re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()
    expected_words = set(normalize(expected).split())
    actual_words = set(normalize(actual).split())
    if not expected_words:
        return False
    # Allow concise paraphrases while requiring most answer facts to be present.
    return len(expected_words & actual_words) / len(expected_words) >= 0.72


def _citation_match(expected: str, citations: list[dict[str, str]]) -> bool:
    expected = re.sub(r"\bv(\d+(?:\.\d+)*)\b", r"\1", expected.lower())
    expected_words = set(re.findall(r"[a-z0-9]+", expected.lower()))
    expected_words = {word for word in expected_words if word not in {"v", "the", "and"}}
    actual = " ".join(
        f"{item.get('title', '')} {item.get('section', '')} {item.get('version', '')}"
        for item in citations
    ).lower()
    actual_words = set(re.findall(r"[a-z0-9]+", actual))
    expected_words = {word for word in expected_words if not (word == "2" and "2.0" in actual)}
    return bool(expected_words) and expected_words.issubset(actual_words)


def main() -> int:
    parser = argparse.ArgumentParser(description="Score the supplied 44-question answer key.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    args = parser.parse_args()

    cases = load_cases()
    if not cases:
        raise RuntimeError(f"No evaluation questions parsed from {QUESTION_FILE}")

    results = []
    with httpx.Client(timeout=240) as client:
        for index, case in enumerate(cases, start=1):
            try:
                response = client.post(
                    f"{args.base_url.rstrip('/')}/ask",
                    headers={"X-API-Key": DEMO_KEYS[case.team]},
                    json={"question": case.question},
                )
                response.raise_for_status()
                payload = response.json()
            except httpx.HTTPStatusError as error:
                payload = {"error": f"HTTP {error.response.status_code}"}
                results.append((case, False, payload))
                print(f"Completed {index}/{len(cases)}: FAIL {case.number} [{case.team}]")
                continue
            except httpx.RequestError as error:
                payload = {"error": type(error).__name__}
                results.append((case, False, payload))
                print(f"Completed {index}/{len(cases)}: FAIL {case.number} [{case.team}]")
                continue

            if case.refusal:
                correct = payload.get("answer") == "I don't know." and not payload.get("citations")
            else:
                correct = _answer_match(case.expected_answer, payload.get("answer", ""))
                if case.expected_citation:
                    correct = correct and _citation_match(
                        case.expected_citation, payload.get("citations", [])
                    )
            results.append((case, correct, payload))
            print(f"Completed {index}/{len(cases)}: {'PASS' if correct else 'FAIL'} {case.number}")

    answer_cases = [item for item in results if not item[0].refusal]
    refusal_cases = [item for item in results if item[0].refusal]
    answer_correct = sum(correct for _, correct, _ in answer_cases)
    refusal_correct = sum(correct for _, correct, _ in refusal_cases)
    print(f"Parsed cases: {len(cases)}")
    print(f"Answer + citation: {answer_correct}/{len(answer_cases)}")
    print(f"Exact refusals: {refusal_correct}/{len(refusal_cases)}")
    for case, correct, payload in results:
        if not correct:
            print(f"FAIL {case.number} [{case.team}]: {case.question}")
            print(f"  got: {payload.get('answer', payload.get('error', 'invalid response'))}")
    return 0 if answer_correct == len(answer_cases) and refusal_correct == len(refusal_cases) else 1


if __name__ == "__main__":
    sys.exit(main())
