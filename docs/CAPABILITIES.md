# Query capability catalogue

Status legend: **Supported** - works on the supplied data and is covered by tests. **Supported (fixture-tested)** - the engine supports it and tests prove it on a synthetic dataset, but the supplied data contains no instance of it. **Not recorded** - the source data has no values, so the platform reports that instead of inventing a number.

"Engine operation" names refer to `docs/QUERY_SPEC.md`. Every capability is one spec run by one engine; there are no per-question handlers.

## A. Engine operations (requirement section 4)

| Operation | How | Status |
|---|---|---|
| Entity resolution (ID, machine number, hostname, IP, names, other fields) | `from.refs`, `GET /api/resolve`, `/api/search`; tiers id → exact → normalized → partial | Supported |
| Ambiguous matches | `status: "ambiguous"` + candidate list; UI asks "Choose which record you mean"; `from.ids` / `on_ambiguous: "all"` | Supported |
| Lookup / attribute retrieval / associated entities | rows mode with `select` and `expand` | Supported |
| Filters: eq, ne, contains, starts_with, gt, lt, between, IN, NOT IN, IS NULL, IS NOT NULL (+ gte, lte, ends_with) | `where` / `filter` field tests | Supported |
| AND / OR / NOT, nested groups | `{"op": "and|or|not"}` trees (depth ≤ 8) | Supported |
| Forward / reverse / multi-level traversal, multiple paths, branching | `expand` steps with `direction`, `from` | Supported |
| Distinct entity resolution (no double counting) | measures aggregate distinct entities per group; duplicate edges collapsed | Supported |
| Relationship existence checks (≥N, ≤N, none) | `exists` with `min_count` / `max_count` | Supported |
| COUNT, SUM, AVG, MIN, MAX, DISTINCT COUNT (+ collect) | `measures[].fn` | Supported |
| Grouping by RAC / person / department / PDU / machine attributes, several dimensions | `group_by` | Supported |
| Ascending / descending, Top N, Bottom N, rank | `order_by`, `limit`, `rank` | Supported |
| Comparison (machines, RACs, departments, PDUs, distributions) | `compare: true` or group results side by side | Supported |
| Capacity: total U, used U, remaining U, utilisation % | computed RAC fields `total_u`, `computed_used_u`, `computed_remaining_u`, `utilization_pct` (+ `machines_missing_u_size`, `positions_used_u`) | Supported |
| Total PDU sockets, occupied / available sockets | `used_sockets`, `linked_socket_count`; **totals and free sockets need `total_sockets`, which is null for every PDU** | Occupied (linked) sockets supported; total / available / utilisation **Not recorded** |
| Data validation (missing fields, duplicate assignments, missing references, invalid paths, inconsistent resources) | Data quality page / `GET /api/quality` (read-only) | Supported |
| Calculation scope (selection vs calculation) | `where` vs `expand` / step `filter` / measure `filter` | Supported (real data and fixture) |
| Pagination, caching, validation before execution, whitelisting | `page`, store cache, `compile_plan` | Supported |

## B. Entity-specific questions (requirement section 7)

| Perspective | Question | Expressed as | Status |
|---|---|---|---|
| **Person** | Machine ownership, counts | PERSON → `ASSOCIATED_WITH` MACHINE, `count` | Supported |
| | RAC distribution | + MACHINE → `INSTALLED_IN` RAC, `collect rac_name` / `count_distinct` | Supported (real data: every person is in one RAC; cross-RAC is fixture-tested) |
| | Department distribution | `group_by subject.department` | Supported |
| | Total RAM / storage / recorded power | `sum memory_in_gb / storage_in_tb / power_watts` | Supported |
| | PDU, UPS, MCB, DB relationships | extend steps down the electrical chain | Supported |
| | Machines with incomplete records | `missing_fields`, `missing_field_count`, `completeness_pct` | Supported |
| **Machine** | Identification, owner, hardware, location, RAC position, power rating | `select` fields (`positions`, `u_size`, `power_watts`, …), owner step | Supported |
| | PDU / socket assignments | MACHINE → PDU → SOCKET | PDU supported; **no machine-level socket/outlet data exists** (socket reached via PDU) |
| | UPS, MCB, DB, complete path | steps `CONNECTED_TO_*`; `GET /api/entity/<id>/paths` | Supported |
| | Comparisons | `compare: true` | Supported |
| **RAC** | Inventory, people, U usage, utilisation, storage, RAM, power, hardware mix, electrical connectivity | reverse `INSTALLED_IN` + measures / computed fields / chain steps | Supported |
| **PDU** | Connected machines, related people and RACs, combined power | reverse `CONNECTED_TO_PDU` + owner / rack steps | Supported |
| | Socket allocation, occupied / free sockets | linked sockets; free sockets need `total_sockets` | Linked supported; free **Not recorded** |
| | Connection validation | Data quality | Supported |
| **Socket** | Parent PDU, assignment status, duplicate assignment, associated RAC / person | `connected_pdu_count`, `assignment_status`; reverse `CONNECTED_TO_SOCKET`; steps to machine/person | Supported |
| | "Connected machine" | machines whose PDU feeds the socket (many-to-many, derived) | Supported (derived) |
| **UPS** | Machines, PDUs, RACs, connectivity validation, combined power | reverse chain | Supported |
| | Recorded capacity, battery bank info | workbook columns are empty | **Not recorded** |
| **MCB** | Related UPS / DB, machines, RACs, validation | chain steps | Supported |
| | Recorded rating | workbook column empty | **Not recorded** |
| **DB** | Connected MCBs, downstream infrastructure, machines, RACs, validation | reverse chain | Supported |
| | Recorded rating | workbook column empty | **Not recorded** |
| **Power** | Machine-level recorded rating, per person / RAC / PDU / department distribution, rankings, comparisons | `sum power_watts` with `group_by`, `order_by`, `rank`, `limit` | Supported (ratings, **not** measured consumption) |

Asking for a field that is not recorded (`MCB.rating`, `UPS.capacity`, …) fails validation with `FIELD_NOT_FOUND` and a hint naming the empty workbook column; calculations over recorded-but-empty fields (`PDU.total_sockets`) return `status: "unsupported"`.

## C. Cross-entity queries (requirement section 8)

All 15 are ready-made presets (`GET /api/presets`; UI *Load an example query*), run against the supplied data in the test suite and listed with results in `SAMPLE_QUERIES.md`.

| # | Question | Preset id |
|---|---|---|
| 1 | People with machines in RAC-01 and their total machine count across all RACs | `people_in_rac_totals` |
| 2 | Total recorded power per person, grouped by RAC | `power_per_person_by_rac` |
| 3 | Machines connected to a PDU with owners and locations | `machines_on_pdu` |
| 4 | RACs containing machines associated with a UPS | `racs_for_ups` |
| 5 | People whose machines span multiple RACs | `people_multi_rac` (no such person in the supplied data → explicit empty result) |
| 6 | Machines in RAC-01 with > 128 GB RAM and a GPU model matching a text (`gpu_model` is free text; there is no vendor field) | `machines_ram_gpu` |
| 7 | Total storage and RAM per department | `resources_per_department` |
| 8 | PDUs connected to a person's machines | `pdus_of_person` |
| 9 | Electrical connectivity paths for all machines in RAC-01 | `connectivity_paths_rac` |
| 10 | People whose machines connect to multiple PDUs | `people_multi_pdu` |
| 11 | Compare RACs (machines, storage, RAM, power) | `compare_racs` |
| 12 | Machines with missing IP, PDU or UPS information | `machines_missing_ip_pdu_ups` |
| 13 | Duplicate socket assignments | `duplicate_sockets` |
| 14 | Everything downstream of a DB | `downstream_of_db` |
| 15 | All infrastructure of a department | `department_infrastructure` |

Further presets: rack capacity report, top-5 machines by power, incomplete machine records, compare two machines, complete path of one machine.

## D. Screens (requirement section 9)

| Screen | Contents |
|---|---|
| Overview | People, machines, RACs, PDUs, sockets, UPS, MCBs, DBs, total rack capacity, occupied U, remaining U, total recorded power - all produced by the engine, with included/not-recorded caveats and per-rack utilisation |
| Query builder | Start entity + record finder · nested AND/OR/NOT filters incl. relationship conditions · relationship steps (discovered from the data, shortest-path helper, per-step filters) · calculations with per-calculation scope filters · grouping · having · extra columns · sorting, top/bottom N, rank · live JSON preview and server validation · run, save, update, load examples |
| Relationship explorer | Search, entity details, incoming/outgoing expandable tree, upstream/downstream electrical paths, start-a-query-from-here |
| Analytics | RAC comparison, person and department resources, PDU utilisation, power ratings, GPU/CPU/OS distributions, storage & RAM - each opens as an editable query |
| Data quality | Findings by severity/category with filters, field coverage |
| Saved and history | Saved queries (run / edit / delete), execution history (run again / edit / save) |

Result presentation: summary cards with value, unit, included/excluded counts and status; calculation scope text; supporting-record tables; grouped tables with per-row drill-down; bar charts; side-by-side comparisons; connectivity-path chains.

## E. Known limits

* Contact details are always visible to the administrator (no access token; section 12 of `QUERY_SPEC.md`).
* Fact-row expansion is capped at 200,000 rows; use filters or fewer steps for very large graphs.
* Conditions compare fields of one entity at a time (no field-to-field comparisons across aliases).
* Dates are plain text in the source (`date`) and compare lexically.
* Single-user, file-backed storage for saved queries/history; run behind a real WSGI server for multi-user deployments.
