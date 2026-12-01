# pareto-eng-harness

An open-source (Apache-2.0), model-agnostic agent harness for **Physical-Engineering's Last Exam (PLE)** engineered to maximize accuracy per dollar along the Stage 2 score-vs-cost Pareto frontier.

## Architecture

Built on the official PLE WebSocket protocol (`taskbridge.py`) and streaming OpenAI-compatible / Responses API transport (`serve.py`), `pareto-eng-harness` adds five lightweight, high-leverage engineering layers (`pareto_ext.py` + `serve.py`):

```mermaid
flowchart TD
    A["Task Start (PLE serve WebSocket)"] --> B["1. Zero-Token POSIX Recon\n(Python libs + extension summary FIRST, then workspace trees)"]
    B --> C["2. Word-Boundary Discipline Router\n(Structural / Civil / Electrical / Mechanical)"]
    C --> D["3. Cache-Stable Worker Loop + Multimodal Vision\n(inspect_image tool, COMPACT=130k, COOLDOWN=8,\nDIRECT_MCP=20k, Stall Breaker)"]
    D --> E["4. Zero-Token Deliverable Preflight\n(zip/xlsx/docx/csv/json/py/ifc/pdf integrity at $0 LLM cost)"]
    E -- "Mechanical defects found" --> F["Targeted Worker Fix ($0 verifier cost) + Re-check"]
    E -- "Clean" --> G{"Turns >= 4 & Time >= 540s?"}
    F --> G
    G -- "No" --> J["Return Preserved Best Summary & Deliverables"]
    G -- "Yes" --> H["5. Fresh-Context Verifier (max_turns=8)\n(write/edit removed + fail-closed read-only MCP allowlist;\nPASS / DEFECTS / INCONCLUSIVE)"]
    H -- "PASS or INCONCLUSIVE" --> J
    H -- "DEFECTS & Time >= 240s" --> I["Surgical Worker Fix (best_summary protected)"]
    I --> J
```

### 1. Zero-Token POSIX Workspace Recon (`recon_workspace`)
Before Turn 1, executes a single deterministic POSIX container inventory (`PYTHONDONTWRITEBYTECODE=1`) printing installed engineering libraries (`numpy`, `scipy`, `pandas`, `openpyxl`, `pypdf`, `pymupdf`, `ifcopenshell`, `ezdxf`, `shapely`, `sympy`, `matplotlib`, `reportlab`, `PIL`) and extension summaries **first** (so the `2,400`-char cap never truncates them), followed by deduplicated `.`, `/filesystem`, `/app/files`, and `/app/output` trees.

### 2. Word-Boundary Engineering Discipline Router (`classify_discipline`)
Hyphen/underscore-normalized weighted regex classification over standard engineering vocabulary (`structural`, `civil`, `electrical`, `mechanical`, or `general`), injecting concise domain verification checklists.

### 3. On-Demand Multimodal Drawing Inspection (`inspect_image`)
Provides a built-in read-only `inspect_image(path, question)` tool that reads PNG/JPEG/WEBP drawing sheets (or PIL zoom crops in `/tmp`) and executes a fresh-context multimodal call against the declared model endpoint, returning compact extracted dimensions/schedules to the main conversation without bloating the 100-turn history with raw base64 image payloads.

### 3. Cache-Stable Context Discipline & Stall Breaker (`serve.py`)
- **KV-Cache-Preserving Compaction:** `COMPACT_AT_TOKENS=130000`, `COMPACT_COOLDOWN_TURNS=8` (`1.35x` emergency override), tool-schema-aware token estimation, `>2000`-char trim threshold with **head+tail (`250+250`)** preservation so exit codes and computed results survive compaction.
- **MCP Schema Budget:** `DIRECT_MCP_CHARS=20000` automatically switches large 8–13 server enterprise workspaces to compact `MCP_CATALOG` + on-demand `find_mcp`, avoiding repeated multi-thousand-token schema re-billing every turn.
- **Append-Only Tool-Loop Stall Breaker:** Tracks the last 8 `(tool, args)` fingerprints and appends a cache-safe nudge if the agent repeats the exact same call `3+` times.
- **Governing-Revision & Early-Checkpoint Mandate:** Directs the worker to reconcile dates, revision letters, addenda, and enterprise MCP servers early before locking calculations.

### 4. Zero-Token Deterministic Deliverable Preflight (`preflight_deliverables`)
Runs a fast, `PYTHONDONTWRITEBYTECODE=1` integrity scan over `output/` and `submission/` before spending any LLM verification tokens:
- **`.zip`:** Non-empty members, OS junk detection, accidental wrapper-folder detection (`staging/`, `output/`, `submission/`), plus inner `.json`/`.csv`/`.xlsx`/`.docx` inspection.
- **`.xlsx`:** Stdlib XML inspection catching Excel formula errors (`#REF!`, `#DIV/0!`, `#VALUE!`, `#NAME?`, `#N/A`, `#NUM!`) and uncached `<f>` formula cells (`data_only=True` → `None`).
- **`.docx` / `.csv` / `.json` / `.py` / `.ifc` / `.pdf`:** Catches empty stubs, `TODO`/`TBD`/`FIXME`/`[INSERT`/`NaN`/`inf` placeholders, Python syntax errors (`ast.parse`, zero `__pycache__`), tiny/corrupt PDFs, and empty IFC models.

### 5. Fresh-Context Adversarial Verifier (`solve` + `pareto_ext.py`)
Runs only on non-trivial tasks (`>= 4` worker turns) when remaining wall-clock budget covers both review and repair (`MIN_VERIFY_SEC + MIN_FIX_SEC = 540s`), capped at `max_turns=8`:
- **Tool Registration Hardening:** Removes `write_file`/`edit_file` and applies a fail-closed leading-verb read-only MCP allowlist (`destructiveHint` always wins; blocks mutating compounds like `search_and_replace` or `executeQuery`) across both direct registrations and `MCP_CATALOG`/`find_mcp()`.
- **3-State Verdict & Summary Protection:** Clears `session.final_message` during review (restored in `finally`), classifies replies into `PASS` / `DEFECTS` / `INCONCLUSIVE` (catching bulleted/prose defects even after a leading `PASS` line), and protects `best_summary` across fix rounds.

## Configuration (`submission.yaml`)

| Variable | Value | Purpose |
|---|---|---|
| `model_api` | `google-cloud/gemini-4-neon` | Target Stage 2 model |
| `COMPACT_AT_TOKENS` | `130000` | Cache-stable compaction threshold |
| `COMPACT_COOLDOWN_TURNS` | `8` | Minimum turns between soft compactions |
| `TOOL_RESULT_CHARS` | `12000` | Per-tool ingest clip ceiling |
| `KEEP_RECENT_RESULTS` | `6` | Uncompacted recent tool results |
| `DIRECT_MCP_CHARS` | `20000` | Threshold before switching to `MCP_CATALOG` |
| `MAX_VERIFY_ROUNDS` | `1` | Max LLM verification rounds |
| `MIN_VERIFY_SEC` / `MIN_FIX_SEC` | `300` / `240` | Reserved review + repair wall-clock budget |

## Files

| File | Purpose |
|---|---|
| `submission.yaml` | PLE submission manifest (`model_api`, build/serve commands, tuned defaults) |
| `serve.py` | Main agent loop, MCP bridge, hysteresis compaction, stall breaker, and verifier orchestration |
| `pareto_ext.py` | Zero-token recon, discipline router, preflight checks, MCP allowlist, and 3-state verdict classifier |
| `taskbridge.py` | Official PLE WebSocket serve protocol implementation |
| `requirements.txt` | Pinned Python runtime dependencies (`openai`, `websockets`) |
| `LICENSE` | Apache License 2.0 |

## Validation & Local Build

```bash
cd ../ple
uv run python -m kit check ../pareto-eng-harness --env-file local.env
```
