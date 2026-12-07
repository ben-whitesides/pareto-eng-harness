# Copyright 2026 Benjamin Whitesides
# Licensed under the Apache License, Version 2.0.
"""Pareto-frontier extensions for Physical-Engineering's Last Exam (PLE).

Adds four high-leverage, cost-disciplined engineering layers on top of the
MCP-enabled streaming harness:
  1. Zero-token POSIX workspace reconnaissance (libs + extensions first,
     followed by workspace trees) before Turn 1.
  2. Word-boundary discipline classification (Structural / Civil / Electrical /
     Mechanical) with compact, domain-specific verification checklists.
  3. Zero-token deterministic deliverable preflight (zip/py/ifc/json/csv/xlsx
     integrity checks with PYTHONDONTWRITEBYTECODE=1) before any LLM review.
  4. Fresh-context read-only adversarial verifier (strict read-only MCP
     allowlist, turn cap, PASS/DEFECTS/INCONCLUSIVE parsing, and preserved
     worker summary across surgical fix rounds).
"""

from __future__ import annotations

import asyncio
import os
import re

import taskbridge

MAX_VERIFY_ROUNDS = int(os.environ.get("MAX_VERIFY_ROUNDS", "1"))
MIN_VERIFY_SEC = int(os.environ.get("MIN_VERIFY_SEC", "300"))
MIN_FIX_SEC = int(os.environ.get("MIN_FIX_SEC", "240"))
MIN_VERIFY_WORKER_TURNS = int(os.environ.get("MIN_VERIFY_WORKER_TURNS", "4"))
VERIFIER_MAX_TURNS = int(os.environ.get("VERIFIER_MAX_TURNS", "8"))

READONLY_MCP_VERBS = frozenset({
    "read", "get", "list", "search", "find", "fetch", "describe", "inspect",
    "show", "count", "view", "check", "stat", "status", "info", "schema",
    "lookup", "ping", "health", "cat", "head", "tail", "ls", "dir", "tree",
})

MUTATING_MCP_VERBS = frozenset({
    "create", "write", "edit", "update", "delete", "remove", "set", "put",
    "post", "send", "add", "insert", "append", "modify", "save", "patch",
    "drop", "clear", "reset", "move", "rename", "copy", "upload", "submit",
    "apply", "exec", "execute", "run", "query", "sql", "commit", "merge",
    "publish", "reply", "assign", "schedule", "book", "cancel", "close",
    "export", "import", "render", "mkdir", "rm", "mv", "cp", "chmod",
    "replace", "overwrite", "truncate", "purge", "flush", "sync", "trigger",
    "invoke", "eval", "build", "install", "uninstall", "start", "stop",
    "restart", "kill", "lock", "unlock", "approve", "reject",
})

RECON_CMD = r"""
echo "=== PYTHON ENGINEERING LIBS ==="
PYTHONDONTWRITEBYTECODE=1 python3 -c "
libs = ['numpy','scipy','pandas','openpyxl','pypdf','pymupdf','fitz','ifcopenshell','ezdxf','shapely','sympy','matplotlib','reportlab','PIL']
avail = []
for m in libs:
    try:
        __import__(m)
        avail.append(m)
    except Exception:
        pass
print('available:', ', '.join(avail))
" 2>/dev/null || true
echo "=== EXTENSION SUMMARY ==="
find . -maxdepth 4 -type f ! -path '*/.*' 2>/dev/null | awk -F/ '{f=$NF; if (index(f,".")) {sub(/.*\./,"",f); print f}}' | sort | uniq -c | sort -rn | head -n 15
echo "=== SCHEMA PEEK (XLSX sheets & CSV headers) ==="
PYTHONDONTWRITEBYTECODE=1 python3 -c "
import csv, pathlib, xml.etree.ElementTree as ET, zipfile
hits = []
for p in sorted(pathlib.Path('.').rglob('*')):
    if len(hits) >= 10:
        break
    if not p.is_file() or any(part.startswith('.') or part in ('__pycache__', 'output', 'submission') for part in p.parts) or len(p.parts) > 5:
        continue
    ext = p.suffix.lower()
    if ext == '.xlsx' and p.stat().st_size < 10_000_000:
        try:
            with zipfile.ZipFile(p, 'r') as zf:
                if 'xl/workbook.xml' in zf.namelist():
                    root = ET.fromstring(zf.read('xl/workbook.xml'))
                    sh = [el.attrib.get('name', '') for el in root.iter() if el.tag.endswith('}sheet') or el.tag == 'sheet']
                    if sh:
                        hits.append(f'{p}: sheets={sh[:8]}')
        except Exception:
            pass
    elif ext == '.csv' and p.stat().st_size < 5_000_000:
        try:
            with p.open('r', encoding='utf-8', errors='replace', newline='') as f:
                hdr = next(csv.reader(f), [])
            if hdr:
                hits.append(f'{p}: cols={hdr[:10]}')
        except Exception:
            pass
for h in hits:
    print(h[:140])
" 2>/dev/null || true
echo "=== WORKDIR FILE TREE (top 60) ==="
find . -maxdepth 4 ! -path '*/.*' 2>/dev/null | sort | head -n 60
PWD_CUR="$(pwd)"
for d in /filesystem /app/files /app/output; do
  case "$PWD_CUR" in
    "$d"|"$d"/*) continue ;;
  esac
  if [ -d "$d" ]; then
    echo "=== $d TREE (top 40) ==="
    find "$d" -maxdepth 4 ! -path '*/.*' 2>/dev/null | sort | head -n 40
  fi
done
"""

PREFLIGHT_CMD = r"""
PYTHONDONTWRITEBYTECODE=1 python3 - <<'PY'
import ast, csv, io, json, os, pathlib, re, xml.etree.ElementTree as ET, zipfile

defects = []
checked = 0
EXCEL_ERR_RE = re.compile(r"#(REF!|DIV/0!|VALUE!|NAME\?|N/A|NUM!)")
PLACEHOLDER_RE = re.compile(r"\b(TODO|TBD|FIXME|NaN)\b|\[INSERT\b", re.I)
CSV_BAD_CELL_RE = re.compile(r"^(nan|inf|-inf|infinity|todo|tbd|fixme)$", re.I)
SUSPECT_ZIP_PREFIXES = {"output", "submission", "staging", "tmp", "work", "files"}

def check_csv_text(label, raw):
    try:
        rows = list(csv.reader(io.StringIO(raw)))
        if len(rows) < 2:
            defects.append(f"{label}: CSV has fewer than 2 rows ({len(rows)})")
            return
        bad_cells = 0
        for row in rows[1:2000]:
            for cell in row:
                if CSV_BAD_CELL_RE.match(cell.strip()):
                    bad_cells += 1
        if bad_cells > 0:
            defects.append(f"{label}: CSV contains {bad_cells} NaN/inf/TODO/TBD cell(s)")
    except Exception as exc:
        defects.append(f"{label}: CSV parse error ({exc})")

def check_xlsx_bytes(label, data):
    try:
        with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
            sheets = [n for n in zf.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")]
            if not sheets:
                defects.append(f"{label}: workbook has no worksheets")
                return
            uncached_f = 0
            err_hits = set()
            for sh in sheets[:15]:
                root = ET.fromstring(zf.read(sh))
                for c in root.iter():
                    if c.tag.endswith("}c") or c.tag == "c":
                        has_f = False
                        has_v = False
                        for ch in c:
                            if ch.tag.endswith("}f") or ch.tag == "f":
                                has_f = True
                            elif ch.tag.endswith("}v") or ch.tag == "v":
                                txt = (ch.text or "").strip()
                                if txt:
                                    has_v = True
                                    m = EXCEL_ERR_RE.search(txt)
                                    if m:
                                        err_hits.add(m.group(0))
                        if has_f and not has_v:
                            uncached_f += 1
            if err_hits:
                defects.append(f"{label}: Excel formula errors found: {sorted(err_hits)}")
            if uncached_f > 0:
                defects.append(f"{label}: {uncached_f} formula cell(s) have no cached value (recalculate via LibreOffice or write computed values so data_only=True readers do not get None)")
    except Exception as exc:
        defects.append(f"{label}: corrupt xlsx workbook ({exc})")

def check_docx_bytes(label, data):
    try:
        with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
            if "word/document.xml" not in zf.namelist():
                defects.append(f"{label}: corrupt docx (missing word/document.xml)")
                return
            root = ET.fromstring(zf.read("word/document.xml"))
            body = " ".join((t.text or "") for t in root.iter() if t.tag.endswith("}t") or t.tag == "t").strip()
            if len(body) < 40:
                defects.append(f"{label}: docx body text is empty or stub ({len(body)} chars)")
            elif PLACEHOLDER_RE.search(body):
                defects.append(f"{label}: docx contains TODO/TBD/FIXME/[INSERT/NaN placeholder")
    except Exception as exc:
        defects.append(f"{label}: corrupt docx document ({exc})")

SKIP_DIR_NAMES = {".git", "__pycache__", "library", "project", "node_modules", ".venv", "venv"}
roots = []
for cur_root, dirnames, _ in os.walk("."):
    rel_parts = pathlib.Path(cur_root).parts
    depth = 0 if cur_root == "." else len(rel_parts)
    dirnames[:] = [d for d in sorted(dirnames) if not d.startswith(".") and d not in SKIP_DIR_NAMES]
    for d in list(dirnames):
        if d.lower() in ("output", "submission"):
            roots.append(pathlib.Path(cur_root) / d)
            dirnames.remove(d)
    if depth >= 2:
        dirnames[:] = []

seen_files = []
for r in roots:
    if r.is_dir():
        for p in sorted(r.rglob("*")):
            if p.is_file() and not any(part.startswith(".") or part == "__pycache__" for part in p.parts):
                seen_files.append(p)

for p in seen_files[:40]:
    checked += 1
    sz = p.stat().st_size
    if sz == 0:
        defects.append(f"{p}: file is 0 bytes (empty deliverable)")
        continue
    ext = p.suffix.lower()
    if ext == ".zip":
        try:
            with zipfile.ZipFile(p, "r") as zf:
                infos = zf.infolist()
                if not infos:
                    defects.append(f"{p}: zip archive has 0 members")
                    continue
                top_dirs = {info.filename.split("/", 1)[0] for info in infos if "/" in info.filename and not info.filename.startswith("__MACOSX/")}
                has_root_files = any("/" not in info.filename for info in infos if not info.is_dir())
                if not has_root_files and len(top_dirs) == 1:
                    only_dir = next(iter(top_dirs))
                    if only_dir.lower() in SUSPECT_ZIP_PREFIXES:
                        defects.append(f"{p}: all members are nested inside wrapper folder {only_dir + '/'!r} — verify flat zip paths are expected")
                for info in infos:
                    if "__MACOSX/" in info.filename or info.filename.endswith(".DS_Store"):
                        defects.append(f"{p}: contains OS junk member {info.filename!r}")
                    elif not info.is_dir() and info.file_size == 0:
                        defects.append(f"{p}: member {info.filename!r} is 0 bytes")
                    elif info.filename.lower().endswith(".json") and info.file_size < 5_000_000:
                        raw = zf.read(info.filename).decode("utf-8", errors="replace")
                        try:
                            json.loads(raw)
                        except Exception as exc:
                            defects.append(f"{p}:{info.filename}: invalid JSON ({exc})")
                        if PLACEHOLDER_RE.search(raw):
                            defects.append(f"{p}:{info.filename}: contains TODO/TBD/FIXME/NaN placeholder")
                    elif info.filename.lower().endswith(".csv") and info.file_size < 5_000_000:
                        check_csv_text(f"{p}:{info.filename}", zf.read(info.filename).decode("utf-8", errors="replace"))
                    elif info.filename.lower().endswith(".xlsx") and info.file_size < 10_000_000:
                        check_xlsx_bytes(f"{p}:{info.filename}", zf.read(info.filename))
                    elif info.filename.lower().endswith(".docx") and info.file_size < 10_000_000:
                        check_docx_bytes(f"{p}:{info.filename}", zf.read(info.filename))
        except Exception as exc:
            defects.append(f"{p}: corrupt zip archive ({exc})")
    elif ext == ".py":
        try:
            ast.parse(p.read_text(encoding="utf-8", errors="replace"), filename=str(p))
        except SyntaxError as exc:
            defects.append(f"{p}: Python syntax error at line {exc.lineno}: {exc.msg}")
    elif ext == ".json" and sz < 5_000_000:
        raw = p.read_text(encoding="utf-8", errors="replace")
        try:
            json.loads(raw)
        except Exception as exc:
            defects.append(f"{p}: invalid JSON ({exc})")
        if PLACEHOLDER_RE.search(raw):
            defects.append(f"{p}: contains TODO/TBD/FIXME/NaN placeholder")
    elif ext == ".csv" and sz < 5_000_000:
        check_csv_text(str(p), p.read_text(encoding="utf-8", errors="replace"))
    elif ext == ".xlsx" and sz < 10_000_000:
        check_xlsx_bytes(str(p), p.read_bytes())
    elif ext == ".docx" and sz < 10_000_000:
        check_docx_bytes(str(p), p.read_bytes())
    elif ext == ".pptx":
        if not zipfile.is_zipfile(p):
            defects.append(f"{p}: corrupt OOXML archive (not a valid zip)")
    elif ext == ".pdf":
        with p.open("rb") as f:
            hdr = f.read(5)
        if hdr != b"%PDF-":
            defects.append(f"{p}: invalid PDF header ({hdr!r})")
        elif sz < 400:
            defects.append(f"{p}: PDF is suspiciously small ({sz} bytes)")
    elif ext == ".ifc":
        try:
            import ifcopenshell
            m = ifcopenshell.open(str(p))
            if len(list(m)) == 0:
                defects.append(f"{p}: IFC model contains 0 entities")
        except ImportError:
            pass
        except Exception as exc:
            defects.append(f"{p}: ifcopenshell failed to open IFC ({exc})")

print(json.dumps({"checked": checked, "defects": defects[:20]}))
PY
"""

DISCIPLINE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "structural": (
        "seismic", "shear wall", "moment frame", "asce 7", "aci 318", "aisc",
        "beam", "column", "rebar", "deflection", "drift", "diaphragm",
        "wind load", "gravity load", "structural", "connection check",
        "roof deck", "metal deck", "engineer of record", "wind",
        "shear", "steel", "concrete slab", "truss", "girder", "joist",
        "structural drawing", "structural engineer",
    ),
    "civil": (
        "geotechnical", "soil", "boring", "footing", "settlement", "bearing",
        "grading", "drainage", "stormwater", "culvert", "retaining wall",
        "excavation", "construction sequencing", "civil", "site layout",
        "foundation", "landscape", "compaction", "fill",
        "shoring", "spillway", "earthwork", "cost estimate",
        "subgrade", "slope", "hydrology", "pavement",
        "wetland", "parcel", "site engineer", "setback",
    ),
    "electrical": (
        "nec", "ampacity", "voltage drop", "short circuit", "breaker",
        "transformer", "panelboard", "feeder", "conduit", "load calculation",
        "energization", "one-line", "electrical", "kilowatt", "kva",
        "solar", "pv", "inverter", "interconnection", "backfeed",
        "medium voltage", "mv", "lv", "cable", "switchgear", "busway",
        "substation", "grounding", "ups", "generator", "commissioning",
        "lighting", "receptacle", "fire alarm", "circuit", "disconnect",
        "power distribution", "low voltage", "branch circuit", "light fixture",
    ),
    "mechanical": (
        "hvac", "chilled water", "cooling tower", "piping", "ductwork",
        "sprinkler", "ashrae", "mep", "clash", "heat transfer",
        "pump", "pressure drop", "storage tank", "mechanical",
        "heat rejection", "cooling water", "flush", "cfd", "les", "mesh",
        "fire", "thermal", "chiller", "ahu", "airflow", "ventilation",
        "plumbing", "condenser", "routing", "furnace", "fire resistance",
        "thermocouple", "large eddy", "fds",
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


def _tokenize_tool_name(name: str) -> list[str]:
  """Splits snake_case, kebab-case, dotted, and camelCase tool names."""
  # Drop server prefix if present (server__tool -> tool)
  base = name.split("__", 1)[-1]
  s = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", base)
  return [tok for tok in re.split(r"[^a-zA-Z0-9]+", s.lower()) if tok]


def is_mutating_mcp_tool(name: str, spec: dict) -> bool:
  """Strict read-only allowlist for verifier MCP access.

  Destructive hint always wins. Otherwise, a tool is allowed only if it has
  ZERO mutating verb tokens AND either `readOnlyHint is True` or its leading
  action token is in `READONLY_MCP_VERBS`. Unknown/ambiguous tools fail CLOSED.
  """
  ann = spec.get("annotations") or {}
  if ann.get("destructiveHint") is True:
    return True
  tok_list = _tokenize_tool_name(name)
  tokens = set(tok_list)
  if tokens & MUTATING_MCP_VERBS:
    return True
  if ann.get("readOnlyHint") is True:
    return False
  return not (tok_list and tok_list[0] in READONLY_MCP_VERBS)


def classify_discipline(instruction: str, recon_output: str) -> str:
  text = re.sub(r"[_\-/]+", " ", (instruction + "\n" + recon_output).lower())
  scores: list[tuple[int, str]] = []
  for disc, kws in DISCIPLINE_KEYWORDS.items():
    sc = sum(
        (2 if " " in kw else 1)
        for kw in kws
        if re.search(rf"\b{re.escape(kw)}\b", text)
    )
    scores.append((sc, disc))
  scores.sort(reverse=True)
  best_score, best_disc = scores[0]
  second_score = scores[1][0] if len(scores) > 1 else 0
  # Require a clear margin over the runner-up so multi-discipline tasks never
  # receive a mismatched single-discipline checklist.
  return best_disc if (best_score >= 2 and best_score >= second_score + 2) else "general"


def classify_verdict(verdict: str) -> str:
  """Classifies verifier output into PASS, DEFECTS, or INCONCLUSIVE."""
  lines = [ln.strip() for ln in verdict.splitlines() if ln.strip()]
  if not lines:
    return "INCONCLUSIVE"
  first_clean = re.sub(r"^[*#`\s]+|[*#`\s]+$", "", lines[0])
  first_low = first_clean.lower()
  if (
      first_low.startswith("time is almost up")
      or first_low.startswith("review turn budget reached")
      or re.match(r"^INCONCLUSIVE(?:\b|[.!\-—:])", first_clean, re.I)
  ):
    return "INCONCLUSIVE"
  defect_re = re.compile(
      r"(^\s*(?:1[\.\)]|[-*•]\s+\S)|\b(?:defect|missing|error|corrupt|fail(?:ed|s)?|incorrect|wrong|however|but\s+found)\b)",
      re.I | re.M,
  )
  # Check both remainder of first line after PASS and all subsequent lines
  m_pass = re.match(r"^PASS(?:ED)?(?:\b|[.!\-—:])(.*)$", first_clean, re.I)
  if m_pass:
    tail_first = m_pass.group(1).strip()
    rest = "\n".join(lines[1:])
    if not defect_re.search(tail_first) and not defect_re.search(rest):
      return "PASS"
  return "DEFECTS"


def is_pass_verdict(verdict: str) -> bool:
  return classify_verdict(verdict) == "PASS"


async def recon_workspace(session: taskbridge.Session) -> tuple[str, str]:
  """Runs one fast, zero-token bash inventory of the task container."""
  try:
    res = await session.exec(RECON_CMD, timeout_sec=30)
    raw = res.get("output") or ""
    if len(raw) > 2400:
      out = raw[:2360] + "\n[... recon truncated; list subdirs if needed ...]"
    else:
      out = raw
  except (taskbridge.Cancelled, asyncio.CancelledError):
    raise
  except Exception as exc:  # pylint: disable=broad-except
    out = f"(recon failed: {exc})"
  disc = classify_discipline(session.instruction, out)
  await session.log(f"pareto: discipline={disc}, recon_chars={len(out)}")
  return disc, out


async def preflight_deliverables(session: taskbridge.Session) -> list[str]:
  """Runs a zero-token mechanical integrity check on output/ and submission/."""
  import json as _json
  try:
    res = await session.exec(PREFLIGHT_CMD, timeout_sec=30)
    raw = (res.get("output") or "").strip().splitlines()
    if not raw:
      return []
    data = _json.loads(raw[-1])
    defects = list(data.get("defects") or [])
    await session.log(
        f"pareto: preflight checked={data.get('checked', 0)} defects={len(defects)}"
    )
    return defects
  except (taskbridge.Cancelled, asyncio.CancelledError):
    raise
  except Exception as exc:  # pylint: disable=broad-except
    await session.log(f"pareto: preflight skipped ({exc})")
    return []


WORKER_ADDENDUM = """
PARETO ENGINEERING PROTOCOL (follow strictly to maximize accuracy and minimize wasted tokens):
1. Start from the automatic Workspace Recon below — do NOT waste turns re-listing the same directories. Always verify exact file paths, Excel sheet names (`wb.sheetnames`), and CSV/JSON keys from the Schema Peek or a quick inspection before writing parsing code — never guess sheet or column names.
2. Check dates, revision letters, addenda, and any connected MCP servers (email, issue trackers, wikis, file servers, databases, CAD) EARLY to identify the governing/latest revision and any cutoff date before locking calculations — never use superseded numbers.
3. First plan EVERY required deliverable (exact file path, format, units, and constraints) mentally — NEVER write unrequested scratch files into the workspace (use /tmp for any temporary scripts/files).
4. Write a complete, valid first version of every requested deliverable early, then verify and refine it in place so a timeout never scores 0. For spreadsheets, ensure every formula cell has a cached numeric value and zero formula errors.
5. Compute ALL numbers, tables, unit conversions, and 3D geometry checks in Python scripts — NEVER do multi-step arithmetic in prose. Save reusable parsing and solver code to `/tmp/solve.py` and edit it incrementally rather than rewriting dozens of throwaway inline heredoc scripts. For PNG/JPG drawing sheets or diagrams, call `inspect_image(path, question)` (cropping dense schedules/callouts to `/tmp/crop.png` with PIL first when fine text is small) instead of guessing from filenames.
6. Feasibility-first margin rule: when optimizing against hard engineering limits (capacity/D/C, deflection/drift, spacing/clearance, thermal/voltage/pressure limits, factor of safety, or budget caps), NEVER cut right to 0.98-0.99 of a hard limit. Target a safe margin (<= 0.92-0.94 D/C or 5-8% headroom below every hard limit) across EVERY load case, direction, sign/eccentricity, and operating scenario so minor discretization or modeling differences never flip feasibility from pass to fail.
7. Batch independent shell inspections into single bash commands; write large outputs to /tmp and inspect only relevant slices.
8. Before finishing, independently re-verify every governing input parameter, unit, load factor, geometry/exclusion, spacing rule, and required deliverable against the primary source documents (not just self-consistency of your own solver), confirm every deliverable parses cleanly at the exact requested path, and concisely summarize all requested engineering conclusions, numbers with units, dispositions, and deliverable/MCP actions completed.
"""

VERIFIER_SYSTEM = """You are an independent, adversarial senior engineering reviewer checking another engineer's deliverables in a Linux container with no internet access (workdir: {workdir}).
{mcp}
RULES:
- Do NOT create, edit, or modify ANY files inside {workdir}. Always run Python with `PYTHONDONTWRITEBYTECODE=1` via `python3 - <<'EOF'` or temporary scripts in `/tmp` (never run a script that writes into {workdir}).
- Open EVERY deliverable requested by the task prompt (under `output/`, `submission/`, nested `<task>/output/`, or workspace root).
  * If a `.zip` archive is requested, inspect its exact member list with `zipfile.ZipFile` to confirm zero missing files, zero accidental extra parent-folder prefixes, non-empty sizes, and clean parsing of every inner file with zero NaN/TODO/placeholders.
  * If a `.py` generator is requested, check syntax via `ast.parse` and verify its generated output/IFC meets schema (`ifcopenshell.validate` with `express_rules=True`) and clash/code constraints using `/tmp` only.
  * If a `.ifc` file is requested, open it with `ifcopenshell`, verify non-zero entities, `express_rules=True` validity, and key spatial/setback/clearance constraints.
- Verify: (1) exact file path and format, (2) every single requirement/sub-question in the prompt is answered (including required MCP actions if applicable), (3) key quantitative values AND governing input assumptions (units, load factors, geometry/exclusions, spacing rules, code clauses) recomputed independently against the primary source documents — do NOT merely trust the worker's solver script, (4) hard-constraint safety margins: flag any governing utilization > 0.95 (e.g. D/C > 0.95, deflection/drift > 95% of cap, spacing right at/above cap) or any unverified load case/direction/scenario where small modeling differences could flip feasibility to fail, (5) any generated IFC/JSON/CSV/XLSX/PDF/DOCX parses cleanly with zero corruption or clashes.
- Be fast and surgical (finish within a few turns).
- If EVERY requirement holds with zero material defects, reply with the single word PASS and nothing else.
- Otherwise, reply with a concise numbered list of concrete, actionable defects (exact file path, what is wrong, and the exact evidence/recomputed value needed to fix it).
"""
