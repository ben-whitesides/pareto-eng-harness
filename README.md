# pareto-eng-harness

An open-source (Apache-2.0) agent harness for **Physical-Engineering's Last Exam (PLE)** designed to maximize solution accuracy per dollar along the Stage 2 score-vs-cost Pareto frontier.

## Architecture

Built on the official PLE `serve` WebSocket protocol (`taskbridge.py`) and OpenAI-compatible model transport (`serve.py`), `pareto-eng-harness` adds four lightweight, model-agnostic layers in `pareto_ext.py`:

1. **Zero-Token Automatic Workspace Recon (`recon_workspace`)**
   Before the first LLM turn, the harness runs a single deterministic container inspection across `.`, `/filesystem`, and `/app/output`, plus installed engineering Python libraries (`numpy`, `scipy`, `sympy`, `pandas`, `ezdxf`, `ifcopenshell`, `shapely`, `trimesh`, `matplotlib`). The compact digest is injected into the opening prompt, eliminating 2–4 wasted exploratory turns and tokens on every task.

2. **Discipline-Aware Engineering Router (`classify_discipline`)**
   Uses word-boundary pattern matching over the task brief and workspace file types to classify tasks into `structural`, `civil`, `electrical`, `mechanical`, or `general`, injecting concise domain verification checklists (load combinations, units, governing codes, boundary conditions, output schema checks).

3. **Fresh-Context Read-Only Adversarial Verifier (`run_adversarial_verifier`)**
   Once the worker agent produces a final answer (and when remaining wall-clock budget exceeds `MIN_VERIFY_SEC`), a fresh-context verifier inspects the actual workspace files and deliverables using **read-only tools only** (`read_file`, read-only `bash` inspection, and non-mutating MCP tools via `is_mutating_mcp_tool`). If concrete defects are found and at least `MIN_FIX_SEC` remain, the worker gets up to `MAX_VERIFY_ROUNDS` targeted fix rounds without overwriting `final_message` during verification.

4. **Pareto Cost & Context Discipline**
   - Token compaction threshold tuned via `COMPACT_AT_TOKENS` (`120000` default).
   - Strict `is_pass_verdict()` parsing so ambiguous verifier replies never silently pass.
   - Deadline-aware phase guards (`MIN_VERIFY_SEC`, `MIN_FIX_SEC`) so verification never starves final answer delivery.

## Files

| File | Purpose |
|---|---|
| `submission.yaml` | PLE submission manifest (`model_api`, build/serve commands, environment defaults) |
| `serve.py` | Main agent loop, container/MCP tool bridge, compaction, and verifier orchestration |
| `pareto_ext.py` | Zero-token workspace recon, discipline router, mutating-MCP filter, and verifier helpers |
| `taskbridge.py` | Official PLE WebSocket serve protocol implementation |
| `requirements.txt` | Pinned Python runtime dependencies (`openai`, `websockets`) |
| `LICENSE` | Apache License 2.0 |

## Validation & Local Build

```bash
cd ../ple
uv run python -m kit validate ../pareto-harness
uv run python -m kit build ../pareto-harness
```
