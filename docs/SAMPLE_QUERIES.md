# Sample queries

Every sample is an ordinary query specification (see `QUERY_SPEC.md`) available in the UI under *Query builder -> Load an example query*, and via `GET /api/presets`. The result summaries below were produced by running each spec against the supplied dataset (restricted access, so contact fields are masked).

Run any of them from the command line:

```bash
curl -s -X POST http://127.0.0.1:5000/api/query/execute \
  -H 'Content-Type: application/json' \
  -d '{"spec": <paste spec>, "page": {"offset": 0, "size": 50}}'
```

## People with machines in RAC-01 - totals across ALL RACs

*Category:* Cross-entity  
Selection scope: people with >=1 machine in the RAC. Calculation scope: ALL of their machines, in every RAC (not only this one).

```json
{
 "from": {
  "entity": "PERSON"
 },
 "where": {
  "exists": {
   "path": [
    {
     "relation": "ASSOCIATED_WITH",
     "direction": "forward",
     "to": "MACHINE"
    },
    {
     "relation": "INSTALLED_IN",
     "direction": "forward",
     "to": "RAC",
     "filter": {
      "field": "rac_name",
      "op": "eq",
      "value": "RAC-01"
     }
    }
   ]
  }
 },
 "expand": [
  {
   "relation": "ASSOCIATED_WITH",
   "direction": "forward",
   "to": "MACHINE",
   "alias": "machine"
  },
  {
   "relation": "INSTALLED_IN",
   "direction": "forward",
   "to": "RAC",
   "alias": "rac",
   "from": "machine"
  }
 ],
 "group_by": [
  "subject"
 ],
 "select": [
  {
   "alias": "subject",
   "field": "department"
  }
 ],
 "measures": [
  {
   "name": "machines",
   "fn": "count",
   "alias": "machine"
  },
  {
   "name": "power_w",
   "fn": "sum",
   "alias": "machine",
   "field": "power_watts"
  },
  {
   "name": "ram_gb",
   "fn": "sum",
   "alias": "machine",
   "field": "memory_in_gb"
  },
  {
   "name": "storage_tb",
   "fn": "sum",
   "alias": "machine",
   "field": "storage_in_tb"
  },
  {
   "name": "racs",
   "fn": "collect",
   "alias": "rac",
   "field": "rac_name"
  },
  {
   "name": "machines_in_selected_rac",
   "fn": "count",
   "alias": "machine",
   "filter": {
    "exists": {
     "path": [
      {
       "relation": "INSTALLED_IN",
       "direction": "forward",
       "to": "RAC",
       "filter": {
        "field": "rac_name",
        "op": "eq",
        "value": "RAC-01"
       }
      }
     ]
    }
   }
  }
 ],
 "title": "People with machines in RAC-01 - totals across ALL RACs"
}
```

**Result on the supplied data:** 7 row(s), columns: `subject`, `subject.department`, `machines`, `power_w`, `ram_gb`, `storage_tb`, `racs`, `machines_in_selected_rac`.

| Calculation | Overall value | Unit | Included | Excluded | Status |
|---|---|---|---|---|---|
| Count of Machines (machine) | 13 | machines | 13 | 0 | complete |
| Sum of Recorded power rating (machine) | 13700 | W | 13 | 0 | complete |
| Sum of RAM (machine) | 4584 | GB | 13 | 0 | complete |
| Sum of Storage (machine) | 34 | TB | 13 | 0 | complete |
| List distinct values of RAC name (rac) | RAC-01 |  | 1 | 0 | complete |
| Count of Machines (machine) | 13 | machines | 13 | 0 | complete |

First rows:

| Person | Department | Count of Machines (machine) | Sum of Recorded power rating (machine) | Sum of RAM (machine) | Sum of Storage (machine) |
|---|---|---|---|---|---|
| MR.PRABHU RAJAGOPAL | MDS | 2 | 1300 | 1024 | 2 |
| NTCPWC - OE | OCEAN | 2 | 2400 | 1024 | 10 |
| Prof. Athi Narayanan | BT | 4 | 4950 | 600 | 6 |
| Prof. Hamsa priya | CY | 1 | 750 | 512 | 2 |
| Prof. Ranjith Kumar Nanda | PH | 2 | 1500 | 400 | 7 |

## Recorded power per person, grouped by RAC

*Category:* Power  
Sum of recorded power ratings of each person's machines inside each RAC.

```json
{
 "from": {
  "entity": "PERSON"
 },
 "expand": [
  {
   "relation": "ASSOCIATED_WITH",
   "direction": "forward",
   "to": "MACHINE",
   "alias": "machine"
  },
  {
   "relation": "INSTALLED_IN",
   "direction": "forward",
   "to": "RAC",
   "alias": "rac",
   "from": "machine"
  }
 ],
 "group_by": [
  "subject",
  "rac"
 ],
 "measures": [
  {
   "name": "machines",
   "fn": "count",
   "alias": "machine"
  },
  {
   "name": "power_w",
   "fn": "sum",
   "alias": "machine",
   "field": "power_watts"
  }
 ],
 "title": "Recorded power per person, grouped by RAC"
}
```

**Result on the supplied data:** 10 row(s), columns: `subject`, `rac`, `machines`, `power_w`.

| Calculation | Overall value | Unit | Included | Excluded | Status |
|---|---|---|---|---|---|
| Count of Machines (machine) | 24 | machines | 24 | 0 | complete |
| Sum of Recorded power rating (machine) | 25700 | W | 24 | 0 | complete |

First rows:

| Person | RAC (Rack) (rac) | Count of Machines (machine) | Sum of Recorded power rating (machine) |
|---|---|---|---|
| MR.PRABHU RAJAGOPAL | RAC-01 | 2 | 1300 |
| NTCPWC - OE | RAC-01 | 2 | 2400 |
| Prof. Ashwin Mahalingam | RAC-02 | 1 | 1200 |
| Prof. Athi Narayanan | RAC-01 | 4 | 4950 |
| Prof. Hamsa priya | RAC-01 | 1 | 750 |

## Machines connected to PDU1-ZG with owners and locations

*Category:* PDU  
Fact rows: PDU -> machine -> owner and rack.

```json
{
 "from": {
  "entity": "PDU",
  "refs": [
   "PDU1-ZG"
  ]
 },
 "expand": [
  {
   "relation": "CONNECTED_TO_PDU",
   "direction": "reverse",
   "to": "MACHINE",
   "alias": "machine"
  },
  {
   "relation": "ASSOCIATED_WITH",
   "direction": "reverse",
   "to": "PERSON",
   "alias": "owner",
   "from": "machine"
  },
  {
   "relation": "INSTALLED_IN",
   "direction": "forward",
   "to": "RAC",
   "alias": "rac",
   "from": "machine"
  }
 ],
 "select": [
  {
   "alias": "subject"
  },
  {
   "alias": "machine"
  },
  {
   "alias": "machine",
   "field": "power_watts"
  },
  {
   "alias": "owner"
  },
  {
   "alias": "rac"
  }
 ],
 "order_by": [
  {
   "by": "machine",
   "dir": "asc"
  }
 ],
 "title": "Machines connected to PDU1-ZG with owners and locations"
}
```

**Result on the supplied data:** 13 row(s), columns: `subject`, `machine`, `machine.power_watts`, `owner`, `rac`.

First rows:

| PDU | Machine (machine) | Recorded power rating (machine) | Person (owner) | RAC (Rack) (rac) |
|---|---|---|---|---|
| PDU1-ZG | M288 | 750 | Prof. Hamsa priya | RAC-01 |
| PDU1-ZG | M304 | 1200 | Prof.Manivannan | RAC-01 |
| PDU1-ZG | M305 | 1600 | Prof.Manivannan | RAC-01 |
| PDU1-ZG | M319 | 750 | Prof. Ranjith Kumar Nanda | RAC-01 |
| PDU1-ZG | M320 | 750 | Prof. Ranjith Kumar Nanda | RAC-01 |

## RACs containing machines associated with UPS3-ZG

*Category:* UPS  
UPS <- socket <- PDU <- machine -> RAC, grouped by RAC.

```json
{
 "from": {
  "entity": "UPS",
  "refs": [
   "UPS3-ZG"
  ]
 },
 "expand": [
  {
   "relation": "CONNECTED_TO_UPS",
   "direction": "reverse",
   "to": "SOCKET",
   "alias": "socket"
  },
  {
   "relation": "CONNECTED_TO_SOCKET",
   "direction": "reverse",
   "to": "PDU",
   "alias": "pdu"
  },
  {
   "relation": "CONNECTED_TO_PDU",
   "direction": "reverse",
   "to": "MACHINE",
   "alias": "machine"
  },
  {
   "relation": "INSTALLED_IN",
   "direction": "forward",
   "to": "RAC",
   "alias": "rac",
   "from": "machine"
  }
 ],
 "group_by": [
  "rac"
 ],
 "measures": [
  {
   "name": "machines",
   "fn": "count",
   "alias": "machine"
  },
  {
   "name": "power_w",
   "fn": "sum",
   "alias": "machine",
   "field": "power_watts"
  }
 ],
 "title": "RACs containing machines associated with UPS3-ZG"
}
```

**Result on the supplied data:** 2 row(s), columns: `rac`, `machines`, `power_w`.

| Calculation | Overall value | Unit | Included | Excluded | Status |
|---|---|---|---|---|---|
| Count of Machines (machine) | 24 | machines | 24 | 0 | complete |
| Sum of Recorded power rating (machine) | 25700 | W | 24 | 0 | complete |

First rows:

| RAC (Rack) (rac) | Count of Machines (machine) | Sum of Recorded power rating (machine) |
|---|---|---|
| RAC-01 | 13 | 13700 |
| RAC-02 | 11 | 12000 |

## People whose machines are distributed across multiple RACs

*Category:* Person  
Distinct RAC count per person > 1.

```json
{
 "from": {
  "entity": "PERSON"
 },
 "expand": [
  {
   "relation": "ASSOCIATED_WITH",
   "direction": "forward",
   "to": "MACHINE",
   "alias": "machine"
  },
  {
   "relation": "INSTALLED_IN",
   "direction": "forward",
   "to": "RAC",
   "alias": "rac",
   "from": "machine"
  }
 ],
 "group_by": [
  "subject"
 ],
 "measures": [
  {
   "name": "rac_count",
   "fn": "count_distinct",
   "alias": "rac"
  },
  {
   "name": "racs",
   "fn": "collect",
   "alias": "rac",
   "field": "rac_name"
  },
  {
   "name": "machines",
   "fn": "count",
   "alias": "machine"
  }
 ],
 "having": {
  "field": "rac_count",
  "op": "gt",
  "value": 1
 },
 "title": "People whose machines are distributed across multiple RACs"
}
```

**Result on the supplied data:** 0 row(s), columns: `subject`, `rac_count`, `racs`, `machines`.

| Calculation | Overall value | Unit | Included | Excluded | Status |
|---|---|---|---|---|---|
| Distinct count of RACs (rac) | 0 | racs | 0 | 0 | complete |
| List distinct values of RAC name (rac) |  |  | 0 | 0 | complete |
| Count of Machines (machine) | 0 | machines | 0 | 0 | complete |

*Empty result: no record in the supplied data satisfies this query.*

## Machines in RAC-01 with RAM > 128 GB and a GPU model containing 'RTX'

*Category:* Machine  
gpu_model is free text (no vendor field), so the match is by substring.

```json
{
 "from": {
  "entity": "MACHINE"
 },
 "where": {
  "op": "and",
  "conditions": [
   {
    "exists": {
     "path": [
      {
       "relation": "INSTALLED_IN",
       "direction": "forward",
       "to": "RAC",
       "filter": {
        "field": "rac_name",
        "op": "eq",
        "value": "RAC-01"
       }
      }
     ]
    }
   },
   {
    "field": "memory_in_gb",
    "op": "gt",
    "value": 128
   },
   {
    "field": "gpu_model",
    "op": "contains",
    "value": "RTX"
   }
  ]
 },
 "select": [
  {
   "alias": "subject"
  },
  {
   "alias": "subject",
   "field": "memory_in_gb"
  },
  {
   "alias": "subject",
   "field": "gpu_model"
  },
  {
   "alias": "subject",
   "field": "power_watts"
  }
 ],
 "title": "Machines in RAC-01 with RAM > 128 GB and a GPU model containing 'RTX'"
}
```

**Result on the supplied data:** 6 row(s), columns: `subject`, `subject.memory_in_gb`, `subject.gpu_model`, `subject.power_watts`.

First rows:

| Machine | RAM | GPU model | Recorded power rating |
|---|---|---|---|
| M327 | 200 | RTX 5080 | 1400 |
| M328 | 200 | RTX 5080 | 1400 |
| M320 | 200 | RTX 5080 | 750 |
| M319 | 200 | RTX 5080 | 750 |
| M458 | 512 | RTX 5090 | 1200 |

## Total storage and RAM per department

*Category:* Department  
Departments come from the people associated with each machine.

```json
{
 "from": {
  "entity": "PERSON"
 },
 "expand": [
  {
   "relation": "ASSOCIATED_WITH",
   "direction": "forward",
   "to": "MACHINE",
   "alias": "machine"
  }
 ],
 "group_by": [
  {
   "alias": "subject",
   "field": "department"
  }
 ],
 "measures": [
  {
   "name": "people",
   "fn": "count",
   "alias": "subject"
  },
  {
   "name": "machines",
   "fn": "count",
   "alias": "machine"
  },
  {
   "name": "ram_gb",
   "fn": "sum",
   "alias": "machine",
   "field": "memory_in_gb"
  },
  {
   "name": "storage_tb",
   "fn": "sum",
   "alias": "machine",
   "field": "storage_in_tb"
  }
 ],
 "order_by": [
  {
   "by": "storage_tb",
   "dir": "desc"
  }
 ],
 "title": "Total storage and RAM per department"
}
```

**Result on the supplied data:** 7 row(s), columns: `subject.department`, `people`, `machines`, `ram_gb`, `storage_tb`.

| Calculation | Overall value | Unit | Included | Excluded | Status |
|---|---|---|---|---|---|
| Count of People | 10 | people | 10 | 0 | complete |
| Count of Machines (machine) | 24 | machines | 24 | 0 | complete |
| Sum of RAM (machine) | 5684 | GB | 24 | 0 | complete |
| Sum of Storage (machine) | 63 | TB | 24 | 0 | complete |

First rows:

| Department | Count of People | Count of Machines (machine) | Sum of RAM (machine) | Sum of Storage (machine) |
|---|---|---|---|---|
| AM | 4 | 12 | 2024 | 35 |
| OCEAN | 1 | 2 | 1024 | 10 |
| PH | 1 | 2 | 400 | 7 |
| BT | 1 | 4 | 600 | 6 |
| CY | 1 | 1 | 512 | 2 |

## PDUs connected to machines owned by Prof. Athi Narayanan

*Category:* Person  
person -> machines -> PDUs.

```json
{
 "from": {
  "entity": "PERSON",
  "refs": [
   "Prof. Athi Narayanan"
  ]
 },
 "expand": [
  {
   "relation": "ASSOCIATED_WITH",
   "direction": "forward",
   "to": "MACHINE",
   "alias": "machine"
  },
  {
   "relation": "CONNECTED_TO_PDU",
   "direction": "forward",
   "to": "PDU",
   "alias": "pdu",
   "from": "machine"
  }
 ],
 "group_by": [
  "pdu"
 ],
 "measures": [
  {
   "name": "machines",
   "fn": "count",
   "alias": "machine"
  },
  {
   "name": "power_w",
   "fn": "sum",
   "alias": "machine",
   "field": "power_watts"
  }
 ],
 "title": "PDUs connected to machines owned by Prof. Athi Narayanan"
}
```

**Result on the supplied data:** 2 row(s), columns: `pdu`, `machines`, `power_w`.

| Calculation | Overall value | Unit | Included | Excluded | Status |
|---|---|---|---|---|---|
| Count of Machines (machine) | 4 | machines | 4 | 0 | complete |
| Sum of Recorded power rating (machine) | 4950 | W | 4 | 0 | complete |

First rows:

| PDU (pdu) | Count of Machines (machine) | Sum of Recorded power rating (machine) |
|---|---|---|
| PDU1-ZG | 4 | 4950 |
| PDU2-ZG | 4 | 4950 |

## Electrical connectivity paths of all machines in RAC-01

*Category:* Machine  
One row per distinct machine -> PDU -> socket -> UPS -> MCB -> DB chain.

```json
{
 "from": {
  "entity": "MACHINE"
 },
 "where": {
  "exists": {
   "path": [
    {
     "relation": "INSTALLED_IN",
     "direction": "forward",
     "to": "RAC",
     "filter": {
      "field": "rac_name",
      "op": "eq",
      "value": "RAC-01"
     }
    }
   ]
  }
 },
 "expand": [
  {
   "relation": "CONNECTED_TO_PDU",
   "direction": "forward",
   "to": "PDU",
   "alias": "pdu"
  },
  {
   "relation": "CONNECTED_TO_SOCKET",
   "direction": "forward",
   "to": "SOCKET",
   "alias": "socket"
  },
  {
   "relation": "CONNECTED_TO_UPS",
   "direction": "forward",
   "to": "UPS",
   "alias": "ups"
  },
  {
   "relation": "CONNECTED_TO_MCB",
   "direction": "forward",
   "to": "MCB",
   "alias": "mcb"
  },
  {
   "relation": "CONNECTED_TO_DB",
   "direction": "forward",
   "to": "DB",
   "alias": "db"
  }
 ],
 "select": [
  {
   "alias": "subject"
  },
  {
   "alias": "pdu"
  },
  {
   "alias": "socket"
  },
  {
   "alias": "ups"
  },
  {
   "alias": "mcb"
  },
  {
   "alias": "db"
  }
 ],
 "title": "Electrical connectivity paths of all machines in RAC-01"
}
```

**Result on the supplied data:** 78 row(s), columns: `subject`, `pdu`, `socket`, `ups`, `mcb`, `db`.

First rows:

| Machine | PDU (pdu) | Socket (socket) | UPS (ups) | MCB (mcb) | DB (Distribution Board) (db) |
|---|---|---|---|---|---|
| M325 | PDU1-ZG | Soc1-ZG | UPS3-ZG | MCB1DB1-ZG | DB1-ZG |
| M325 | PDU1-ZG | Soc1-ZG | UPS3-ZG | MCB2DB1-ZG | DB1-ZG |
| M325 | PDU1-ZG | Soc1-ZG | UPS3-ZG | MCB2DB1-ZG | DB2-ZG |
| M325 | PDU2-ZG | Soc3-ZG | UPS4-ZG | MCB1DB2-ZG | DB2-ZG |
| M325 | PDU2-ZG | Soc3-ZG | UPS4-ZG | MCB2DB1-ZG | DB1-ZG |

## People whose machines connect to multiple PDUs

*Category:* Person  
Distinct PDU count per person > 1.

```json
{
 "from": {
  "entity": "PERSON"
 },
 "expand": [
  {
   "relation": "ASSOCIATED_WITH",
   "direction": "forward",
   "to": "MACHINE",
   "alias": "machine"
  },
  {
   "relation": "CONNECTED_TO_PDU",
   "direction": "forward",
   "to": "PDU",
   "alias": "pdu",
   "from": "machine"
  }
 ],
 "group_by": [
  "subject"
 ],
 "measures": [
  {
   "name": "pdu_count",
   "fn": "count_distinct",
   "alias": "pdu"
  },
  {
   "name": "pdus",
   "fn": "collect",
   "alias": "pdu",
   "field": "pdu_name"
  },
  {
   "name": "machines",
   "fn": "count",
   "alias": "machine"
  }
 ],
 "having": {
  "field": "pdu_count",
  "op": "gt",
  "value": 1
 },
 "title": "People whose machines connect to multiple PDUs"
}
```

**Result on the supplied data:** 10 row(s), columns: `subject`, `pdu_count`, `pdus`, `machines`.

| Calculation | Overall value | Unit | Included | Excluded | Status |
|---|---|---|---|---|---|
| Distinct count of PDUs (pdu) | 5 | pdus | 5 | 0 | complete |
| List distinct values of PDU name (pdu) | PDU1-ZG, PDU2-ZG, PDU3-ZG, PDU4-ZG, ZG-Pdu2 |  | 5 | 0 | complete |
| Count of Machines (machine) | 24 | machines | 24 | 0 | complete |

First rows:

| Person | Distinct count of PDUs (pdu) | Count of Machines (machine) |
|---|---|---|
| MR.PRABHU RAJAGOPAL | 2 | 2 |
| NTCPWC - OE | 2 | 2 |
| Prof. Ashwin Mahalingam | 2 | 1 |
| Prof. Athi Narayanan | 2 | 4 |
| Prof. Hamsa priya | 2 | 1 |

## Compare RACs: machines, storage, RAM, recorded power

*Category:* RAC  
Side-by-side comparison of every RAC.

```json
{
 "from": {
  "entity": "RAC"
 },
 "expand": [
  {
   "relation": "INSTALLED_IN",
   "direction": "reverse",
   "to": "MACHINE",
   "alias": "machine"
  }
 ],
 "group_by": [
  "subject"
 ],
 "select": [
  {
   "alias": "subject",
   "field": "total_u"
  },
  {
   "alias": "subject",
   "field": "computed_used_u"
  },
  {
   "alias": "subject",
   "field": "utilization_pct"
  }
 ],
 "measures": [
  {
   "name": "machines",
   "fn": "count",
   "alias": "machine"
  },
  {
   "name": "ram_gb",
   "fn": "sum",
   "alias": "machine",
   "field": "memory_in_gb"
  },
  {
   "name": "storage_tb",
   "fn": "sum",
   "alias": "machine",
   "field": "storage_in_tb"
  },
  {
   "name": "power_w",
   "fn": "sum",
   "alias": "machine",
   "field": "power_watts"
  }
 ],
 "compare": true,
 "title": "Compare RACs: machines, storage, RAM, recorded power"
}
```

**Result on the supplied data:** 2 row(s), columns: `subject`, `subject.total_u`, `subject.computed_used_u`, `subject.utilization_pct`, `machines`, `ram_gb`, `storage_tb`, `power_w`.

| Calculation | Overall value | Unit | Included | Excluded | Status |
|---|---|---|---|---|---|
| Count of Machines (machine) | 24 | machines | 24 | 0 | complete |
| Sum of RAM (machine) | 5684 | GB | 24 | 0 | complete |
| Sum of Storage (machine) | 63 | TB | 24 | 0 | complete |
| Sum of Recorded power rating (machine) | 25700 | W | 24 | 0 | complete |

First rows:

| RAC (Rack) | Rack total U | Used U (sum of machine U sizes) | Rack utilisation | Count of Machines (machine) | Sum of RAM (machine) |
|---|---|---|---|---|---|
| RAC-01 | 42 | 35 | 83.33 | 13 | 4584 |
| RAC-02 | 42 | 28 | 66.67 | 11 | 1100 |

## Machines with missing IP, PDU or UPS information

*Category:* Data quality  
IP empty, OR no PDU, OR no PDU->socket->UPS path.

```json
{
 "from": {
  "entity": "MACHINE"
 },
 "where": {
  "op": "or",
  "conditions": [
   {
    "field": "ip_address",
    "op": "is_null"
   },
   {
    "op": "not",
    "conditions": [
     {
      "exists": {
       "path": [
        {
         "relation": "CONNECTED_TO_PDU",
         "direction": "forward",
         "to": "PDU"
        }
       ]
      }
     }
    ]
   },
   {
    "op": "not",
    "conditions": [
     {
      "exists": {
       "path": [
        {
         "relation": "CONNECTED_TO_PDU",
         "direction": "forward",
         "to": "PDU"
        },
        {
         "relation": "CONNECTED_TO_SOCKET",
         "direction": "forward",
         "to": "SOCKET"
        },
        {
         "relation": "CONNECTED_TO_UPS",
         "direction": "forward",
         "to": "UPS"
        }
       ]
      }
     }
    ]
   }
  ]
 },
 "select": [
  {
   "alias": "subject"
  },
  {
   "alias": "subject",
   "field": "ip_address"
  },
  {
   "alias": "subject",
   "field": "missing_fields"
  }
 ],
 "title": "Machines with missing IP, PDU or UPS information"
}
```

**Result on the supplied data:** 3 row(s), columns: `subject`, `subject.ip_address`, `subject.missing_fields`.

First rows:

| Machine | IP address | Missing fields |
|---|---|---|
| M325 | - | ['ip_address', 'power_source'] |
| M326 | - | ['ip_address'] |
| M328 | - | ['ip_address'] |

## Duplicate socket assignments

*Category:* Socket  
Sockets connected to more than one PDU.

```json
{
 "from": {
  "entity": "SOCKET"
 },
 "where": {
  "field": "connected_pdu_count",
  "op": "gt",
  "value": 1
 },
 "expand": [
  {
   "relation": "CONNECTED_TO_SOCKET",
   "direction": "reverse",
   "to": "PDU",
   "required": true,
   "alias": "pdu"
  }
 ],
 "select": [
  {
   "alias": "subject"
  },
  {
   "alias": "pdu"
  }
 ],
 "title": "Duplicate socket assignments"
}
```

**Result on the supplied data:** 2 row(s), columns: `subject`, `pdu`.

First rows:

| Socket | PDU (pdu) |
|---|---|
| Soc3-ZG | PDU2-ZG |
| Soc3-ZG | ZG-Pdu2 |

## All infrastructure downstream of DB1-ZG

*Category:* DB  
DB <- MCB <- UPS <- socket <- PDU <- machine (against edge direction).

```json
{
 "from": {
  "entity": "DB",
  "refs": [
   "DB1-ZG"
  ]
 },
 "expand": [
  {
   "relation": "CONNECTED_TO_DB",
   "direction": "reverse",
   "to": "MCB",
   "alias": "mcb"
  },
  {
   "relation": "CONNECTED_TO_MCB",
   "direction": "reverse",
   "to": "UPS",
   "alias": "ups"
  },
  {
   "relation": "CONNECTED_TO_UPS",
   "direction": "reverse",
   "to": "SOCKET",
   "alias": "socket"
  },
  {
   "relation": "CONNECTED_TO_SOCKET",
   "direction": "reverse",
   "to": "PDU",
   "alias": "pdu"
  },
  {
   "relation": "CONNECTED_TO_PDU",
   "direction": "reverse",
   "to": "MACHINE",
   "alias": "machine"
  }
 ],
 "select": [
  {
   "alias": "subject"
  },
  {
   "alias": "mcb"
  },
  {
   "alias": "ups"
  },
  {
   "alias": "socket"
  },
  {
   "alias": "pdu"
  },
  {
   "alias": "machine"
  }
 ],
 "title": "All infrastructure downstream of DB1-ZG"
}
```

**Result on the supplied data:** 72 row(s), columns: `subject`, `mcb`, `ups`, `socket`, `pdu`, `machine`.

First rows:

| DB (Distribution Board) | MCB (mcb) | UPS (ups) | Socket (socket) | PDU (pdu) | Machine (machine) |
|---|---|---|---|---|---|
| DB1-ZG | MCB1DB1-ZG | UPS3-ZG | Soc1-ZG | PDU1-ZG | M325 |
| DB1-ZG | MCB1DB1-ZG | UPS3-ZG | Soc1-ZG | PDU1-ZG | M326 |
| DB1-ZG | MCB1DB1-ZG | UPS3-ZG | Soc1-ZG | PDU1-ZG | M327 |
| DB1-ZG | MCB1DB1-ZG | UPS3-ZG | Soc1-ZG | PDU1-ZG | M328 |
| DB1-ZG | MCB1DB1-ZG | UPS3-ZG | Soc1-ZG | PDU1-ZG | M320 |

## All infrastructure associated with department AM

*Category:* Department  
Department people -> machines -> RAC and the full electrical chain.

```json
{
 "from": {
  "entity": "PERSON"
 },
 "where": {
  "field": "department",
  "op": "eq",
  "value": "AM"
 },
 "expand": [
  {
   "relation": "ASSOCIATED_WITH",
   "direction": "forward",
   "to": "MACHINE",
   "alias": "machine"
  },
  {
   "relation": "INSTALLED_IN",
   "direction": "forward",
   "to": "RAC",
   "alias": "rac",
   "from": "machine"
  },
  {
   "relation": "CONNECTED_TO_PDU",
   "direction": "forward",
   "to": "PDU",
   "alias": "pdu",
   "from": "machine"
  },
  {
   "relation": "CONNECTED_TO_SOCKET",
   "direction": "forward",
   "to": "SOCKET",
   "alias": "socket"
  },
  {
   "relation": "CONNECTED_TO_UPS",
   "direction": "forward",
   "to": "UPS",
   "alias": "ups"
  }
 ],
 "select": [
  {
   "alias": "subject"
  },
  {
   "alias": "machine"
  },
  {
   "alias": "rac"
  },
  {
   "alias": "pdu"
  },
  {
   "alias": "socket"
  },
  {
   "alias": "ups"
  }
 ],
 "title": "All infrastructure associated with department AM"
}
```

**Result on the supplied data:** 24 row(s), columns: `subject`, `machine`, `rac`, `pdu`, `socket`, `ups`.

First rows:

| Person | Machine (machine) | RAC (Rack) (rac) | PDU (pdu) | Socket (socket) | UPS (ups) |
|---|---|---|---|---|---|
| Prof.Manivannan | M305 | RAC-01 | PDU1-ZG | Soc1-ZG | UPS3-ZG |
| Prof.Manivannan | M305 | RAC-01 | ZG-Pdu2 | Soc3-ZG | UPS4-ZG |
| Prof.Manivannan | M304 | RAC-01 | PDU1-ZG | Soc1-ZG | UPS3-ZG |
| Prof.Manivannan | M304 | RAC-01 | ZG-Pdu2 | Soc3-ZG | UPS4-ZG |
| Prof. Sarith P Sathyan | M318 | RAC-02 | PDU3-ZG | Soc2-ZG | UPS3-ZG |

## Rack capacity report

*Category:* RAC  
Total / used / remaining U and utilisation per RAC.

```json
{
 "from": {
  "entity": "RAC"
 },
 "group_by": [
  "subject"
 ],
 "select": [
  {
   "alias": "subject",
   "field": "total_u"
  },
  {
   "alias": "subject",
   "field": "computed_used_u"
  },
  {
   "alias": "subject",
   "field": "computed_remaining_u"
  },
  {
   "alias": "subject",
   "field": "utilization_pct"
  },
  {
   "alias": "subject",
   "field": "machines_missing_u_size"
  },
  {
   "alias": "subject",
   "field": "positions_used_u"
  }
 ],
 "measures": [],
 "order_by": [
  {
   "by": "subject.utilization_pct",
   "dir": "desc"
  }
 ],
 "rank": true,
 "title": "Rack capacity report"
}
```

**Result on the supplied data:** 2 row(s), columns: `rank`, `subject`, `subject.total_u`, `subject.computed_used_u`, `subject.computed_remaining_u`, `subject.utilization_pct`, `subject.machines_missing_u_size`, `subject.positions_used_u`.

First rows:

| Rank | RAC (Rack) | Rack total U | Used U (sum of machine U sizes) | Remaining U | Rack utilisation |
|---|---|---|---|---|---|
| 1 | RAC-01 | 42 | 35 | 7 | 83.33 |
| 2 | RAC-02 | 42 | 28 | 14 | 66.67 |

## Top 5 machines by recorded power rating

*Category:* Power  
Ranking with rank column.

```json
{
 "from": {
  "entity": "MACHINE"
 },
 "expand": [
  {
   "relation": "INSTALLED_IN",
   "direction": "forward",
   "to": "RAC",
   "alias": "rac",
   "from": "subject"
  }
 ],
 "select": [
  {
   "alias": "subject"
  },
  {
   "alias": "subject",
   "field": "power_watts"
  },
  {
   "alias": "rac"
  }
 ],
 "order_by": [
  {
   "by": "subject.power_watts",
   "dir": "desc"
  }
 ],
 "rank": true,
 "limit": 5,
 "title": "Top 5 machines by recorded power rating"
}
```

**Result on the supplied data:** 5 row(s), columns: `rank`, `subject`, `subject.power_watts`, `rac`.

First rows:

| Rank | Machine | Recorded power rating | RAC (Rack) (rac) |
|---|---|---|---|
| 1 | M305 | 1600 | RAC-01 |
| 2 | M326 | 1400 | RAC-01 |
| 2 | M327 | 1400 | RAC-01 |
| 2 | M328 | 1400 | RAC-01 |
| 5 | M458 | 1200 | RAC-01 |

## Machines with incomplete records

*Category:* Data quality  
Computed missing_fields list per machine.

```json
{
 "from": {
  "entity": "MACHINE"
 },
 "where": {
  "field": "missing_field_count",
  "op": "gt",
  "value": 0
 },
 "select": [
  {
   "alias": "subject"
  },
  {
   "alias": "subject",
   "field": "missing_field_count"
  },
  {
   "alias": "subject",
   "field": "missing_fields"
  }
 ],
 "order_by": [
  {
   "by": "subject.missing_field_count",
   "dir": "desc"
  }
 ],
 "title": "Machines with incomplete records"
}
```

**Result on the supplied data:** 18 row(s), columns: `subject`, `subject.missing_field_count`, `subject.missing_fields`.

First rows:

| Machine | Missing field count | Missing fields |
|---|---|---|
| M1035 | 3 | ['hostname', 'power_source', 'u_size'] |
| M325 | 2 | ['ip_address', 'power_source'] |
| M305 | 2 | ['hostname', 'os'] |
| M304 | 2 | ['hostname', 'os'] |
| M369 | 2 | ['hostname', 'os'] |

## Compare machines M325 and M326

*Category:* Machine  
Side-by-side comparison of recorded hardware attributes.

```json
{
 "from": {
  "entity": "MACHINE",
  "refs": [
   "M325",
   "M326"
  ]
 },
 "select": [
  {
   "alias": "subject"
  },
  {
   "alias": "subject",
   "field": "machine_model"
  },
  {
   "alias": "subject",
   "field": "u_size"
  },
  {
   "alias": "subject",
   "field": "memory_in_gb"
  },
  {
   "alias": "subject",
   "field": "storage_in_tb"
  },
  {
   "alias": "subject",
   "field": "cpu_model"
  },
  {
   "alias": "subject",
   "field": "gpu_model"
  },
  {
   "alias": "subject",
   "field": "power_watts"
  },
  {
   "alias": "subject",
   "field": "power_source"
  },
  {
   "alias": "subject",
   "field": "ip_address"
  },
  {
   "alias": "subject",
   "field": "hostname"
  }
 ],
 "compare": true,
 "title": "Compare machines M325 and M326"
}
```

**Result on the supplied data:** 2 row(s), columns: `subject`, `subject.machine_model`, `subject.u_size`, `subject.memory_in_gb`, `subject.storage_in_tb`, `subject.cpu_model`, `subject.gpu_model`, `subject.power_watts`, `subject.power_source`, `subject.ip_address`, `subject.hostname`.

First rows:

| Machine | Machine model | Machine size | RAM | Storage | CPU model |
|---|---|---|---|---|---|
| M325 | supermicro | 2 | 100 | 1 | core i5 |
| M326 | supermicro | 4 | 100 | 1 | core i3 |

## Complete connectivity path of machine M325

*Category:* Machine  
Owner, location and every electrical chain row.

```json
{
 "from": {
  "entity": "MACHINE",
  "refs": [
   "M325"
  ]
 },
 "expand": [
  {
   "relation": "ASSOCIATED_WITH",
   "direction": "reverse",
   "to": "PERSON",
   "alias": "owner",
   "from": "subject"
  },
  {
   "relation": "INSTALLED_IN",
   "direction": "forward",
   "to": "RAC",
   "alias": "rac",
   "from": "subject"
  },
  {
   "relation": "CONNECTED_TO_PDU",
   "direction": "forward",
   "to": "PDU",
   "alias": "pdu",
   "from": "subject"
  },
  {
   "relation": "CONNECTED_TO_SOCKET",
   "direction": "forward",
   "to": "SOCKET",
   "alias": "socket"
  },
  {
   "relation": "CONNECTED_TO_UPS",
   "direction": "forward",
   "to": "UPS",
   "alias": "ups"
  },
  {
   "relation": "CONNECTED_TO_MCB",
   "direction": "forward",
   "to": "MCB",
   "alias": "mcb"
  },
  {
   "relation": "CONNECTED_TO_DB",
   "direction": "forward",
   "to": "DB",
   "alias": "db"
  }
 ],
 "select": [
  {
   "alias": "subject"
  },
  {
   "alias": "owner"
  },
  {
   "alias": "rac"
  },
  {
   "alias": "pdu"
  },
  {
   "alias": "socket"
  },
  {
   "alias": "ups"
  },
  {
   "alias": "mcb"
  },
  {
   "alias": "db"
  }
 ],
 "title": "Complete connectivity path of machine M325"
}
```

**Result on the supplied data:** 6 row(s), columns: `subject`, `owner`, `rac`, `pdu`, `socket`, `ups`, `mcb`, `db`.

First rows:

| Machine | Person (owner) | RAC (Rack) (rac) | PDU (pdu) | Socket (socket) | UPS (ups) |
|---|---|---|---|---|---|
| M325 | Prof. Athi Narayanan | RAC-01 | PDU1-ZG | Soc1-ZG | UPS3-ZG |
| M325 | Prof. Athi Narayanan | RAC-01 | PDU1-ZG | Soc1-ZG | UPS3-ZG |
| M325 | Prof. Athi Narayanan | RAC-01 | PDU1-ZG | Soc1-ZG | UPS3-ZG |
| M325 | Prof. Athi Narayanan | RAC-01 | PDU2-ZG | Soc3-ZG | UPS4-ZG |
| M325 | Prof. Athi Narayanan | RAC-01 | PDU2-ZG | Soc3-ZG | UPS4-ZG |
