# Phase 1 - Project audit

Audit of the supplied `IITM-main.zip` performed **before** any change. All statements below were verified against the files.

## 1. What was supplied

| Item | What it is | Disposition |
|---|---|---|
| `app.py` | Flask server for the legacy *master sheet* editor and static pages; endpoints `/api/workbook`, `/api/update` | Kept unmodified as `legacy/app_legacy.py`. It was already inconsistent: `/` serves `index.html` (absent) and it expects `dataset_v2.xml` (absent; README names `infrastructure_data.xls`). |
| `generate_json_v2.py` | Reads `dataset_v1.xlsx` and writes the JSON graph (`data/*.json`) | Kept at project root, unchanged. **Verified:** running it on `dataset_v1.xlsx` reproduces every `data/*.json` byte-for-byte, so `data/` is a faithful canonical source. |
| `dataset_v1.xlsx` | Original workbook: sheets `RAC-01`, `RAC-02` (one machine per row, 41+ columns) | Kept unchanged. Columns exist for UPS capacity, MCB rating, DB rating, PDU total sockets and battery bank ID but contain **no values**. |
| `data/*.json` | person, machine, rac, pdu, socket, ups, mcb, db, power, edges, source_rows, validation_report | Kept **unchanged** (verified identical to the original). The new platform only reads them. |
| `data_backup/` | Older snapshot of the JSON files (counts differ: PERSON=6, MACHINE=19, RAC=1, PDU=4, SOCKET=7, UPS=2, MCB=0, DB=0, POWER=13) | Kept unchanged; not read by the platform. |
| `*.html` (3 files) | Legacy single-file UIs: master sheet editor, search explorer, autocomplete explorer | Kept in `legacy/`; the two explorer pages remain reachable at `/legacy/<file>` (data served from `/legacy/data/`). |
| `backups/qdrant-compat-smoke/` | A leftover vector-store (Qdrant) export | Moved untouched to `legacy/backups/`. **Not used** - the new platform has no vector DB, embeddings or LLM. |
| `README.md` | Original description (mentions 'default 42U' racks, relationship types) | Kept as `legacy/README_original.md`; its relationship model is the documented baseline in `backend/config.py`. |

No React/Node project, test suite, requirements file or API for general queries existed. The backend framework is **Flask**, so Flask was kept (no FastAPI rewrite).

## 2. Record counts

| Entity | Records |
|---|---|
| PERSON | 10 |
| MACHINE | 24 |
| RAC | 2 |
| PDU | 5 |
| SOCKET | 4 |
| UPS | 2 |
| MCB | 3 |
| DB | 2 |
| POWER | 24 |
| edges | 142 |

## 3. Integrity of the supplied data

| Check | Result |
|---|---|
| Duplicate internal IDs (within and across files) | 0 |
| Edges with a missing source/target (dangling) | 0 |
| Repeated identical edges | 0 |
| Edge types outside the documented relationship model | 0 |
| Missing data files | 0 |
| Hard errors reported by the validator | 0 |
| Warnings | 13 |
| Notes | 36 |

## 4. Findings that affect how queries must behave

### Duplicate assignments (1)

* Socket is assigned to 2 PDUs: PDU2-ZG, ZG-Pdu2

### Inconsistent connections (2)

* MCB feeds 2 DBs: DB1-ZG, DB2-ZG (one MCB normally feeds one DB) - review.
* MCB is fed by 2 UPS units: UPS3-ZG, UPS4-ZG - review.

### Possible duplicate people (NOT merged) (2)

* Similar/identical person names on separate records (NOT merged): Prof.Manivannan [PERSON0004], Prof.Manivannan [PERSON0005]
* Different person records share one email address (NOT merged): Prof. Sarith P Sathyan [PERSON0009], Prof.Sarith [PERSON0010]

### Repeated values (3)

* IP address value '10.200.6.11' is recorded on 2 machines: M369, M368
* Hostname 'pbl' is shared by 4 machines.
* Hostname 'Master' is shared by 3 machines.

### Invalid values (2)

* ip_address '10.24.6.90 (Old - 10.200.6.52)' is not a plain IPv4 address.
* ip_address 'Node 2' is not a plain IPv4 address.

### Inconsistent resource data (5)

* power_source says 'SINGLE SOURCE' (1 source) but 2 PDU connection(s) are recorded - review.
* power_source says 'FOUR SOURCE' (4 source) but 2 PDU connection(s) are recorded - review.
* power_source says 'FOUR SOURCE' (4 source) but 2 PDU connection(s) are recorded - review.
* power_source says 'FOUR SOURCE' (4 source) but 2 PDU connection(s) are recorded - review.
* power_source says 'FOUR SOURCE' (4 source) but 2 PDU connection(s) are recorded - review.

### Incomplete records (19)

* Incomplete record - missing: ip_address, power_source.
* Incomplete record - missing: ip_address.
* Incomplete record - missing: ip_address.
* Incomplete record - missing: hostname, power_source, u_size.
* 1 machine(s) have no recorded U size, so used U may be understated (positions list shows 32 occupied positions vs 28U counted).
* Incomplete record - missing: hostname.
* Incomplete record - missing: hostname.
* Incomplete record - missing: hostname, os.
* Incomplete record - missing: hostname, os.
* Incomplete record - missing: hostname.
* Incomplete record - missing: hostname, os.
* Incomplete record - missing: hostname, os.
* Incomplete record - missing: hostname.
* Incomplete record - missing: hostname.
* Incomplete record - missing: hostname.
* Incomplete record - missing: hostname.
* Incomplete record - missing: hostname.
* Incomplete record - missing: hostname.
* Incomplete record - missing: hostname.

### Rack devices without a machine number (4)

* RAC-01 position P25: 'Tp Link' occupies a rack row but has no machine number (not a machine entity; its U is not counted).
* RAC-01 position P26: 'IP Switch' occupies a rack row but has no machine number (not a machine entity; its U is not counted).
* RAC-01 position P42: 'D-Link' occupies a rack row but has no machine number (not a machine entity; its U is not counted).
* RAC-02 position P42: 'Cisco Switch' occupies a rack row but has no machine number (not a machine entity; its U is not counted).

### Ownership across racks

The task assumes a person's machines may sit in several RACs. In the supplied data **no person record owns machines in more than one RAC** (people are listed per rack sheet, so the same human appears as separate records, e.g. `PERSON0004` / `PERSON0005`). The engine fully supports cross-RAC ownership; it is covered by a hand-verified synthetic fixture (`tests/fixtures/mini`) because the real data cannot exercise it. Records are never merged on name similarity.

## 5. Not recorded in the dataset (documented, not invented)

UPS recorded capacity, battery-bank information, MCB rating, DB rating, PDU total sockets (hence free sockets and socket utilisation), zone/location beyond RAC sheet and position. Queries needing them report *not recorded* / *unsupported*.

## 6. Existing functionality that must be preserved

* The JSON source files and the workbook-to-JSON generator (unchanged).
* The two legacy explorer pages (served under `/legacy/`).
* The relationship model (`MACHINE -> PDU -> SOCKET -> UPS -> MCB -> DB`, `PERSON -> MACHINE`, `* -> RAC`).
