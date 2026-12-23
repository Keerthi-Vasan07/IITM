# Data dictionary and entity-relationship catalogue

Generated from the supplied dataset (data version `ca24d9f2f8b72091`) by `tools/gen_docs.py`. Field lists, types and coverage are **discovered from the data**; labels/units come from the workbook headers (`backend/config.py`). Nothing here is invented.

## Source files

| File | Entity | Records | Internal ID format |
|---|---|---|---|
| person.json | PERSON | 10 | `PERSON0001` … `PERSON0010` |
| machine.json | MACHINE | 24 | `MACHINE0001` … `MACHINE0024` |
| rac.json | RAC | 2 | `RAC001` … `RAC002` |
| pdu.json | PDU | 5 | `PDU0001` … `PDU0005` |
| socket.json | SOCKET | 4 | `SOCKET0001` … `SOCKET0004` |
| ups.json | UPS | 2 | `UPS0001` … `UPS0002` |
| mcb.json | MCB | 3 | `MCB0001` … `MCB0003` |
| db.json | DB | 2 | `DB0001` … `DB0002` |
| power.json | POWER | 24 | `POWER0001` … `POWER0024` |
| edges.json | relationships | 142 | `EDGE00001` … |

Internal IDs (`PERSON0001`, `MACHINE0001`, …) are stable keys used by every edge. **Machine number** (`machine_number`, e.g. `M325`) is the human-facing machine identifier; it is a different field from the internal ID, from `machine_name` and from person names.

## Person (`PERSON`) - 10 records

Display field: `name`. Identifier fields used for entity resolution: `id`, `name`, `email`.

| Field | Label | Type | Unit | Recorded | Notes |
|---|---|---|---|---|---|
| `id` | ID | string |  | 10/10 |  |
| `name` | Name | string |  | 10/10 |  |
| `department` | Department | string |  | 10/10 |  |
| `mobile_no` | Mobile no. | string |  | 0/10 | contact info: masked unless authorised; **never recorded** |
| `email` | Email | string |  | 8/10 | contact info: masked unless authorised |
| `alternate_contact` | Alternate contact | string |  | 5/10 | contact info: masked unless authorised |
| `source_sheet` | Source sheet | string |  | 10/10 |  |

## Machine (`MACHINE`) - 24 records

Display field: `machine_number`. Identifier fields used for entity resolution: `id`, `machine_number`, `hostname`, `ip_address`, `machine_name`.

| Field | Label | Type | Unit | Recorded | Notes |
|---|---|---|---|---|---|
| `id` | ID | string |  | 24/24 |  |
| `machine_number` | Machine number | string |  | 24/24 |  |
| `date` | Date | string |  | 6/24 |  |
| `machine_name` | Machine name | string |  | 24/24 |  |
| `machine_model` | Machine model | string |  | 24/24 |  |
| `u_model` | U model | string |  | 23/24 |  |
| `u_size` | Machine size | number | U | 23/24 |  |
| `positions` | Rack positions | list |  | 24/24 |  |
| `hostname` | Hostname | string |  | 9/24 |  |
| `ip_address` | IP address | string |  | 21/24 |  |
| `nodes` | Nodes | string |  | 0/24 | **never recorded** |
| `network_port_opened` | Network port opened | number |  | 19/24 |  |
| `os` | Operating system | string |  | 20/24 |  |
| `storage_in_tb` | Storage | number | TB | 24/24 |  |
| `memory_in_gb` | RAM | number | GB | 24/24 |  |
| `cpu_model` | CPU model | string |  | 24/24 |  |
| `cpu_freq_mhz` | CPU frequency | number | MHz | 24/24 |  |
| `gpu_model` | GPU model | string |  | 24/24 |  |
| `gpu_details` | GPU details | string |  | 24/24 |  |
| `power_source` | Power source | string |  | 22/24 |  |
| `power_watts` | Recorded power rating | number | W | 24/24 |  |
| `asset_status` | Asset status | string |  | 0/24 | **never recorded** |
| `source_sheet` | Source sheet | string |  | 24/24 |  |

Computed fields (derived by trusted Python from recorded data; usable like normal fields):

| Field | Type | Unit | Definition |
|---|---|---|---|
| `missing_fields` | list |  | Recorded-field and relationship gaps (see config.MACHINE_COMPLETENESS_*). |
| `missing_field_count` | number | fields | Number of entries in missing_fields. |
| `completeness_pct` | number | % | Share of the 14 completeness checks that are satisfied. |
| `ip_address_valid` | boolean |  | True/False for recorded values; NULL when no IP is recorded. |

## RAC (Rack) (`RAC`) - 2 records

Display field: `rac_name`. Identifier fields used for entity resolution: `id`, `rac_name`.

| Field | Label | Type | Unit | Recorded | Notes |
|---|---|---|---|---|---|
| `id` | ID | string |  | 2/2 |  |
| `rac_name` | RAC name | string |  | 2/2 |  |
| `total_u` | Rack total U | number | U | 2/2 |  |
| `used_u` | Rack used U (stored) | number | U | 2/2 |  |
| `remaining_u` | Rack remaining U (stored) | number | U | 2/2 |  |
| `source_sheet` | Source sheet | string |  | 2/2 |  |

Computed fields (derived by trusted Python from recorded data; usable like normal fields):

| Field | Type | Unit | Definition |
|---|---|---|---|
| `machine_count` | number | machines | Distinct machines with an INSTALLED_IN edge to this RAC. |
| `computed_used_u` | number | U | Sum of recorded u_size of machines in the rack. Machines without a recorded u_size contribute nothing (see machines_missing_u_size). |
| `computed_remaining_u` | number | U | total_u minus computed_used_u. |
| `utilization_pct` | number | % | computed_used_u / total_u x 100. |
| `machines_missing_u_size` | number | machines | Machines in the rack whose u_size is missing, so their U usage is unknown. |
| `positions_used_u` | number | U | Number of distinct rack positions (P1..P42) listed on the rack's machines. Can exceed computed_used_u when a machine has positions but no u_size. |

## PDU (`PDU`) - 5 records

Display field: `pdu_name`. Identifier fields used for entity resolution: `id`, `pdu_name`.

| Field | Label | Type | Unit | Recorded | Notes |
|---|---|---|---|---|---|
| `id` | ID | string |  | 5/5 |  |
| `pdu_name` | PDU name | string |  | 5/5 |  |
| `source_sheet` | Source sheet | string |  | 5/5 |  |
| `used_sockets` | PDU used sockets (linked) | number | sockets | 5/5 |  |
| `total_sockets` | PDU total sockets | number | sockets | 0/5 | **never recorded** |
| `remaining_sockets` | PDU remaining sockets | number | sockets | 0/5 | **never recorded** |

Computed fields (derived by trusted Python from recorded data; usable like normal fields):

| Field | Type | Unit | Definition |
|---|---|---|---|
| `linked_machine_count` | number | machines | Distinct machines with a CONNECTED_TO_PDU edge to this PDU. |
| `linked_socket_count` | number | sockets | Distinct SOCKET entities this PDU is connected to. |
| `available_sockets` | number | sockets | total_sockets - used_sockets. NULL while total_sockets is not recorded. |
| `socket_utilization_pct` | number | % | used_sockets / total_sockets x 100. NULL while total_sockets is not recorded. |

## Socket (`SOCKET`) - 4 records

Display field: `socket_name`. Identifier fields used for entity resolution: `id`, `socket_name`.

| Field | Label | Type | Unit | Recorded | Notes |
|---|---|---|---|---|---|
| `id` | ID | string |  | 4/4 |  |
| `socket_name` | Socket name | string |  | 4/4 |  |
| `source_sheet` | Source sheet | string |  | 4/4 |  |

Computed fields (derived by trusted Python from recorded data; usable like normal fields):

| Field | Type | Unit | Definition |
|---|---|---|---|
| `connected_pdu_count` | number | PDUs | Distinct PDUs plugged into this socket (>1 is a duplicate socket assignment). |
| `assignment_status` | string |  | unassigned (no PDU) / assigned (one PDU) / duplicate (several PDUs). |

## UPS (`UPS`) - 2 records

Display field: `ups_name`. Identifier fields used for entity resolution: `id`, `ups_name`.

| Field | Label | Type | Unit | Recorded | Notes |
|---|---|---|---|---|---|
| `id` | ID | string |  | 2/2 |  |
| `ups_name` | UPS name | string |  | 2/2 |  |
| `source_sheet` | Source sheet | string |  | 2/2 |  |
| `battery_banks` | Battery banks | list |  | 2/2 |  |

## MCB (`MCB`) - 3 records

Display field: `mcb_name`. Identifier fields used for entity resolution: `id`, `mcb_name`.

| Field | Label | Type | Unit | Recorded | Notes |
|---|---|---|---|---|---|
| `id` | ID | string |  | 3/3 |  |
| `mcb_name` | MCB name | string |  | 3/3 |  |
| `source_sheet` | Source sheet | string |  | 3/3 |  |

## DB (Distribution Board) (`DB`) - 2 records

Display field: `db_name`. Identifier fields used for entity resolution: `id`, `db_name`.

| Field | Label | Type | Unit | Recorded | Notes |
|---|---|---|---|---|---|
| `id` | ID | string |  | 2/2 |  |
| `db_name` | DB name | string |  | 2/2 |  |
| `source_sheet` | Source sheet | string |  | 2/2 |  |

## Power record (`POWER`) - 24 records

Display field: `id`. Identifier fields used for entity resolution: `id`.

| Field | Label | Type | Unit | Recorded | Notes |
|---|---|---|---|---|---|
| `id` | ID | string |  | 24/24 |  |
| `power_source` | Power source | string |  | 22/24 |  |
| `power_watts` | Recorded power rating | number | W | 24/24 |  |
| `source_sheet` | Source sheet | string |  | 24/24 |  |

## Relationship catalogue

Edge direction in the source data runs **consumer to supplier** (against the flow of electricity).

| Relationship (stored direction) | Edges | Max targets per source | Max sources per target | Forward label | Reverse label |
|---|---|---|---|---|---|
| `MACHINE` -[CONNECTED_TO_PDU]-> `PDU` | 48 | 2 | 13 | connected PDUs | connected machines |
| `MACHINE` -[INSTALLED_IN]-> `RAC` | 24 | 1 | 13 | installed in RAC | installed machines |
| `MACHINE` -[POWERED_BY]-> `POWER` | 24 | 1 | 1 | power record | machine |
| `MCB` -[CONNECTED_TO_DB]-> `DB` | 4 | 2 | 2 | connected DBs | connected MCBs |
| `PDU` -[CONNECTED_TO_SOCKET]-> `SOCKET` | 5 | 1 | 2 | connected sockets | connected PDUs |
| `PDU` -[INSTALLED_IN]-> `RAC` | 5 | 1 | 3 | installed in RAC | installed PDUs |
| `PERSON` -[ASSOCIATED_WITH]-> `MACHINE` | 24 | 7 | 1 | associated machines | associated people |
| `SOCKET` -[CONNECTED_TO_UPS]-> `UPS` | 4 | 1 | 2 | connected UPS | connected sockets |
| `UPS` -[CONNECTED_TO_MCB]-> `MCB` | 4 | 2 | 2 | connected MCBs | connected UPS |

Max fan-out columns are observed values, not enforced constraints: they show where one-to-one assumptions do not hold (e.g. a person with many machines, a socket fed by two PDUs).

### Entity-relationship diagram

```
PERSON --ASSOCIATED_WITH--> MACHINE --INSTALLED_IN--> RAC <--INSTALLED_IN-- PDU
                               |  \--POWERED_BY--> POWER
                               \--CONNECTED_TO_PDU--> PDU --CONNECTED_TO_SOCKET--> SOCKET
                                                                 --CONNECTED_TO_UPS--> UPS
                                                                 --CONNECTED_TO_MCB--> MCB --CONNECTED_TO_DB--> DB
```

Electrical chain (consumer to supplier): `MACHINE -> PDU -> SOCKET -> UPS -> MCB -> DB`. "Downstream of a DB" therefore means walking these edges in reverse.

## Interpretation notes

* **SOCKET** is the supply socket a PDU is plugged into (`PDU -CONNECTED_TO_SOCKET-> SOCKET`). There is no machine-to-socket or PDU-outlet-level data, so a machine's socket is reached through its PDU(s). `pdu.used_sockets` is the number of distinct sockets linked to the PDU (derived by the generator); `pdu.total_sockets` is `null` for every PDU, so free-socket counts and socket utilisation cannot be computed and are reported as *not recorded*.
* **Power in Watts** (`power_watts`) is a recorded power rating, not measured consumption.
* **Rack total U** (`total_u`, 42 here - the project default `DEFAULT_RAC_U` in `generate_json_v2.py`) and **machine U size** (`u_size`) are different values.
* **No zone information** exists in the dataset; none is inferred.
* UPS capacity, MCB rating, DB rating and battery-bank identifiers: the workbook has columns for them but they are empty (`ups.battery_banks` is an empty list for every UPS). They are not modelled as fields.
* A single `UPS`, `MCB` or `DB` entity may appear on several racks because entities are keyed by name across sheets (e.g. `UPS3-ZG` serves RAC-01 and RAC-02). Paths therefore follow the recorded edges, including cross-lane ones.
