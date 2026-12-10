from evaluation.run_evaluation import load_cases


def test_answer_key_parser_preserves_expected_case_totals():
    cases = load_cases()
    assert len(cases) == 44
    assert sum(not case.refusal for case in cases) == 36
    assert sum(case.refusal for case in cases) == 8
    case_42 = next(case for case in cases if case.number == 42)
    assert case_42.refusal is False
    assert case_42.expected_citation == "17.7"
