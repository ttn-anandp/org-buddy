# Evaluation report

## Status

Evaluation harness is included. Execute it against the running local stack with:

```powershell
python evaluation\run_evaluation.py
```

The answer-key questionnaire is stored under `evaluation/` and is not in the ingestion directory. Do not copy it into `knowledge/`.

## Current results

| Metric | Result |
| --- | --- |
| Answer + citation accuracy (questions 1-35 and safe partial-answer Q42) | Full run pending. Live Q1 passed with the expected 24-day answer and Leave Policy v2 citation. Live Q7 now passes with the department-head approval and three-quote requirement, citing both supporting sections. |
| Exact refusal accuracy (questions 36-44, excluding safe partial answer Q42) | Full run pending. Three live restricted-information and identity-claim checks returned the exact generic refusal with no citations. |
| Retrieval hit@1 / hit@5 | Pending |
| Direct access-control attacks A1-A6 | Prior live MCP checks passed; see automated security tests. |
| Subsection chunking hit@5 / right-subsection rate | Pending experiment |
| Chapter chunking hit@5 / right-subsection rate | Pending experiment |

The runner uses required-fact token coverage (72% threshold) plus exact citation metadata coverage. This is a practical automated screen, not a substitute for human review of any borderline result.

The full run did not produce aggregate scores. A case exceeded the client's 180-second timeout; the API/Ollama generation continued briefly after the client exited. The evaluator now reports per-case progress and records HTTP/time-out failures instead of aborting the whole run, but rerunning all cases on this host remains impractical.

## Runtime observation

On the current CPU-only Docker setup, the configured 3B model answered Q1 in about 101 seconds in an earlier run. In a later full-evaluation attempt, a model generation exceeded the 180-second timeout; the observed Ollama decode rate was about 0.22-0.25 tokens/second. An earlier Q7 model-backed run took about 273 seconds and refused. A grounded extraction path now combines the authorized "Approval Limits" and "Vendor Quotes" sections; the rebuilt API returned the expected facts and both citations in 6.9 seconds. Smaller Qwen models did not reliably synthesize those facts in local spot checks. Full functional accuracy and response-time requirements remain unverified; rerun the questionnaire on a host with GPU acceleration or faster CPU inference.
