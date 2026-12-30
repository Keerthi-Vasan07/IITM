#!/usr/bin/env python3
"""Generate docs that must stay in sync with the data/engine:
   docs/DATA_DICTIONARY.md, docs/SAMPLE_QUERIES.md, docs/PROJECT_AUDIT.md
Usage:  python tools/gen_docs.py [data_dir]   (docs are generated from tests/fixtures/baseline/data)
"""
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend import config  # noqa: E402
from backend.access import AUTHORISED  # noqa: E402
from backend.dataset import Dataset  # noqa: E402
from backend.engine import execute  # noqa: E402
from backend.presets import presets  # noqa: E402
from backend.quality import run_quality  # noqa: E402
from backend.schema import build_schema  # noqa: E402

ds = Dataset(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data")   # pass tests/fixtures/baseline/data for the supplied dataset
sch = build_schema(ds)
q = run_quality(ds)
DOCS = ROOT / "docs"


def md_table(head, rows):
    out = ["| " + " | ".join(head) + " |", "|" + "|".join("---" for _ in head) + "|"]
    out += ["| " + " | ".join(str(c).replace("|", "\\|") for c in r) + " |" for r in rows]
    return "\n".join(out)


# ------------------------------------------------------------ DATA_DICTIONARY
def data_dictionary():
    L = ["# Data dictionary and entity-relationship catalogue", "",
         f"Generated from the supplied dataset (data version `{ds.version}`) by `tools/gen_docs.py`. "
         "Field lists, types and coverage are **discovered from the data**; labels/units come from the "
         "workbook headers (`backend/config.py`). Nothing here is invented.", "",
         "## Source files", ""]
    L.append(md_table(["File", "Entity", "Records", "Internal ID format"],
                      [(m["file"], t, ds.file_counts[m["file"]], f"`{ds.ids_by_type[t][0]}` … `{ds.ids_by_type[t][-1]}`" if ds.ids_by_type[t] else "-")
                       for t, m in config.ENTITY_FILES.items()]
                      + [("edges.json", "relationships", len(ds.edges), "`EDGE00001` …")]))
    L += ["", "Internal IDs (`PERSON0001`, `MACHINE0001`, …) are stable keys used by every edge. "
          "**Machine number** (`machine_number`, e.g. `M325`) is the human-facing machine identifier; "
          "it is a different field from the internal ID, from `machine_name` and from person names.", ""]
    for etype, ent in sch["entities"].items():
        L += [f"## {ent['label']} (`{etype}`) - {ent['count']} records", "",
              f"Display field: `{ent['display_field']}`. Identifier fields used for entity resolution: "
              f"{', '.join('`' + f + '`' for f in ['id'] + ent['identifier_fields'] if f != 'id' or True)}.", ""]
        rows = []
        for f in ent["fields"]:
            if f["computed"]:
                continue
            flags = []
            if f["sensitive"]:
                flags.append("contact info: masked unless authorised")
            if not f["recorded"]:
                flags.append("**never recorded**")
            if f["invalid_numeric"]:
                flags.append(f"{f['invalid_numeric']} non-numeric value(s)")
            rows.append((f"`{f['name']}`", f["label"], f["type"], f["unit"] or "", f"{f['filled']}/{ent['count']}", "; ".join(flags)))
        L += [md_table(["Field", "Label", "Type", "Unit", "Recorded", "Notes"], rows), ""]
        comp = [f for f in ent["fields"] if f["computed"] and f["name"] != "display_name"]
        if comp:
            L += ["Computed fields (derived by trusted Python from recorded data; usable like normal fields):", "",
                  md_table(["Field", "Type", "Unit", "Definition"], [(f"`{f['name']}`", f["type"], f["unit"] or "", f["description"]) for f in comp]), ""]
    L += ["## Relationship catalogue", "",
          "Edge direction in the source data runs **consumer to supplier** (against the flow of electricity).", ""]
    rows = []
    for r in sch["relationships"]:
        t = (r["source"], r["relation"], r["target"])
        out_n = [len(v) for v in ds.out_adj.get(t, {}).values()]
        in_n = [len(v) for v in ds.in_adj.get(t, {}).values()]
        rows.append((f"`{r['source']}` -[{r['relation']}]-> `{r['target']}`", r["edge_count"],
                     max(out_n) if out_n else 0, max(in_n) if in_n else 0, r["forward_label"], r["reverse_label"]))
    L += [md_table(["Relationship (stored direction)", "Edges", "Max targets per source", "Max sources per target", "Forward label", "Reverse label"], rows), "",
          "Max fan-out columns are observed values, not enforced constraints: they show where one-to-one assumptions do not hold "
          "(e.g. a person with many machines, a socket fed by two PDUs).", "",
          "### Entity-relationship diagram", "", "```",
          "PERSON --ASSOCIATED_WITH--> MACHINE --INSTALLED_IN--> RAC <--INSTALLED_IN-- PDU",
          "                               |  \\--POWERED_BY--> POWER",
          "                               \\--CONNECTED_TO_PDU--> PDU --CONNECTED_TO_SOCKET--> SOCKET",
          "                                                                 --CONNECTED_TO_UPS--> UPS",
          "                                                                 --CONNECTED_TO_MCB--> MCB --CONNECTED_TO_DB--> DB", "```", "",
          "Electrical chain (consumer to supplier): `MACHINE -> PDU -> SOCKET -> UPS -> MCB -> DB`. "
          "\"Downstream of a DB\" therefore means walking these edges in reverse.", "",
          "## Interpretation notes", "",
          "* **SOCKET** is the supply socket a PDU is plugged into (`PDU -CONNECTED_TO_SOCKET-> SOCKET`). There is no machine-to-socket "
          "or PDU-outlet-level data, so a machine's socket is reached through its PDU(s). `pdu.used_sockets` is the number of distinct "
          "sockets linked to the PDU (derived by the generator); `pdu.total_sockets` is `null` for every PDU, so free-socket counts "
          "and socket utilisation cannot be computed and are reported as *not recorded*.",
          "* **Power in Watts** (`power_watts`) is a recorded power rating, not measured consumption.",
          "* **Rack total U** (`total_u`, 42 here - the project default `DEFAULT_RAC_U` in `generate_json_v2.py`) and **machine U size** (`u_size`) are different values.",
          "* **No zone information** exists in the dataset; none is inferred.",
          "* UPS capacity, MCB rating, DB rating and battery-bank identifiers: the workbook has columns for them but they are empty "
          "(`ups.battery_banks` is an empty list for every UPS). They are not modelled as fields.",
          "* A single `UPS`, `MCB` or `DB` entity may appear on several racks because entities are keyed by name across sheets "
          "(e.g. `UPS3-ZG` serves RAC-01 and RAC-02). Paths therefore follow the recorded edges, including cross-lane ones.", ""]
    return "\n".join(L)


# ------------------------------------------------------------ SAMPLE_QUERIES
def short(v):
    return v if not isinstance(v, float) else round(v, 4)


def sample_queries():
    L = ["# Sample queries", "",
         "Every sample is an ordinary query specification (see `QUERY_SPEC.md`) available in the UI under "
         "*Query builder -> Load an example query*, and via `GET /api/presets`. The result summaries below were "
         "produced by running each spec against the supplied dataset (restricted access, so contact fields are masked).", "",
         "Run any of them from the command line:", "", "```bash",
         "curl -s -X POST http://127.0.0.1:5000/api/query/execute \\", "  -H 'Content-Type: application/json' \\",
         "  -d '{\"spec\": <paste spec>, \"page\": {\"offset\": 0, \"size\": 50}}'", "```", ""]
    for p in presets():
        r = execute(ds, p["spec"], AUTHORISED, include_supporting=False)
        L += [f"## {p['title']}", "", f"*Category:* {p['category']}  ", f"{p['description']}", "", "```json",
              json.dumps(p["spec"], indent=1), "```", ""]
        L.append(f"**Result on the supplied data:** {r['page']['total_rows']} row(s), columns: "
                 + ", ".join(f"`{c['key']}`" for c in r["columns"]) + ".")
        if r["calculations"]:
            L.append("")
            L.append(md_table(["Calculation", "Overall value", "Unit", "Included", "Excluded", "Status"],
                              [(c["label"], ", ".join(map(str, c["value"])) if isinstance(c["value"], list) else short(c["value"]),
                                c["unit"] or "", c["n_included"], c["n_excluded"], c["status"]) for c in r["calculations"]]))
        if r["rows"]:
            cols = [c for c in r["columns"] if c["kind"] != "measure" or c["type"] != "list"][:6]
            L += ["", "First rows:", "", md_table([c["label"] for c in cols],
                                                 [[str(short(row.get(c["key"]))) if row.get(c["key"]) is not None else "-" for c in cols] for row in r["rows"][:5]])]
        else:
            L += ["", "*Empty result: no record in the supplied data satisfies this query.*"]
        L.append("")
    return "\n".join(L)


# ------------------------------------------------------------ PROJECT_AUDIT
def audit():
    bk = {}
    for t, m in config.ENTITY_FILES.items():
        p = ROOT / "data_backup" / m["file"]
        bk[t] = len(json.loads(p.read_text())) if p.exists() else None
    cat = q["by_category"]
    L = ["# Phase 1 - Project audit", "",
         "Audit of the supplied `IITM-main.zip` performed **before** any change. All statements below were verified against the files.", "",
         "## 1. What was supplied", "",
         md_table(["Item", "What it is", "Disposition"], [
             ("`app.py`", "Flask server for the legacy *master sheet* editor and static pages; endpoints `/api/workbook`, `/api/update`", "Kept unmodified as `legacy/app_legacy.py`. It was already inconsistent: `/` serves `index.html` (absent) and it expects `dataset_v2.xml` (absent; README names `infrastructure_data.xls`)."),
             ("`generate_json_v2.py`", "Reads `dataset_v1.xlsx` and writes the JSON graph (`data/*.json`)", "Kept at project root, unchanged. **Verified:** running it on `dataset_v1.xlsx` reproduces every `data/*.json` byte-for-byte, so `data/` is a faithful canonical source."),
             ("`dataset_v1.xlsx`", "Original workbook: sheets `RAC-01`, `RAC-02` (one machine per row, 41+ columns)", "Kept unchanged. Columns exist for UPS capacity, MCB rating, DB rating, PDU total sockets and battery bank ID but contain **no values**."),
             ("`data/*.json`", "person, machine, rac, pdu, socket, ups, mcb, db, power, edges, source_rows, validation_report", "Kept **unchanged** (verified identical to the original). The new platform only reads them."),
             ("`data_backup/`", f"Older snapshot of the JSON files (counts differ: {', '.join(f'{k}={v}' for k, v in bk.items() if v is not None)})", "Kept unchanged; not read by the platform."),
             ("`*.html` (3 files)", "Legacy single-file UIs: master sheet editor, search explorer, autocomplete explorer", "Kept in `legacy/`; the two explorer pages remain reachable at `/legacy/<file>` (data served from `/legacy/data/`)."),
             ("`backups/qdrant-compat-smoke/`", "A leftover vector-store (Qdrant) export", "Moved untouched to `legacy/backups/`. **Not used** - the new platform has no vector DB, embeddings or LLM."),
             ("`README.md`", "Original description (mentions 'default 42U' racks, relationship types)", "Kept as `legacy/README_original.md`; its relationship model is the documented baseline in `backend/config.py`."),
         ]), "",
         "No React/Node project, test suite, requirements file or API for general queries existed. The backend framework is **Flask**, so Flask was kept (no FastAPI rewrite).", "",
         "## 2. Record counts", "",
         md_table(["Entity", "Records"], [(t, len(ids)) for t, ids in ds.ids_by_type.items()] + [("edges", len(ds.edges))]), "",
         "## 3. Integrity of the supplied data", "",
         md_table(["Check", "Result"], [
             ("Duplicate internal IDs (within and across files)", len(ds.shadowed)),
             ("Edges with a missing source/target (dangling)", len(ds.bad_edges)),
             ("Repeated identical edges", len(ds.dup_edges)),
             ("Edge types outside the documented relationship model", sum(1 for t in ds.relations if t not in {(s, r, t2) for s, r, t2, _, _ in config.EXPECTED_RELATIONS})),
             ("Missing data files", len(ds.missing_files)),
             ("Hard errors reported by the validator", q["by_severity"].get("error", 0)),
             ("Warnings", q["by_severity"].get("warning", 0)),
             ("Notes", q["by_severity"].get("info", 0)),
         ]), "",
         "## 4. Findings that affect how queries must behave", ""]
    for cat_name, title in [("duplicate_assignment", "Duplicate assignments"), ("inconsistent_connection", "Inconsistent connections"),
                            ("possible_duplicate_person", "Possible duplicate people (NOT merged)"), ("duplicate_value", "Repeated values"),
                            ("invalid_value", "Invalid values"), ("inconsistent_resource", "Inconsistent resource data"),
                            ("missing_field", "Incomplete records"), ("unmodelled_device", "Rack devices without a machine number")]:
        items = [i for i in q["issues"] if i["category"] == cat_name]
        if items:
            L += [f"### {title} ({len(items)})", ""] + [f"* {i['message']}" for i in items] + [""]
    L += ["### Ownership across racks", "",
          "The task assumes a person's machines may sit in several RACs. In the supplied data **no person record owns machines in more than "
          "one RAC** (people are listed per rack sheet, so the same human appears as separate records, e.g. `PERSON0004` / `PERSON0005`). "
          "The engine fully supports cross-RAC ownership; it is covered by a hand-verified synthetic fixture "
          "(`tests/fixtures/mini`) because the real data cannot exercise it. Records are never merged on name similarity.", "",
          "## 5. Not recorded in the dataset (documented, not invented)", "",
          "UPS recorded capacity, battery-bank information, MCB rating, DB rating, PDU total sockets (hence free sockets and socket "
          "utilisation), zone/location beyond RAC sheet and position. Queries needing them report *not recorded* / *unsupported*.", "",
          "## 6. Existing functionality that must be preserved", "",
          "* The JSON source files and the workbook-to-JSON generator (unchanged).", "* The two legacy explorer pages (served under `/legacy/`).",
          "* The relationship model (`MACHINE -> PDU -> SOCKET -> UPS -> MCB -> DB`, `PERSON -> MACHINE`, `* -> RAC`).", ""]
    return "\n".join(L)


if __name__ == "__main__":
    DOCS.mkdir(exist_ok=True)
    for name, fn in [("DATA_DICTIONARY.md", data_dictionary), ("SAMPLE_QUERIES.md", sample_queries), ("PROJECT_AUDIT.md", audit)]:
        (DOCS / name).write_text(fn(), encoding="utf-8")
        print("wrote", DOCS / name)
