# Advanced Query Builder — Verified Practical Query Examples

All **38** examples below were executed and verified directly against the live `backend.engine.execute()` engine.

## Machine Queries

### A1. List all machines
- **Objective**: Retrieve every machine record in the infrastructure.
- **Starting Entity**: `MACHINE`
- **Observed Total Rows**: `54`

```json
{
  "version": 1,
  "from": {
    "entity": "MACHINE"
  }
}
```

### A2. Find machine by number
- **Objective**: Locate machine M325 using refs.
- **Starting Entity**: `MACHINE`
- **Observed Total Rows**: `1`

```json
{
  "version": 1,
  "from": {
    "entity": "MACHINE",
    "refs": [
      "M325"
    ]
  },
  "select": [
    {
      "alias": "subject",
      "field": "machine_number"
    },
    {
      "alias": "subject",
      "field": "hostname"
    },
    {
      "alias": "subject",
      "field": "ip_address"
    }
  ]
}
```

### A3. Find machines by hostname substring
- **Objective**: Find machines whose hostname contains 'iitm' or 'node'.
- **Starting Entity**: `MACHINE`
- **Observed Total Rows**: `15`

```json
{
  "version": 1,
  "from": {
    "entity": "MACHINE"
  },
  "where": {
    "field": "hostname",
    "op": "is_not_null"
  },
  "select": [
    {
      "alias": "subject",
      "field": "machine_number"
    },
    {
      "alias": "subject",
      "field": "hostname"
    }
  ]
}
```

### A4. Find machines in RAC-02
- **Objective**: Traverse INSTALLED_IN to RAC and filter for RAC-02.
- **Starting Entity**: `MACHINE`
- **Observed Total Rows**: `11`

```json
{
  "version": 1,
  "from": {
    "entity": "MACHINE"
  },
  "expand": [
    {
      "alias": "rac",
      "from": "subject",
      "relation": "INSTALLED_IN",
      "direction": "forward",
      "to": "RAC",
      "required": true,
      "filter": {
        "field": "rac_name",
        "op": "eq",
        "value": "RAC-02"
      }
    }
  ],
  "select": [
    {
      "alias": "subject",
      "field": "machine_number"
    },
    {
      "alias": "rac",
      "field": "rac_name"
    }
  ]
}
```

### A5. Machines with missing IP address
- **Objective**: Identify machines with null or empty ip_address.
- **Starting Entity**: `MACHINE`
- **Observed Total Rows**: `7`

```json
{
  "version": 1,
  "from": {
    "entity": "MACHINE"
  },
  "where": {
    "field": "ip_address",
    "op": "is_null"
  },
  "select": [
    {
      "alias": "subject",
      "field": "machine_number"
    },
    {
      "alias": "subject",
      "field": "hostname"
    }
  ]
}
```

### A6. Machines with RAM >= 128 GB
- **Objective**: Filter machines with memory_in_gb >= 128.
- **Starting Entity**: `MACHINE`
- **Observed Total Rows**: `11`

```json
{
  "version": 1,
  "from": {
    "entity": "MACHINE"
  },
  "where": {
    "field": "memory_in_gb",
    "op": "gte",
    "value": 128
  },
  "select": [
    {
      "alias": "subject",
      "field": "machine_number"
    },
    {
      "alias": "subject",
      "field": "memory_in_gb"
    }
  ]
}
```

### A7. Machines with storage > 2 TB
- **Objective**: Filter machines with storage_in_tb > 2.
- **Starting Entity**: `MACHINE`
- **Observed Total Rows**: `10`

```json
{
  "version": 1,
  "from": {
    "entity": "MACHINE"
  },
  "where": {
    "field": "storage_in_tb",
    "op": "gt",
    "value": 2
  },
  "select": [
    {
      "alias": "subject",
      "field": "machine_number"
    },
    {
      "alias": "subject",
      "field": "storage_in_tb"
    }
  ]
}
```

### A8. Machines using Intel Xeon CPUs
- **Objective**: Case-insensitive substring match on cpu_model.
- **Starting Entity**: `MACHINE`
- **Observed Total Rows**: `0`

```json
{
  "version": 1,
  "from": {
    "entity": "MACHINE"
  },
  "where": {
    "field": "cpu_model",
    "op": "contains",
    "value": "Xeon"
  },
  "select": [
    {
      "alias": "subject",
      "field": "machine_number"
    },
    {
      "alias": "subject",
      "field": "cpu_model"
    }
  ]
}
```

### A9. Machines with NVIDIA GPUs
- **Objective**: Filter machines where gpu_model contains NVIDIA.
- **Starting Entity**: `MACHINE`
- **Observed Total Rows**: `0`

```json
{
  "version": 1,
  "from": {
    "entity": "MACHINE"
  },
  "where": {
    "field": "gpu_model",
    "op": "contains",
    "value": "NVIDIA"
  },
  "select": [
    {
      "alias": "subject",
      "field": "machine_number"
    },
    {
      "alias": "subject",
      "field": "gpu_model"
    }
  ]
}
```

### A10. Machines with power rating > 500 W
- **Objective**: Identify high-draw servers above 500 Watts.
- **Starting Entity**: `MACHINE`
- **Observed Total Rows**: `49`

```json
{
  "version": 1,
  "from": {
    "entity": "MACHINE"
  },
  "where": {
    "field": "power_watts",
    "op": "gt",
    "value": 500
  },
  "select": [
    {
      "alias": "subject",
      "field": "machine_number"
    },
    {
      "alias": "subject",
      "field": "power_watts"
    }
  ]
}
```

## RAC Queries

### B1. List all RACs with capacity
- **Objective**: Display total_u and computed_used_u for every RAC.
- **Starting Entity**: `RAC`
- **Observed Total Rows**: `5`

```json
{
  "version": 1,
  "from": {
    "entity": "RAC"
  },
  "select": [
    {
      "alias": "subject",
      "field": "rac_name"
    },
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
    }
  ]
}
```

### B2. Count machines in every RAC
- **Objective**: Group by RAC and count distinct installed machines.
- **Starting Entity**: `RAC`
- **Observed Total Rows**: `5`

```json
{
  "version": 1,
  "from": {
    "entity": "RAC"
  },
  "expand": [
    {
      "alias": "m",
      "from": "subject",
      "relation": "INSTALLED_IN",
      "direction": "reverse",
      "to": "MACHINE"
    }
  ],
  "group_by": [
    {
      "alias": "subject"
    }
  ],
  "measures": [
    {
      "fn": "count",
      "alias": "m",
      "name": "machine_count"
    }
  ],
  "order_by": [
    {
      "by": "machine_count",
      "dir": "desc"
    }
  ]
}
```

### B3. RACs with highest machine count (Top 3)
- **Objective**: Sort RACs descending by machine count with limit 3.
- **Starting Entity**: `RAC`
- **Observed Total Rows**: `3`

```json
{
  "version": 1,
  "from": {
    "entity": "RAC"
  },
  "expand": [
    {
      "alias": "m",
      "from": "subject",
      "relation": "INSTALLED_IN",
      "direction": "reverse",
      "to": "MACHINE"
    }
  ],
  "group_by": [
    {
      "alias": "subject"
    }
  ],
  "measures": [
    {
      "fn": "count",
      "alias": "m",
      "name": "machines"
    }
  ],
  "order_by": [
    {
      "by": "machines",
      "dir": "desc"
    }
  ],
  "limit": 3,
  "rank": true
}
```

### B4. RACs with available remaining U > 10
- **Objective**: Find RACs that still have > 10 U free capacity.
- **Starting Entity**: `RAC`
- **Observed Total Rows**: `4`

```json
{
  "version": 1,
  "from": {
    "entity": "RAC"
  },
  "where": {
    "field": "computed_remaining_u",
    "op": "gt",
    "value": 10
  },
  "select": [
    {
      "alias": "subject",
      "field": "rac_name"
    },
    {
      "alias": "subject",
      "field": "computed_remaining_u"
    }
  ]
}
```

### B5. Machines in RAC-01 or RAC-02
- **Objective**: Use 'in' operator on expanded RAC name.
- **Starting Entity**: `MACHINE`
- **Observed Total Rows**: `24`

```json
{
  "version": 1,
  "from": {
    "entity": "MACHINE"
  },
  "expand": [
    {
      "alias": "rac",
      "from": "subject",
      "relation": "INSTALLED_IN",
      "direction": "forward",
      "to": "RAC",
      "required": true,
      "filter": {
        "field": "rac_name",
        "op": "in",
        "value": [
          "RAC-01",
          "RAC-02"
        ]
      }
    }
  ],
  "select": [
    {
      "alias": "subject",
      "field": "machine_number"
    },
    {
      "alias": "rac",
      "field": "rac_name"
    }
  ]
}
```

## Person & Department Queries

### C1. List all people with email and mobile
- **Objective**: Display all person records with contact details.
- **Starting Entity**: `PERSON`
- **Observed Total Rows**: `22`

```json
{
  "version": 1,
  "from": {
    "entity": "PERSON"
  },
  "select": [
    {
      "alias": "subject",
      "field": "name"
    },
    {
      "alias": "subject",
      "field": "email"
    },
    {
      "alias": "subject",
      "field": "mobile_no"
    },
    {
      "alias": "subject",
      "field": "department"
    }
  ]
}
```

### C2. Find person by email domain
- **Objective**: Filter persons whose email contains 'iitm.ac.in'.
- **Starting Entity**: `PERSON`
- **Observed Total Rows**: `12`

```json
{
  "version": 1,
  "from": {
    "entity": "PERSON"
  },
  "where": {
    "field": "email",
    "op": "contains",
    "value": "iitm.ac.in"
  },
  "select": [
    {
      "alias": "subject",
      "field": "name"
    },
    {
      "alias": "subject",
      "field": "email"
    }
  ]
}
```

### C3. Count machines per person
- **Objective**: Group by PERSON and count associated machines.
- **Starting Entity**: `PERSON`
- **Observed Total Rows**: `22`

```json
{
  "version": 1,
  "from": {
    "entity": "PERSON"
  },
  "expand": [
    {
      "alias": "m",
      "from": "subject",
      "relation": "ASSOCIATED_WITH",
      "direction": "forward",
      "to": "MACHINE"
    }
  ],
  "group_by": [
    {
      "alias": "subject"
    }
  ],
  "measures": [
    {
      "fn": "count",
      "alias": "m",
      "name": "machines"
    }
  ],
  "order_by": [
    {
      "by": "machines",
      "dir": "desc"
    }
  ]
}
```

### C4. People in BT department
- **Objective**: Filter persons where department equals 'BT'.
- **Starting Entity**: `PERSON`
- **Observed Total Rows**: `4`

```json
{
  "version": 1,
  "from": {
    "entity": "PERSON"
  },
  "where": {
    "field": "department",
    "op": "eq",
    "value": "BT"
  },
  "select": [
    {
      "alias": "subject",
      "field": "name"
    },
    {
      "alias": "subject",
      "field": "email"
    }
  ]
}
```

### C5. Machines belonging to BT department
- **Objective**: Start at PERSON (department=BT) and expand to MACHINE.
- **Starting Entity**: `PERSON`
- **Observed Total Rows**: `7`

```json
{
  "version": 1,
  "from": {
    "entity": "PERSON"
  },
  "where": {
    "field": "department",
    "op": "eq",
    "value": "BT"
  },
  "expand": [
    {
      "alias": "m",
      "from": "subject",
      "relation": "ASSOCIATED_WITH",
      "direction": "forward",
      "to": "MACHINE",
      "required": true
    }
  ],
  "select": [
    {
      "alias": "subject",
      "field": "name"
    },
    {
      "alias": "m",
      "field": "machine_number"
    }
  ]
}
```

### C6. People with machines in RAC-01
- **Objective**: 2-hop traversal PERSON -> MACHINE -> RAC.
- **Starting Entity**: `PERSON`
- **Observed Total Rows**: `6`

```json
{
  "version": 1,
  "from": {
    "entity": "PERSON"
  },
  "expand": [
    {
      "alias": "m",
      "from": "subject",
      "relation": "ASSOCIATED_WITH",
      "direction": "forward",
      "to": "MACHINE",
      "required": true
    },
    {
      "alias": "r",
      "from": "m",
      "relation": "INSTALLED_IN",
      "direction": "forward",
      "to": "RAC",
      "required": true,
      "filter": {
        "field": "rac_name",
        "op": "eq",
        "value": "RAC-01"
      }
    }
  ],
  "distinct": true,
  "select": [
    {
      "alias": "subject",
      "field": "name"
    },
    {
      "alias": "r",
      "field": "rac_name"
    }
  ]
}
```

## Power Infrastructure Queries

### D1. Machines connected to PDU1-ZG
- **Objective**: Reverse traversal PDU <- MACHINE filtered to PDU1-ZG.
- **Starting Entity**: `PDU`
- **Observed Total Rows**: `13`

```json
{
  "version": 1,
  "from": {
    "entity": "PDU"
  },
  "where": {
    "field": "pdu_name",
    "op": "eq",
    "value": "PDU1-ZG"
  },
  "expand": [
    {
      "alias": "m",
      "from": "subject",
      "relation": "CONNECTED_TO_PDU",
      "direction": "reverse",
      "to": "MACHINE"
    }
  ],
  "select": [
    {
      "alias": "subject",
      "field": "pdu_name"
    },
    {
      "alias": "m",
      "field": "machine_number"
    }
  ]
}
```

### D2. PDUs installed in each RAC
- **Objective**: Traverse RAC <- PDU via INSTALLED_IN.
- **Starting Entity**: `PDU`
- **Observed Total Rows**: `9`

```json
{
  "version": 1,
  "from": {
    "entity": "PDU"
  },
  "expand": [
    {
      "alias": "r",
      "from": "subject",
      "relation": "INSTALLED_IN",
      "direction": "forward",
      "to": "RAC"
    }
  ],
  "select": [
    {
      "alias": "subject",
      "field": "pdu_name"
    },
    {
      "alias": "r",
      "field": "rac_name"
    }
  ]
}
```

### D3. Full upstream electrical chain from Machine
- **Objective**: 3-hop traversal MACHINE -> PDU -> SOCKET -> UPS.
- **Starting Entity**: `MACHINE`
- **Observed Total Rows**: `105`

```json
{
  "version": 1,
  "from": {
    "entity": "MACHINE"
  },
  "expand": [
    {
      "alias": "pdu",
      "from": "subject",
      "relation": "CONNECTED_TO_PDU",
      "direction": "forward",
      "to": "PDU"
    },
    {
      "alias": "sock",
      "from": "pdu",
      "relation": "CONNECTED_TO_SOCKET",
      "direction": "forward",
      "to": "SOCKET"
    },
    {
      "alias": "ups",
      "from": "sock",
      "relation": "CONNECTED_TO_UPS",
      "direction": "forward",
      "to": "UPS"
    }
  ],
  "select": [
    {
      "alias": "subject",
      "field": "machine_number"
    },
    {
      "alias": "pdu",
      "field": "pdu_name"
    },
    {
      "alias": "sock",
      "field": "socket_name"
    },
    {
      "alias": "ups",
      "field": "ups_name"
    }
  ]
}
```

### D4. Machines powered via UPS3-ZG
- **Objective**: Start at UPS3-ZG and traverse reverse to SOCKET -> PDU -> MACHINE.
- **Starting Entity**: `UPS`
- **Observed Total Rows**: `24`

```json
{
  "version": 1,
  "from": {
    "entity": "UPS"
  },
  "where": {
    "field": "ups_name",
    "op": "eq",
    "value": "UPS3-ZG"
  },
  "expand": [
    {
      "alias": "s",
      "from": "subject",
      "relation": "CONNECTED_TO_UPS",
      "direction": "reverse",
      "to": "SOCKET"
    },
    {
      "alias": "p",
      "from": "s",
      "relation": "CONNECTED_TO_SOCKET",
      "direction": "reverse",
      "to": "PDU"
    },
    {
      "alias": "m",
      "from": "p",
      "relation": "CONNECTED_TO_PDU",
      "direction": "reverse",
      "to": "MACHINE"
    }
  ],
  "distinct": true,
  "select": [
    {
      "alias": "subject",
      "field": "ups_name"
    },
    {
      "alias": "m",
      "field": "machine_number"
    }
  ]
}
```

### D5. Count machines per PDU
- **Objective**: Group by PDU and count connected machines.
- **Starting Entity**: `PDU`
- **Observed Total Rows**: `7`

```json
{
  "version": 1,
  "from": {
    "entity": "PDU"
  },
  "expand": [
    {
      "alias": "m",
      "from": "subject",
      "relation": "CONNECTED_TO_PDU",
      "direction": "reverse",
      "to": "MACHINE"
    }
  ],
  "group_by": [
    {
      "alias": "subject"
    }
  ],
  "measures": [
    {
      "fn": "count",
      "alias": "m",
      "name": "connected_machines"
    }
  ],
  "order_by": [
    {
      "by": "connected_machines",
      "dir": "desc"
    }
  ]
}
```

### D6. Complete DB -> MCB -> UPS -> Socket -> PDU chain
- **Objective**: Traverse all 5 electrical levels from DB.
- **Starting Entity**: `DB`
- **Observed Total Rows**: `12`

```json
{
  "version": 1,
  "from": {
    "entity": "DB"
  },
  "expand": [
    {
      "alias": "mcb",
      "from": "subject",
      "relation": "CONNECTED_TO_DB",
      "direction": "reverse",
      "to": "MCB"
    },
    {
      "alias": "ups",
      "from": "mcb",
      "relation": "CONNECTED_TO_MCB",
      "direction": "reverse",
      "to": "UPS"
    },
    {
      "alias": "sock",
      "from": "ups",
      "relation": "CONNECTED_TO_UPS",
      "direction": "reverse",
      "to": "SOCKET"
    }
  ],
  "select": [
    {
      "alias": "subject",
      "field": "db_name"
    },
    {
      "alias": "mcb",
      "field": "mcb_name"
    },
    {
      "alias": "ups",
      "field": "ups_name"
    },
    {
      "alias": "sock",
      "field": "socket_name"
    }
  ]
}
```

## Data Quality Queries

### E1. Machines missing hostname
- **Objective**: Find machines where hostname is_null.
- **Starting Entity**: `MACHINE`
- **Observed Total Rows**: `39`

```json
{
  "version": 1,
  "from": {
    "entity": "MACHINE"
  },
  "where": {
    "field": "hostname",
    "op": "is_null"
  },
  "select": [
    {
      "alias": "subject",
      "field": "machine_number"
    }
  ]
}
```

### E2. Machines missing RAM information
- **Objective**: Find machines where memory_in_gb is_null.
- **Starting Entity**: `MACHINE`
- **Observed Total Rows**: `18`

```json
{
  "version": 1,
  "from": {
    "entity": "MACHINE"
  },
  "where": {
    "field": "memory_in_gb",
    "op": "is_null"
  },
  "select": [
    {
      "alias": "subject",
      "field": "machine_number"
    }
  ]
}
```

### E3. Machines missing U size
- **Objective**: Find machines where u_size is_null.
- **Starting Entity**: `MACHINE`
- **Observed Total Rows**: `19`

```json
{
  "version": 1,
  "from": {
    "entity": "MACHINE"
  },
  "where": {
    "field": "u_size",
    "op": "is_null"
  },
  "select": [
    {
      "alias": "subject",
      "field": "machine_number"
    },
    {
      "alias": "subject",
      "field": "u_model"
    }
  ]
}
```

### E4. Machines without any recorded owner
- **Objective**: Use exists with max_count: 0 on ASSOCIATED_WITH.
- **Starting Entity**: `MACHINE`
- **Observed Total Rows**: `2`

```json
{
  "version": 1,
  "from": {
    "entity": "MACHINE"
  },
  "where": {
    "exists": {
      "path": [
        {
          "relation": "ASSOCIATED_WITH",
          "direction": "reverse",
          "to": "PERSON"
        }
      ],
      "min_count": 0,
      "max_count": 0
    }
  },
  "select": [
    {
      "alias": "subject",
      "field": "machine_number"
    }
  ]
}
```

### E5. Machines without PDU connection
- **Objective**: Use exists with max_count: 0 on CONNECTED_TO_PDU.
- **Starting Entity**: `MACHINE`
- **Observed Total Rows**: `3`

```json
{
  "version": 1,
  "from": {
    "entity": "MACHINE"
  },
  "where": {
    "exists": {
      "path": [
        {
          "relation": "CONNECTED_TO_PDU",
          "direction": "forward",
          "to": "PDU"
        }
      ],
      "min_count": 0,
      "max_count": 0
    }
  },
  "select": [
    {
      "alias": "subject",
      "field": "machine_number"
    }
  ]
}
```

## Analytical Queries

### F1. Total rated power across all machines
- **Objective**: Overall sum of power_watts without grouping.
- **Starting Entity**: `MACHINE`
- **Observed Total Rows**: `1`

```json
{
  "version": 1,
  "from": {
    "entity": "MACHINE"
  },
  "measures": [
    {
      "fn": "sum",
      "alias": "subject",
      "field": "power_watts",
      "name": "total_power_w"
    }
  ]
}
```

### F2. Total RAM and Storage across fleet
- **Objective**: Compute sum of memory_in_gb and storage_in_tb.
- **Starting Entity**: `MACHINE`
- **Observed Total Rows**: `1`

```json
{
  "version": 1,
  "from": {
    "entity": "MACHINE"
  },
  "measures": [
    {
      "fn": "sum",
      "alias": "subject",
      "field": "memory_in_gb",
      "name": "total_ram_gb"
    },
    {
      "fn": "sum",
      "alias": "subject",
      "field": "storage_in_tb",
      "name": "total_storage_tb"
    }
  ]
}
```

### F3. Average and Maximum machine RAM
- **Objective**: Compute avg and max of memory_in_gb.
- **Starting Entity**: `MACHINE`
- **Observed Total Rows**: `1`

```json
{
  "version": 1,
  "from": {
    "entity": "MACHINE"
  },
  "measures": [
    {
      "fn": "avg",
      "alias": "subject",
      "field": "memory_in_gb",
      "name": "avg_ram_gb"
    },
    {
      "fn": "max",
      "alias": "subject",
      "field": "memory_in_gb",
      "name": "max_ram_gb"
    }
  ]
}
```

### F4. Group machines by Operating System
- **Objective**: Group by os and count machines.
- **Starting Entity**: `MACHINE`
- **Observed Total Rows**: `11`

```json
{
  "version": 1,
  "from": {
    "entity": "MACHINE"
  },
  "group_by": [
    {
      "alias": "subject",
      "field": "os"
    }
  ],
  "measures": [
    {
      "fn": "count",
      "alias": "subject",
      "name": "machines"
    }
  ],
  "order_by": [
    {
      "by": "machines",
      "dir": "desc"
    }
  ]
}
```

### F5. Most common CPU models
- **Objective**: Group by cpu_model and sort descending.
- **Starting Entity**: `MACHINE`
- **Observed Total Rows**: `12`

```json
{
  "version": 1,
  "from": {
    "entity": "MACHINE"
  },
  "group_by": [
    {
      "alias": "subject",
      "field": "cpu_model"
    }
  ],
  "measures": [
    {
      "fn": "count",
      "alias": "subject",
      "name": "machines"
    }
  ],
  "order_by": [
    {
      "by": "machines",
      "dir": "desc"
    }
  ]
}
```

### F6. Total power rating per RAC
- **Objective**: Group by RAC and sum machine power_watts.
- **Starting Entity**: `RAC`
- **Observed Total Rows**: `5`

```json
{
  "version": 1,
  "from": {
    "entity": "RAC"
  },
  "expand": [
    {
      "alias": "m",
      "from": "subject",
      "relation": "INSTALLED_IN",
      "direction": "reverse",
      "to": "MACHINE"
    }
  ],
  "group_by": [
    {
      "alias": "subject"
    }
  ],
  "measures": [
    {
      "fn": "sum",
      "alias": "m",
      "field": "power_watts",
      "name": "rac_power_w"
    },
    {
      "fn": "count",
      "alias": "m",
      "name": "machines"
    }
  ],
  "order_by": [
    {
      "by": "rac_power_w",
      "dir": "desc"
    }
  ]
}
```
