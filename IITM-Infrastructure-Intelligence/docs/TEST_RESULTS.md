# Test results

Recorded on 2026-12-20 05:33 UTC with Python 3.12.3, pytest 9.2.0, Node v22.23.5. All figures below are copied from real runs of the commands shown; no test is marked passed unless it executed.

## Summary

| Suite | Command | Result |
|---|---|---|
| Backend (engine, API, data quality, security) | `python -m pytest tests -v` | **184 passed, 0 failed** (184 passed in 0.79s) |
| React UI against a live API | `tools/run_ui_tests.sh` | **10 passed**, 0 failed |
| Mutation check (injected bugs the suite must catch) | `python tools/mutation_check.py` | **10/10 injected bugs were detected by the test suite.** |

## Backend tests by file

| File | Tests | Result |
|---|---|---|
| `test_conditions.py` | 19 | 19 passed |
| `test_dataset_and_schema.py` | 12 | 12 passed |
| `test_engine_fixture.py` | 52 | 52 passed |
| `test_quality_api_determinism.py` | 19 | 19 passed |
| `test_real_data_oracle.py` | 18 | 18 passed |
| `test_spec_shorthands.py` | 6 | 6 passed |
| `test_validation_security.py` | 58 | 58 passed |

### Test inventory

Fixture answers are hand-computed in `tests/test_engine_fixture.py` (see its docstring truth table); real-data answers come from an independent plain-Python oracle in `tests/test_real_data_oracle.py`.

**test_conditions.py**

* eq string case insensitive by default - PASSED
* eq case sensitive option - PASSED
* eq numeric string field - PASSED
* ne is negation of eq and matches nulls - PASSED
* contains and starts with - PASSED
* greater less numeric - PASSED
* non numeric value never matches numeric comparison - PASSED
* between inclusive - PASSED
* in and not in - PASSED
* is null and is not null - PASSED
* list field contains - PASSED
* boolean computed field - PASSED
* and or not - PASSED
* nested groups - PASSED
* relationship exists with counts - PASSED
* exists with step filter and multi level - PASSED
* exists negated - PASSED
* empty result set - PASSED
* user text is never executed - PASSED

**test_dataset_and_schema.py**

* real counts match source files - PASSED
* source records are not modified - PASSED
* real edges all valid no duplicates - PASSED
* relationship catalogue discovered - PASSED
* fixture bad and duplicate edges - PASSED
* schema fields are discovered from data - PASSED
* unrecorded attributes flagged - PASSED
* field values for dropdowns - PASSED
* type paths - PASSED
* rack computed fields real - PASSED
* machine u size vs rack total are distinct fields - PASSED
* neighbors sorted deterministically - PASSED

**test_engine_fixture.py**

* lookup entity attributes - PASSED
* forward traversal - PASSED
* reverse traversal - PASSED
* multi level traversal to db - PASSED
* multiple paths branching from same alias - PASSED
* distinct entity resolution no double counting - PASSED
* optional vs required steps - PASSED
* reverse relationship existence orphans - PASSED
* counts - PASSED
* sums and missing value accounting - PASSED
* non numeric value excluded and reported - PASSED
* empty scope is unsupported not zero - PASSED
* avg min max sum storage - PASSED
* global totals use distinct entities - PASSED
* global aggregate without group by - PASSED
* global aggregate over empty set - PASSED
* count distinct and count with field - PASSED
* collect - PASSED
* measure filter conditional aggregate - PASSED
* group by department field dimension - PASSED
* group by multiple dimensions - PASSED
* group by machine attribute - PASSED
* group by pdu overlap warning - PASSED
* having clause - PASSED
* order desc top n and bottom n - PASSED
* nulls last both directions - PASSED
* multi key order and tiebreak - PASSED
* rank competition ranking with ties - PASSED
* natural sort of machine numbers - PASSED
* compare two machines - PASSED
* compare racs and needs two rows - PASSED
* scope selection uses filter but counts all racs - PASSED
* scope selection excludes people without machine in rac - PASSED
* scope partial power for person with missing value - PASSED
* scope totals count shared machine once - PASSED
* scope description is explicit - PASSED
* scope step filter restricts calculation when requested - PASSED
* total power of rac lists machines and missing - PASSED
* rack capacity - PASSED
* capacity totals - PASSED
* socket utilization and unrecorded totals - PASSED
* socket assignment status and duplicates - PASSED
* people whose machines span multiple racs - PASSED
* people whose machines connect to multiple pdus - PASSED
* machines on pdu with owners and location - PASSED
* racs for ups - PASSED
* downstream of db - PASSED
* machines with missing ip pdu or ups - PASSED
* machines ram and gpu in rac - PASSED
* department infrastructure - PASSED
* pagination and limit - PASSED
* distinct flag - PASSED

**test_quality_api_determinism.py**

* quality fixture detects every seeded problem - PASSED
* quality real data findings - PASSED
* quality never exposes contact values - PASSED
* quality does not modify data - PASSED
* api health and schema - PASSED
* api execute and validation errors - PASSED
* api ambiguity is 200 with candidates - PASSED
* api pagination - PASSED
* api privacy and token - PASSED
* api saved queries lifecycle - PASSED
* api history records and clears - PASSED
* api explorer endpoints - PASSED
* api overview analytics quality presets - PASSED
* api unknown endpoint and spa - PASSED
* graph loaded once across many queries - PASSED
* result cache hit and identical output - PASSED
* dataset reloads when files change - PASSED
* every preset is deterministic - PASSED
* thread safety of concurrent queries - PASSED

**test_real_data_oracle.py**

* total power all machines - PASSED
* total power rac01 is 13700 - PASSED
* per rac resource totals - PASSED
* per person totals match oracle - PASSED
* scope scenario on real data - PASSED
* no person in real data spans multiple racs - PASSED
* pdu connected machines - PASSED
* electrical paths rac01 - PASSED
* duplicate socket assignment - PASSED
* downstream of db1 - PASSED
* missing ip pdu ups - PASSED
* machines ram over 128 with rtx in rac01 - PASSED
* department storage and ram - PASSED
* rack capacity real data - PASSED
* pdu total sockets reported as unsupported - PASSED
* top 5 power ranking - PASSED
* avg matches oracle - PASSED
* all presets execute on real data - PASSED

**test_spec_shorthands.py**

* string shorthands equal long forms - PASSED
* select string shorthand - PASSED
* direction aliases out and in - PASSED
* relation and to may be omitted when unambiguous - PASSED
* default alias naming and duplicates - PASSED
* include supporting false drops lists but keeps accounting - PASSED

**test_validation_security.py**

* valid spec is normalised - PASSED
* test_invalid_specs_rejected_with_codes[not-an-object-INVALID_SPEC] - PASSED
* test_invalid_specs_rejected_with_codes[spec1-MISSING_FROM] - PASSED
* test_invalid_specs_rejected_with_codes[spec2-UNKNOWN_ENTITY] - PASSED
* test_invalid_specs_rejected_with_codes[spec3-UNKNOWN_KEY] - PASSED
* test_invalid_specs_rejected_with_codes[spec4-UNSUPPORTED_VERSION] - PASSED
* test_invalid_specs_rejected_with_codes[spec5-ENTITY_TYPE_MISMATCH] - PASSED
* test_invalid_specs_rejected_with_codes[spec6-ENTITY_NOT_FOUND] - PASSED
* test_invalid_specs_rejected_with_codes[spec7-FIELD_NOT_FOUND] - PASSED
* test_invalid_specs_rejected_with_codes[spec8-OPERATOR_NOT_ALLOWED] - PASSED
* test_invalid_specs_rejected_with_codes[spec9-OPERATOR_NOT_ALLOWED] - PASSED
* test_invalid_specs_rejected_with_codes[spec10-VALUE_NOT_NUMERIC] - PASSED
* test_invalid_specs_rejected_with_codes[spec11-INVALID_VALUE] - PASSED
* test_invalid_specs_rejected_with_codes[spec12-INVALID_VALUE] - PASSED
* test_invalid_specs_rejected_with_codes[spec13-MISSING_VALUE] - PASSED
* test_invalid_specs_rejected_with_codes[spec14-UNEXPECTED_VALUE] - PASSED
* test_invalid_specs_rejected_with_codes[spec15-EMPTY_GROUP] - PASSED
* test_invalid_specs_rejected_with_codes[spec16-INVALID_NOT] - PASSED
* test_invalid_specs_rejected_with_codes[spec17-UNKNOWN_KEY] - PASSED
* test_invalid_specs_rejected_with_codes[spec18-INVALID_CONDITION] - PASSED
* test_invalid_specs_rejected_with_codes[spec19-INVALID_RELATIONSHIP_PATH] - PASSED
* test_invalid_specs_rejected_with_codes[spec20-AMBIGUOUS_RELATIONSHIP] - PASSED
* test_invalid_specs_rejected_with_codes[spec21-INVALID_DIRECTION] - PASSED
* test_invalid_specs_rejected_with_codes[spec22-INVALID_ALIAS] - PASSED
* test_invalid_specs_rejected_with_codes[spec23-DUPLICATE_ALIAS] - PASSED
* test_invalid_specs_rejected_with_codes[spec24-INVALID_ALIAS] - PASSED
* test_invalid_specs_rejected_with_codes[spec25-UNKNOWN_FUNCTION] - PASSED
* test_invalid_specs_rejected_with_codes[spec26-MISSING_FIELD] - PASSED
* test_invalid_specs_rejected_with_codes[spec27-FIELD_NOT_NUMERIC] - PASSED
* test_invalid_specs_rejected_with_codes[spec28-UNKNOWN_ALIAS] - PASSED
* test_invalid_specs_rejected_with_codes[spec29-DUPLICATE_NAME] - PASSED
* test_invalid_specs_rejected_with_codes[spec30-FIELD_TYPE_NOT_ALLOWED] - PASSED
* test_invalid_specs_rejected_with_codes[spec31-None] - PASSED
* test_invalid_specs_rejected_with_codes[spec32-SELECT_NOT_GROUPED] - PASSED
* test_invalid_specs_rejected_with_codes[spec33-HAVING_NEEDS_GROUPS] - PASSED
* test_invalid_specs_rejected_with_codes[spec34-UNKNOWN_COLUMN] - PASSED
* test_invalid_specs_rejected_with_codes[spec35-INVALID_LIMIT] - PASSED
* test_invalid_specs_rejected_with_codes[spec36-INVALID_LIMIT] - PASSED
* test_invalid_specs_rejected_with_codes[spec37-RANK_NEEDS_ORDER] - PASSED
* test_invalid_specs_rejected_with_codes[spec38-INVALID_FLAG] - PASSED
* invalid spec raises before execution - PASSED
* multiple problems reported together - PASSED
* condition depth and size limits - PASSED
* unrecorded attribute error explains why - PASSED
* query too large guard - PASSED
* contact fields masked for restricted users - PASSED
* empty contact value stays empty not masked - PASSED
* test_contact_fields_cannot_be_probed_by_restricted_users[spec0] - PASSED
* test_contact_fields_cannot_be_probed_by_restricted_users[spec1] - PASSED
* test_contact_fields_cannot_be_probed_by_restricted_users[spec2] - PASSED
* resolve cannot search by email when restricted - PASSED
* resolve by every identifier type - PASSED
* ambiguous names are reported not guessed - PASSED
* partial match flagged and none - PASSED
* ambiguous ref stops execution - PASSED
* ambiguous ref with explicit ids or all - PASSED
* unresolvable ref is an error - PASSED
* same named people are never merged - PASSED

## UI tests (jsdom + React Testing Library, real HTTP calls to the Flask API)

* IITM Infrastructure Intelligence UI against the live API > overview shows real, engine-calculated metrics and flags unrecorded data
* IITM Infrastructure Intelligence UI against the live API > loads the cross-RAC example, runs it and exposes the calculation scope
* IITM Infrastructure Intelligence UI against the live API > builds a query from scratch with relationship step, calculation and grouping
* IITM Infrastructure Intelligence UI against the live API > adds nested filters and reports validation errors from the server
* IITM Infrastructure Intelligence UI against the live API > asks which record is meant when a name is ambiguous, then continues
* IITM Infrastructure Intelligence UI against the live API > explorer finds a machine, shows its details and complete electrical paths
* IITM Infrastructure Intelligence UI against the live API > explorer expands and collapses relationship branches
* IITM Infrastructure Intelligence UI against the live API > analytics and data-quality pages render engine output
* IITM Infrastructure Intelligence UI against the live API > saves a query, lists it, and reruns it from the saved list
* IITM Infrastructure Intelligence UI against the live API > contact details stay hidden without a token

## Mutation check

Each line is a deliberate bug applied to a temporary copy of the backend; the suite must fail.

```
CAUGHT   Selection filter leaks into the calculation scope (a fact row is dropped)
CAUGHT   Missing values counted as zero instead of excluded
CAUGHT   Duplicate edges double counted
CAUGHT   NULLs sorted first
CAUGHT   'ne' no longer the negation of 'eq'
CAUGHT   Contact fields unmasked
CAUGHT   Contact fields usable in filters
CAUGHT   Overall totals double count shared entities
CAUGHT   Rack used U ignores machine U sizes
CAUGHT   Ambiguous names silently resolved to the first match

10/10 injected bugs were detected by the test suite.
```

## Not covered by automated tests

* Real-browser rendering (no browser was available while building; the UI is exercised in jsdom, so visual layout and CSS were not verified automatically).
* Load/performance testing beyond the caching tests (the supplied dataset has 24 machines).
