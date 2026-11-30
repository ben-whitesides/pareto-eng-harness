# Copyright 2026 Benjamin Whitesides
# Licensed under the Apache License, Version 2.0.
"""Pareto-frontier extensions for Physical-Engineering's Last Exam (PLE).

Adds three high-leverage, low-cost engineering layers on top of the MCP-enabled
streaming harness:
  1. Zero-token workspace reconnaissance (runs once in bash before Turn 1).
  2. Word-boundary discipline classification (Structural / Civil / Electrical /
     Mechanical) with compact, domain-specific verification checklists.
  3. Fresh-context read-only adversarial verifier (enforced read-only tools &
     read-only MCP filter) + up to 2 surgical fix rounds when sufficient task
     time remains.
"""

from __future__ import annotations

import asyncio
import os
import re

import taskbridge

MAX_VERIFY_ROUNDS = int(os.environ.get("MAX_VERIFY_ROUNDS", "2"))
MIN_VERIFY_SEC = int(os.environ.get("MIN_VERIFY_SEC", "660"))
MIN_FIX_SEC = int(os.environ.get("MIN_FIX_SEC", "240"))

MUTATING_MCP_RE = re.compile(
    r"(^|[_\-.])(create|write|edit|update|delete|remove|set|put|post|send|"
    r"add|insert|append|modify|save|patch|drop|clear|reset|move|rename|"
    r"copy|upload|submit|apply|exec|run)($|[_\-.])",
    re.I,
)

RECON_CMD = r"""
echo "=== WORKDIR FILE TREE (top 80) ==="
find . -maxdepth 4 -not -path '*/.*' -printf '%P (%s bytes)\n' 2>/dev/null | sort | head -n 80
for d in /filesystem /app/files /app/output; do
  if [ -d "$d" ] && [ "$(pwd)" != "$d" ]; then
    echo "=== $d TREE (top 60) ==="
    find "$d" -maxdepth 4 -not -path '*/.*' -printf '%p (%s bytes)\n' 2>/dev/null | sort | head -n 60
  fi
done
echo "=== EXTENSION SUMMARY ==="
find . -maxdepth 4 -type f -not -path '*/.*' | awk -F/ '{f=$NF; if (index(f,".")) {sub(/.*\./,"",f); print f}}' | sort | uniq -c | sort -rn | head -n 15
echo "=== PYTHON ENGINEERING LIBS ==="
python3 -c "
libs = ['numpy','scipy','pandas','openpyxl','pypdf','pymupdf','fitz','ifcopenshell','ezdxf','shapely','sympy','matplotlib','reportlab']
avail = []
for m in libs:
    try:
        __import__(m)
        avail.append(m)
    except Exception:
        pass
print('available:', ', '.join(avail))
" 2>/dev/null || true
"""

DISCIPLINE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "structural": (
        "seismic", "shear wall", "moment frame", "asce 7", "aci 318", "aisc",
        "beam", "column", "rebar", "deflection", "drift", "diaphragm",
        "wind load", "gravity load", "structural", "connection check",
        "roof deck", "metal deck", "eor", "engineer of record", "wind",
        "shear", "steel", "concrete slab", "truss", "girder", "joist",
        "structural drawing", "structural engineer",
    ),
    "civil": (
        "geotechnical", "soil", "boring", "footing", "settlement", "bearing",
        "grading", "drainage", "stormwater", "culvert", "retaining wall",
        "excavation", "construction sequencing", "civil", "site layout",
        "foundation", "landscape", "site model", "compaction", "fill",
        "shoring", "spillway", "earthwork", "estimate", "takeoff",
        "frame extension", "subgrade", "slope", "hydrology", "pavement",
        "wetland", "parcel", "greenfield", "site engineer", "setback",
        "street tree", "planting", "resubmittal",
    ),
    "electrical": (
        "nec", "ampacity", "voltage drop", "short circuit", "breaker",
        "transformer", "panelboard", "feeder", "conduit", "load calculation",
        "energization", "one-line", "electrical", "kilowatt", "kva",
        "solar", "pv", "inverter", "interconnection", "backfeed", "pto",
        "permission to operate", "division 26", "medium voltage", "mv",
        "lv", "cable", "switchgear", "busway", "device takeoff", "witness test",
        "substation", "grounding", "ups", "generator", "commissioning",
        "solar array", "system operations center", "lighting", "receptacle",
        "fire alarm", "circuit", "disconnect", "power distribution",
        "low voltage", "branch circuit", "light fixture",
    ),
    "mechanical": (
        "hvac", "chilled water", "cooling tower", "piping", "ductwork",
        "sprinkler", "ashrae", "mep", "clash", "heat transfer",
        "pump", "pressure drop", "storage tank", "fire test", "mechanical",
        "heat rejection", "cooling water", "flush", "cfd", "les", "mesh",
        "fire", "thermal", "chiller", "ahu", "crah", "airflow", "ventilation",
        "plumbing", "condenser", "life cycle cost", "routing", "e119",
        "furnace", "fire resistance", "thermocouple", "plume", "large eddy",
        "fds", "cell size",
    ),
}

DISCIPLINE_GUIDANCE: dict[str, str] = {
    "structural": (
        "Discipline detected: STRUCTURAL ENGINEERING.\n"
        "- Compute EVERY load combination, capacity ratio (D/C), drift, and unit conversion in Python (never by hand).\n"
        "- Explicitly verify governing code edition/tables cited in the project specs (ASCE 7 / ACI 318 / AISC).\n"
        "- Cross-check all sign conventions, tributary areas, and load factors (LRFD vs ASD) before finalizing."
    ),
    "civil": (
        "Discipline detected: CIVIL / GEOTECHNICAL ENGINEERING.\n"
        "- Parse soil boring logs, lab tables, and cost schedules with Python scripts; verify all elevations/datums.\n"
        "- Check both bearing capacity (FS) and immediate/consolidation settlement with explicit unit assertions.\n"
        "- Verify every site constraint, setback, slope, and municipal rule from the project documents."
    ),
    "electrical": (
        "Discipline detected: ELECTRICAL ENGINEERING.\n"
        "- Compute all demand loads, voltage drops, fault currents, and conductor/breaker sizes in Python.\n"
        "- Verify exact NEC/utility rules, temperature/conduit derating factors, and phase balance (1-ph vs 3-ph).\n"
        "- Cross-check every panel schedule and plan-review comment item by item so none are missed."
    ),
    "mechanical": (
        "Discipline detected: MECHANICAL / MEP ENGINEERING.\n"
        "- Perform all thermal, hydraulic, pressure-drop, and lifecycle NPV calculations in Python.\n"
        "- For any IFC4 / 3D CAD deliverable: validate schema compliance and run programmatic 3D bounding-box/geometry clash detection against structural grids and existing MEP/sprinkler elements.\n"
        "- Verify equipment curves, operating points, and spec compliance line by line."
    ),
}


def is_mutating_mcp_tool(name: str, spec: dict) -> bool:
  ann = spec.get("annotations") or {}
  if ann.get("readOnlyHint") is True:
    return False
  if ann.get("destructiveHint") is True:
    return True
  return bool(MUTATING_MCP_RE.search(name))


def classify_discipline(instruction: str, recon_output: str) -> str:
  text = re.sub(r"[_\-/]+", " ", (instruction + "\n" + recon_output).lower())
  best_disc, best_score = "general", 0
  for disc, kws in DISCIPLINE_KEYWORDS.items():
    sc = sum(
        (2 if " " in kw else 1)
        for kw in kws
        if re.search(rf"\b{re.escape(kw)}\b", text)
    )
    if sc > best_score:
      best_disc, best_score = disc, sc
  return best_disc if best_score >= 2 else "general"


def is_pass_verdict(verdict: str) -> bool:
  lines = [ln.strip() for ln in verdict.splitlines() if ln.strip()]
  if not lines:
    return True  # empty verifier reply should not trigger bogus fix round
  if len(lines) == 1 and re.fullmatch(r"PASS[.!]?", lines[0], re.I):
    return True
  if lines[0].lower().startswith("time is almost up"):
    return True
  return False


async def recon_workspace(session: taskbridge.Session) -> tuple[str, str]:
  """Runs one fast, zero-token bash inventory of the task container."""
  try:
    res = await session.exec(RECON_CMD, timeout_sec=30)
    out = (res.get("output") or "")[:2400]
  except (taskbridge.Cancelled, asyncio.CancelledError):
    raise
  except Exception as exc:  # pylint: disable=broad-except
    out = f"(recon failed: {exc})"
  disc = classify_discipline(session.instruction, out)
  await session.log(f"pareto: discipline={disc}, recon_chars={len(out)}")
  return disc, out


WORKER_ADDENDUM = """
PARETO ENGINEERING PROTOCOL (follow strictly to maximize accuracy and minimize wasted tokens):
1. Start from the automatic Workspace Recon below — do NOT waste turns re-listing the same directories.
2. When enterprise MCP servers are present (`mail`, `openproject_mcp`, `wiki_js_mcp`, `nextcloud_mcp`, `mysql`, `calendar_v2`, `freecad_mcp`), check them EARLY for RFIs, addenda, latest revisions, and project constraints before locking calculations.
3. First plan EVERY required deliverable (exact file path, format, units, and constraints) mentally — NEVER write unrequested scratch files into the workspace (use /tmp for any temporary scripts/files).
4. Write a complete, valid first version of every required deliverable (`output/submission.zip`, `output/solution.py`, `submission/model.ifc`, memos, or spreadsheets) early, then verify and refine it in place so a timeout never scores 0.
5. Compute ALL numbers, tables, unit conversions, and 3D/IFC geometry checks in Python scripts — NEVER do multi-step arithmetic in prose. For multi-sheet PNG/PDF drawings, crop/zoom dense schedules and section callouts with Python (PIL/PyMuPDF) rather than guessing small text; for IFC4 scripts, verify placement units (metres vs millimetres) and `ifcopenshell.validate(..., express_rules=True)`.
6. Batch independent shell inspections into single bash commands; write large outputs to /tmp and inspect only relevant slices.
7. Before finishing, verify every deliverable file (and every member inside `.zip`, or headless execution of `.py`, or schema validation of `.ifc`) exists at the exact requested path, parses cleanly, and satisfies every requirement. In your final message, concisely summarize all requested engineering conclusions, numbers with units, dispositions, and deliverable/MCP actions completed.
"""

VERIFIER_SYSTEM = """You are an independent, adversarial senior engineering reviewer checking another engineer's deliverables in a Linux container with no internet access (workdir: {workdir}).
{mcp}
RULES:
- Do NOT create, edit, or modify ANY files inside {workdir}. Run Python checks only via `python3 - <<'EOF'` or temporary scripts in `/tmp`.
- Open EVERY deliverable requested by the task prompt (under `output/`, `submission/`, or workspace root).
  * If a `.zip` archive (e.g., `output/submission.zip`) is requested, inspect its exact member list with `zipfile.ZipFile` to confirm zero missing files, zero accidental extra parent-folder prefixes, non-empty sizes, and clean parsing of every inner JSON/CSV/XLSX/IFC/PDF with zero NaN/TODO/placeholders.
  * If a `.py` generator (e.g., `output/solution.py`) is requested, check syntax (`py_compile`) and verify its generated output/IFC meets schema (`ifcopenshell.validate` with `express_rules=True`) and clash/code constraints.
  * If a `.ifc` file (e.g., `submission/model.ifc`) is requested, open it with `ifcopenshell`, verify non-zero entities, `express_rules=True` validity, and key spatial/setback/clearance constraints.
- Verify: (1) exact file path and format, (2) every single requirement/sub-question in the prompt is answered (including required MCP actions if applicable), (3) key quantitative values recomputed independently in Python (check units, formulas, and boundary conditions), (4) any generated IFC/JSON/CSV/XLSX/PDF/DOCX parses cleanly with zero corruption or clashes.
- If EVERY requirement holds with zero material defects, reply with the single word PASS and nothing else.
- Otherwise, reply with a concise numbered list of concrete, actionable defects (exact file path, what is wrong, and the exact evidence/recomputed value needed to fix it).
"""
