# Secure Knowledge Assistant

An access-controlled document assistant with a FastAPI API, MCP tools, a LangGraph workflow, a local Ollama model, and a persistent SQLite vector index.

## Features

- Server-side API-key-to-team authorization; a question cannot change the caller's team.
- Section-level ingestion with document/team/date/version metadata.
- Current document selection: superseded Leave Policy v1 is excluded.
- Dense embedding retrieval through Ollama plus lexical/semantic reranking.
- Strong exact-section matches for single-topic questions use focused evidence; multi-part and weaker matches retain broader evidence.
- Evidence checking, one query rewrite, grounded answers, citations, and a fixed `I don't know.` refusal.
- MCP Streamable HTTP tools: `search_knowledge`, `get_document_section`, `list_sources`.
- Structured audit log with timestamp, team, tool, query, outcome, status, and a non-reversible key ID; no raw key or retrieved document text.
- Prompt-injection lines are removed during ingestion and all remaining evidence is treated as untrusted data.

## Requirements

- Windows 10/11 with Docker Desktop using WSL 2.
- Git for Windows.
- Python 3.12 or newer supported Python (3.12 is the Docker runtime).
- About 16 GB RAM and 15 GB free disk recommended. Ollama model pulls require internet on first startup.
- Node.js, a separate Ollama installation, and a GPU are not required.

## Run with Docker Compose

From this directory:

```powershell
Copy-Item .env.example .env
docker compose up --build
```

The first launch downloads `qwen2.5:3b` and `nomic-embed-text` into the Ollama Docker volume and indexes current knowledge sections. It may take a while and the model files require several GB. The API listens only on `127.0.0.1:8000`; MCP listens only on `127.0.0.1:8001`.

```powershell
docker compose down
```

The named volumes preserve the model and index. `docker compose down -v` deletes those volumes and requires a fresh download and index.

Ollama keeps the chat and embedding models loaded for 30 minutes after use to reduce reload delays between questions. Request logs include stage timings and model names, but not question text or retrieved evidence:

```powershell
docker compose logs -f api ollama
```

The default local model runs on CPU unless Docker Desktop exposes a supported GPU. CPU generation speed is hardware-dependent; changing model size can affect answer quality and should be checked against the evaluation set.

## Local development and tests

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.lock -r requirements-dev.lock
python -m pip install -e . --no-deps
Copy-Item .env.example .env
pytest
ruff check .
```

If running the API outside Docker, set `OLLAMA_URL=http://localhost:11434`, start Ollama separately, and pull the two configured models. Otherwise use Docker Compose.

## API

`POST /ask` requires `X-API-Key` (or `Authorization: Bearer ...`).

```powershell
Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8000/ask `
  -Headers @{"X-API-Key"="hr_key"} `
  -ContentType "application/json" `
  -Body '{"question":"How many days of annual leave do employees get?"}'
```

Example response:

```json
{
  "answer": "Full-time employees receive 24 days of paid annual leave per calendar year.",
  "citations": [
    {
      "title": "Leave Policy",
      "section": "Annual Leave",
      "doc_id": "hr-leave-policy",
      "date": "2026-01-15",
      "version": "2.0"
    }
  ],
  "retrieved": true
}
```

Known, unknown, and revoked keys all receive the same `401` response. A valid user asking for missing or restricted knowledge receives HTTP 200 with exactly `"I don't know."` and an empty citation list.

## MCP

Connect a Streamable HTTP MCP client to `http://127.0.0.1:8001/mcp` and configure the `X-API-Key` request header. For example, use the training key value `general_key` for the general team.

Tools:

- `search_knowledge(query)`: searches only the caller's visible documents.
- `get_document_section(doc_id, section)`: fetches a visible section. Restricted and nonexistent sections return the same generic MCP error.
- `list_sources()`: lists only current visible sources.

The MCP transport rejects missing, invalid, and revoked keys with HTTP 401 before tool dispatch. Team and role are not tool parameters.

## Demo credentials and production warning

`.env.example` contains the assessment's simple `hr_key`, `finance_key`, and `general_key` demo credentials. They are intentionally for local training only and must be replaced with random, secret values before any deployment beyond localhost. Never commit `.env` or production API keys.

Teams can be mapped via `API_KEYS_JSON`, for example:

```text
API_KEYS_JSON={"random-hr-secret":"hr","random-finance-secret":"finance","random-general-secret":"general"}
REVOKED_API_KEYS=["old-secret"]
```

## Knowledge and evaluation data

- `knowledge/` contains only the 12 supplied source documents. It is the only directory indexed.
- `evaluation/test_questions_all.md` contains the question set and answer key. It is never ingested.
- Current sources visible by team: general 5, finance 8, HR 8 (Leave Policy v2 only).
- `evaluation/run_evaluation.py` scores questions against the running API. See `evaluation/results.md`.
- `evaluation/chunking_experiment.py` compares chapter and subsection chunking for questions 15-35; append its measured table with `--append-report`.

## Architecture

```mermaid
flowchart TD
    U[Employee / MCP client] --> A[API key authentication]
    A -->|team from key| R[Route question]
    R --> S[Team-filtered retrieval]
    S --> E[Evidence sufficiency check]
    E -->|sufficient| G[Grounded answer + validated citations]
    E -->|insufficient, first attempt| W[Rewrite query once]
    W --> S
    E -->|still insufficient| N["I don't know."]
    S --> V[(Persistent SQLite vector index)]
    V --> D[Current section-level chunks]
```

Source diagram: [`docs/graph.mmd`](docs/graph.mmd).
Recording walkthrough: [`docs/demo-script.md`](docs/demo-script.md).

## Security boundaries and limitations

- Authorization filters are applied to the database rows before similarity scoring; prompts do not grant access.
- The default development keys and model settings are not production secrets/configuration.
- Audit entries include user queries because the requirement asks to log them. Queries are truncated and simple key-like values are redacted; retrieved document bodies are never logged.
- Model answers can still be wrong. Run the full evaluation and inspect borderline answers/citations before submission.
- The automated answer scorer checks required-word coverage and citation terms; it is an evaluation aid, not a formal semantic judge.
