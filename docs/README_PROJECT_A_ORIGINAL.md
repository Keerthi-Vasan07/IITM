# IITM Infrastructure Intelligence

A **deterministic, multi-perspective infrastructure query platform** for IIT Madras server racks, machines, people and the electrical chain (machine → PDU → socket → UPS → MCB → DB).

Users build questions with visual controls; every question becomes one structured JSON query that a single Python engine executes over an indexed graph of your data. **No LLMs, RAG, embeddings, vector databases or generative AI are used** - the same query on the same data always returns the same answer, with the calculation's scope, included/excluded records and supporting evidence.

## What you get

| Area | Description |
|---|---|
| `backend/` | Flask API, query engine, schema discovery, validators, explorer helpers |
| `frontend/` | React (Vite) dashboard: Overview, Query builder, Relationship explorer, Analytics, Data quality, Saved & history. A production build is already in `frontend/dist` |
| `data/` | Your original JSON dataset (**unchanged**) |
| `tests/` | 184 backend tests with hand-verified fixtures; `frontend/src/__tests__` 10 UI tests |
| `docs/` | Audit, data dictionary, query specification, capability catalogue, sample queries, test results |
| `legacy/` | Your original UI files and server, preserved (see `legacy/README.md`) |

## Quick start (Python 3.10+ only - the UI is pre-built)

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python run.py                                          # http://127.0.0.1:5000
```

Options: `python run.py --host 0.0.0.0 --port 8080`. Environment variables:

| Variable | Effect |
|---|---|
| `IITM_DATA_DIR` | Folder with the JSON files (default `./data`). Files are re-indexed automatically when they change. |
| `IITM_STORAGE_DIR` | Where saved queries/history are kept (default `./storage`). |
| `IITM_ACCESS_TOKEN` | Shared secret that reveals contact fields (email, mobile, alternate contact) when sent as `X-Access-Token` (enter it in the UI's left panel). Without it contact details stay hidden. |
| `IITM_ALLOW_CONTACTS=1` | Local/dev only: reveal contact fields to everyone. |

The built-in Flask server is for local/team use. For wider exposure use a WSGI server, e.g. `pip install gunicorn && gunicorn -w 2 'backend.app:create_app()'`, behind TLS.

## Frontend development

Only needed if you change the UI (Node 18+):

```bash
cd frontend
npm install
npm run dev        # http://localhost:5173, proxies /api to the Flask server on :5000
npm run build      # rewrites frontend/dist, which Flask serves
```

## Testing

```bash
python -m pytest tests -v          # 184 backend tests (≈0.5 s)
tools/run_ui_tests.sh              # 10 UI tests against a live temporary API (needs `npm install` first)
```

Backend tests cover entity lookup, attribute retrieval, forward/reverse/multi-level traversal, every filter operator, AND/OR/NOT, counts/sums/averages/min/max/distinct, grouping, comparisons, rankings, rack capacity, socket utilisation, missing values, duplicate assignments, cross-entity queries, calculation scopes, ambiguous entities, empty results, validation/security, privacy, determinism, caching and the REST API. Expected values come from a hand-computed fixture (`tests/fixtures/mini`, including a person whose machines are spread over two RACs) and from an independent oracle that recomputes answers from the raw JSON without using the engine. See `docs/TEST_RESULTS.md`.

## Refreshing the data

`data/*.json` is produced from `dataset_v1.xlsx` by the original generator (it reproduces the shipped JSON exactly):

```bash
pip install openpyxl
python generate_json_v2.py dataset_v1.xlsx --output data
```

Edit the workbook, regenerate, and the running server picks up the new files within a second. `python tools/gen_docs.py` regenerates `docs/DATA_DICTIONARY.md`, `docs/SAMPLE_QUERIES.md` and `docs/PROJECT_AUDIT.md` from the current data.

## Documentation

* `docs/PROJECT_AUDIT.md` - Phase 1 audit of the supplied project and data.
* `docs/DATA_DICTIONARY.md` - entities, fields, relationship catalogue, interpretation notes.
* `docs/QUERY_SPEC.md` - the JSON query language, execution model, API and error codes.
* `docs/CAPABILITIES.md` - what each question type maps to, and what the data cannot support.
* `docs/SAMPLE_QUERIES.md` - 20 ready-made queries with results on your data.
* `docs/TEST_RESULTS.md` - recorded test runs.

## Important data rules (enforced by the engine)

* **Machine number** (e.g. `M325`) is the human identifier; internal IDs are stable and separate; people are never merged by name similarity (two records named `Prof.Manivannan` stay two records and are reported as *possible duplicates*).
* A person's machines may be in several RACs; counts and sums follow the actual relationships, and each machine is counted once.
* **Watts are recorded power ratings**, not measured consumption.
* Rack total U (42 here, the project default) and a machine's U size are different values.
* Missing and non-numeric values are never treated as zero: they are excluded and listed. A calculation with no usable values is reported as *not recorded*, not as 0.
* Not recorded in the source workbook (so reported as such, never invented): UPS capacity, battery banks, MCB and DB ratings, PDU total sockets, zone.
