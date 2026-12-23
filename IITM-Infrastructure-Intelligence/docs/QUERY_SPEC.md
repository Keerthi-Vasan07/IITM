# Query specification (version 1)

Every question - from every screen of the UI, every preset and every API call - is expressed as **one JSON document** and run by the **same deterministic engine** (`backend/engine.py`). The frontend never calculates a metric; it only renders what the engine returns. Nothing in a spec is ever evaluated as code: every key, operator, function and relationship is checked against an explicit whitelist first (`backend/spec.py`, `backend/conditions.py`).

## 1. Execution model

```
from (+ids/refs) ──► where ──► SUBJECTS ──► expand (steps) ──► fact rows ──► group_by ──► measures ──► having ──► order_by / rank / limit ──► page
   resolve text        SELECTION SCOPE                        CALCULATION SCOPE
```

1. **Resolve** `from.refs` text (IDs, machine numbers, hostnames, IPs, names) to entity IDs. Ambiguity stops execution and is reported.
2. **Select** the *subjects*: the `from` entities filtered by `where`. This is the **selection scope**.
3. **Expand** from each subject along `expand` steps. Step filters restrict what is traversed. `where` does **not** restrict expansion, so related records outside the selection filter remain reachable. This is the **calculation scope**.
4. **Group** the fact rows by `group_by`.
5. **Aggregate**: each measure works on the **distinct entities of its alias inside each group**, so a machine reached through several paths (two owners, two PDUs…) is counted once per group. Overall totals count each entity once across all groups.
6. Apply `having`, ordering, ranking, `limit`, and request-level paging.

Output is deterministic: natural ID order (`M2 < M10`) is the default, ties are broken by it, NULLs always sort last, and sums use `math.fsum`. The same spec on the same data returns the same result (only `meta.elapsed_ms` / `meta.cache_hit` vary).

## 2. Top-level keys

| Key | Required | Meaning |
|---|---|---|
| `version` | no | Must be `1`. |
| `title`, `description` | no | Text stored with the query. |
| `from` | **yes** | `{entity, ids?, refs?, on_ambiguous?}` - the starting entity type. |
| `where` | no | Condition tree selecting the starting records (selection scope). |
| `expand` | no | List of relationship steps (calculation scope). |
| `group_by` | no | List of dimensions. Present (even `[]`) or any `measures` => *grouped* result. |
| `measures` | no | Calculations. |
| `select` | no | Extra output columns (all columns in row mode). |
| `having` | no | Condition tree over output columns of a grouped result. |
| `order_by` | no | `[{by, dir}]`, `by` is an output column key, `dir` is `asc`/`desc`. |
| `limit` | no | Top/bottom N: keeps the first N rows **after** ordering (1..100000). |
| `rank` | no | Adds a `rank` column using the first `order_by` key (standard competition ranking 1,2,2,4). |
| `distinct` | no | Removes duplicate rows (by displayed values). |
| `compare` | no | Adds a side-by-side `comparison` block (2..20 rows). |

Unknown keys are rejected (`UNKNOWN_KEY`).

### Result modes
* **Rows mode** - no `measures` and no `group_by`: one row per distinct fact tuple (starting record plus one record per alias). Use for lists, owners/locations and connectivity paths.
* **Grouped mode** - otherwise: one row per group. `group_by: []` (or measures with no `group_by`) gives a single overall row, which is returned even over an empty set (counts 0, sums *unsupported*).

## 3. `from`

```json
{"entity": "PERSON", "ids": ["PERSON0004"], "refs": ["Prof. Athi Narayanan"], "on_ambiguous": "error"}
```
* `entity` - one of `PERSON, MACHINE, RAC, PDU, SOCKET, UPS, MCB, DB, POWER`.
* `ids` - exact internal IDs (must exist and match the entity).
* `refs` - free text resolved against `id`, then identifier fields (`machine_number, hostname, ip_address, machine_name`, names, `rac_name`, …). Tiers, first hit wins: **id** → **exact** (case/space-insensitive) → **normalized** (punctuation-insensitive) → **partial** (substring).
* `on_ambiguous` - `"error"` (default): the response has `status: "ambiguous"` and the candidate list (nothing is executed); `"all"`: use every candidate.
* With neither `ids` nor `refs` every record of the entity is a candidate. Contact fields (email) are only searchable for authorised requests.
* The same text matching is available as `GET /api/resolve?q=…&entity=…`.

## 4. Conditions (`where`, step `filter`, measure `filter`, `exists`, `having`)

```
Condition := Group | FieldTest | Exists
Group     := {"op": "and"|"or"|"not", "conditions": [Condition, …]}      // "not" takes exactly one
FieldTest := {"field": "memory_in_gb", "op": "gt", "value": 128, "case_sensitive"?: false}
Exists    := {"exists": {"path": [Step, …], "min_count"?: 1, "max_count"?: n}}
```

| Operator | Types | Value |
|---|---|---|
| `eq`, `ne` | string, number, boolean | scalar |
| `contains`, `starts_with`, `ends_with` | string (list: `contains` = has element) | scalar |
| `gt`, `gte`, `lt`, `lte` | number, string (lexical) | scalar |
| `between` | number, string | `[low, high]`, inclusive |
| `in`, `not_in` | string, number (list: `in` = any element) | non-empty list (≤1000) |
| `is_null`, `is_not_null` | all | none |

Semantics (two-valued logic, documented and tested):
* **Missing** = `null`, empty/whitespace text, empty list. Only `is_null`/`is_not_null` distinguish it.
* Numeric fields are compared as numbers. Strings such as `"750.0"` are accepted; text such as `"n/a"` or `"128 GB"` is **never coerced** - it fails every numeric comparison and is reported as excluded in calculations.
* A missing/non-numeric cell fails `eq, gt, gte, lt, lte, between, contains, starts_with, ends_with, in`. `ne` and `not_in` are the exact negation of `eq`/`in` (so they match missing cells). `not` is plain boolean negation; add `is_not_null` to exclude missing values.
* Text comparison ignores case and repeated spaces unless `case_sensitive: true`.
* **Exists** counts the *distinct* entities reached by the path (each step may carry its own `filter`). Defaults: `min_count` 1; if only `max_count` is given, `min_count` is 0. "Has none" = `{"max_count": 0}`.
* Limits: nesting depth ≤ 8, ≤ 64 conditions per spec.

## 5. Relationship steps (`expand`, `exists.path`)

```json
{"alias": "machine", "from": "subject", "relation": "ASSOCIATED_WITH", "direction": "forward", "to": "MACHINE", "required": false, "filter": {…}}
```
* `direction`: `forward` follows the stored edge (source → target); `reverse` follows it backwards. Aliases `out`/`in` are accepted.
* `relation` and `to` may be omitted when only one relationship fits; otherwise `AMBIGUOUS_RELATIONSHIP` lists the options. Valid steps are the relationships **discovered in the data** (`GET /api/schema` → `relationships`; `GET /api/schema/paths?from=&to=` suggests shortest type paths).
* `alias` (default: lower-cased target type, de-duplicated) names the records reached; `subject` is reserved for the starting records. `from` (default: previous alias) lets steps **branch** from any earlier alias.
* `required: true` drops rows that have no related record; default `false` keeps them with `null` (so counts show 0 and "no PDU" appears as its own group).
* Up to 8 steps; fact rows are capped at 200,000 (`QUERY_TOO_LARGE`).

Stored directions (consumer → supplier):

| Relation | Source → Target |
|---|---|
| `ASSOCIATED_WITH` | PERSON → MACHINE |
| `INSTALLED_IN` | MACHINE → RAC, PDU → RAC |
| `POWERED_BY` | MACHINE → POWER |
| `CONNECTED_TO_PDU` | MACHINE → PDU |
| `CONNECTED_TO_SOCKET` | PDU → SOCKET |
| `CONNECTED_TO_UPS` | SOCKET → UPS |
| `CONNECTED_TO_MCB` | UPS → MCB |
| `CONNECTED_TO_DB` | MCB → DB |

Duplicate edges are stored once in the index and never double count.

## 6. Grouping and measures

`group_by` entries: `"subject"` / `"rac"` (an alias = one group per record), `"subject.department"` or `{"alias": "subject", "field": "department"}` (one group per distinct value). List fields cannot be grouped. Up to 6 dimensions.

`measures` entries: `{name?, fn, alias?, field?, filter?, label?, unit?}`

| `fn` | Field | Result |
|---|---|---|
| `count` | optional | Distinct records of the alias (with `field`: those with a non-missing value). |
| `count_distinct` | optional | Distinct values of `field` (without: distinct records). |
| `sum`, `avg`, `min`, `max` | **numeric, required** | Over records with a valid numeric value. |
| `collect` | optional | Sorted distinct values (or record names). |

* `alias` defaults to `subject`. `filter` restricts the records **of that measure only** (conditional aggregate; reported as `n_filtered_out`).
* Every measure returns a **calculation record**: `value`, `unit`, `status`, `n_scope` (records in scope), `n_included`, `n_excluded` (missing or non-numeric), `n_filtered_out`, and `supporting` (every record with its value and treatment: `included`, `counted`, `listed`, `excluded_missing`, `excluded_non_numeric`).
* `status`: **`complete`** (verified, nothing excluded) · **`partial`** (result excludes records - always shown with the excluded list) · **`unsupported`** (no usable value: `value` is `null`, **never 0**).
* `supporting` is capped at 1000 records per measure (`supporting_truncated`).
* Each grouped response also carries `calculations[]`: the overall figure over the distinct records of all retained groups, with a plain-language **scope** sentence. A warning `ENTITIES_IN_MULTIPLE_GROUPS` states when per-group figures overlap (e.g. dual-PDU machines grouped by PDU).

## 7. Worked example: selection scope vs calculation scope

*"People who own machines in RAC-01, their total machine count across all RACs, and their total rated power."*

```json
{
  "from": {"entity": "PERSON"},
  "where": {"exists": {"path": [
      {"relation": "ASSOCIATED_WITH", "direction": "forward", "to": "MACHINE"},
      {"relation": "INSTALLED_IN", "direction": "forward", "to": "RAC",
       "filter": {"field": "rac_name", "op": "eq", "value": "RAC-01"}}]}},
  "expand": [
    {"alias": "machine", "relation": "ASSOCIATED_WITH", "direction": "forward", "to": "MACHINE"},
    {"alias": "rac", "from": "machine", "relation": "INSTALLED_IN", "direction": "forward", "to": "RAC"}],
  "group_by": ["subject"],
  "measures": [
    {"name": "machines", "fn": "count", "alias": "machine"},
    {"name": "power_w",  "fn": "sum",   "alias": "machine", "field": "power_watts"},
    {"name": "racs",     "fn": "collect", "alias": "rac", "field": "rac_name"},
    {"name": "machines_in_rac_01", "fn": "count", "alias": "machine",
     "filter": {"exists": {"path": [{"relation": "INSTALLED_IN", "direction": "forward", "to": "RAC",
                                      "filter": {"field": "rac_name", "op": "eq", "value": "RAC-01"}}]}}}]
}
```
* `where` picks the people (≥ 1 machine in RAC-01).
* `expand` is **not** filtered, so every machine of those people - in any RAC - is counted and summed (`machines`, `power_w`).
* `machines_in_rac_01` shows the restricted count side by side.
* Missing power values are listed as excluded for that person; the overall total counts a machine shared by two people once.
* To restrict the calculation instead, put a `filter` on the step or on the measure.

*"Total rated power of all machines in RAC-01"*: `from RAC refs ["RAC-01"]`, `expand` reverse `INSTALLED_IN` → MACHINE, measure `sum power_watts`. The response lists the machines included, the machines excluded for missing values, and the unit (W).

## 8. Output columns

`select` entries: `"subject"`, `"machine.power_watts"` or `{"alias", "field", "label"?}`. Column keys are `alias` (entity name, with the ID in the row's `_refs`) or `alias.field`; measures use their `name`. In grouped results a selected field must belong to an entity that is itself a group dimension (`SELECT_NOT_GROUPED`). Contact fields are masked for unauthorised requests (`[restricted]`, with a warning).

## 9. Response

```jsonc
{
  "status": "ok",                       // "ambiguous" | (HTTP 400 {"status":"invalid","issues":[…]})
  "spec": { … normalised spec … },
  "mode": "groups", "empty": false,
  "columns": [{"key","label","kind":"entity|field|measure|rank","type","unit","alias","field","entity_type"}],
  "rows": [{ "<column key>": value, "_refs": {"<column key>": "<entity id>"}, "_calc": {"<measure>": {…calculation record…}} }],
  "page": {"offset","size","total_rows","returned"},
  "scope": {"subject_entity","subjects_selected","subjects_considered","selection","fact_rows","expansion":[…]},
  "calculations": [ {"name","label","scope","value","unit","status","verified","n_scope","n_included","n_excluded","n_filtered_out","supporting":[…]} ],
  "comparison": null | {"labels","metrics":[{"key","values","all_equal","numeric":{"min","max","difference",…}}],"differing":[…]},
  "warnings": [{"code","message"}],
  "meta": {"data_version","elapsed_ms","cache_hit"}
}
```
Paging is a request property, not part of the spec: `POST /api/query/execute {"spec": {…}, "page": {"offset": 0, "size": 100}}` (max size 1000). `limit` truncates the result **set** (top N); paging slices it. Calculations and totals are always computed before paging.

## 10. REST API

| Method & path | Purpose |
|---|---|
| `GET /api/health` | Status, record counts, data version, whether contact fields are visible to this request. |
| `GET /api/schema` | Entities, fields (type, unit, coverage, sensitive/computed flags), relationships, operators, aggregations, unrecorded attributes, limits. |
| `GET /api/schema/values?entity=&field=` | Distinct values with counts (powers dropdowns). |
| `GET /api/schema/paths?from=&to=` | Shortest type-level relationship paths. |
| `POST /api/query/validate` | Validate and normalise a spec without running it. |
| `POST /api/query/execute` | Run a spec: `{spec, page?, include_supporting?, record?, saved_id?}`. |
| `GET /api/resolve?q=&entity=` | Entity resolution with explicit ambiguity. |
| `GET /api/search?q=` | Search all entities. |
| `GET /api/entity/<id>` · `/tree` · `/paths` | Detail, relationship tree, electrical paths (`direction=upstream|downstream`). |
| `GET /api/overview` · `/analytics` · `/quality` · `/presets` | Dashboard metrics, chart datasets, data-quality report, sample queries. |
| `GET/POST /api/saved`, `PUT/DELETE /api/saved/<id>` | Saved queries (validated before storing). |
| `GET/DELETE /api/history` | Executed-query history. |
| `POST /api/admin/reload` | Force a data reload (requires the access token). |

The dataset is re-indexed automatically when a JSON file changes on disk (checked at most once per second); otherwise the graph is built once and reused. Results are cached per (data version, access level, spec, page).

## 11. Error codes

Validation failures return HTTP 400 `{"status":"invalid","issues":[{"code","path","message","hint?"}]}` with **all** problems found, each pointing at a JSON path.

`UNKNOWN_KEY` `UNSUPPORTED_VERSION` `MISSING_FROM` `UNKNOWN_ENTITY` `INVALID_IDS` `ENTITY_NOT_FOUND` `ENTITY_TYPE_MISMATCH` `INVALID_REFS` `INVALID_ON_AMBIGUOUS` · `FIELD_NOT_FOUND` (with a hint when the attribute is unrecorded in the source workbook) `FIELD_RESTRICTED` `FIELD_TYPE_NOT_ALLOWED` `FIELD_NOT_NUMERIC` · `INVALID_CONDITION` `EMPTY_GROUP` `INVALID_NOT` `OPERATOR_NOT_ALLOWED` `MISSING_VALUE` `UNEXPECTED_VALUE` `INVALID_VALUE` `VALUE_NOT_NUMERIC` `VALUE_NOT_BOOLEAN` `CONDITION_TOO_DEEP` `TOO_MANY_CONDITIONS` `INVALID_EXISTS` `EXISTS_NOT_ALLOWED` · `INVALID_STEP` `INVALID_DIRECTION` `INVALID_RELATIONSHIP_PATH` `AMBIGUOUS_RELATIONSHIP` `INVALID_EXPAND` `INVALID_ALIAS` `DUPLICATE_ALIAS` `UNKNOWN_ALIAS` · `INVALID_GROUP_BY` `INVALID_MEASURE(S)` `UNKNOWN_FUNCTION` `MISSING_FIELD` `INVALID_NAME` `DUPLICATE_NAME` `INVALID_SELECT` `SELECT_NOT_GROUPED` `NO_COLUMNS` `HAVING_NEEDS_GROUPS` · `INVALID_ORDER_BY` `UNKNOWN_COLUMN` `INVALID_LIMIT` `RANK_NEEDS_ORDER` `INVALID_FLAG` `INVALID_TEXT`.

Execution-time: `ENTITY_NOT_RESOLVED` (a `refs` text matches nothing), `QUERY_TOO_LARGE`. Warnings (never errors): `PARTIAL_CALCULATION`, `UNSUPPORTED_CALCULATION`, `ENTITIES_IN_MULTIPLE_GROUPS`, `CONTACT_FIELDS_MASKED`.

## 12. Security and privacy

* Whitelisted keys/operators/functions/relationships only; no user text is evaluated (tests inject `__import__(...)`, SQL and template strings as values).
* Request bodies ≤ 1 MB; nesting, condition, step, measure, IN-list, fact-row and page-size limits.
* Contact fields (`mobile_no`, `email`, `alternate_contact`) are **masked in every response** and cannot be used in filters, grouping, aggregation or entity resolution (preventing inference through filters) unless the request carries `X-Access-Token` equal to the server's `IITM_ACCESS_TOKEN` (or the server runs with `IITM_ALLOW_CONTACTS=1` for local use). The data-quality report never prints contact values.
* The server binds to `127.0.0.1` by default; use a real WSGI server and TLS if exposed.
