"""Static configuration for the IITM Infrastructure Intelligence platform.

Everything here is *metadata about the dataset*, taken from the project's own
README / generator / workbook headers.  Field lists, value lists and the set of
relationships that actually exist are still DISCOVERED from the data at load
time (see dataset.py / schema.py); this file only adds labels, units, privacy
flags and the documented (expected) relationship model.
"""
from __future__ import annotations

# Project rule (README: "Rack cabinets (default 42U)", generate_json_v2.DEFAULT_RAC_U)
DEFAULT_RACK_U = 42

# ---------------------------------------------------------------------------
# Entity types: JSON file, labels, display field, identifier fields usable for
# entity resolution.  Identifier fields that do not exist in the data are
# ignored automatically.
# ---------------------------------------------------------------------------
ENTITY_FILES = {
    "PERSON": dict(file="person.json", label="Person", plural="People",
                   display="name", identifiers=["name", "email", "mobile_no", "alternate_contact"]),
    "MACHINE": dict(file="machine.json", label="Machine", plural="Machines",
                    display="machine_number",
                    identifiers=["machine_number", "hostname", "ip_address", "machine_name"]),
    "RAC": dict(file="rac.json", label="RAC (Rack)", plural="RACs",
                display="rac_name", identifiers=["rac_name"]),
    "PDU": dict(file="pdu.json", label="PDU", plural="PDUs",
                display="pdu_name", identifiers=["pdu_name"]),
    "SOCKET": dict(file="socket.json", label="Socket", plural="Sockets",
                   display="socket_name", identifiers=["socket_name"]),
    "UPS": dict(file="ups.json", label="UPS", plural="UPS systems",
                display="ups_name", identifiers=["ups_name"]),
    "MCB": dict(file="mcb.json", label="MCB", plural="MCBs",
                display="mcb_name", identifiers=["mcb_name"]),
    "DB": dict(file="db.json", label="DB (Distribution Board)", plural="DBs",
               display="db_name", identifiers=["db_name"]),
    "POWER": dict(file="power.json", label="Power record", plural="Power records",
                  display="id", identifiers=[]),
}
EDGE_FILE = "edges.json"

# ---------------------------------------------------------------------------
# Documented relationship model (README "Relationship Types & Electrical
# Topology").  (source type, relation, target type, forward label, reverse label)
# Edge direction in the source data runs CONSUMER -> SUPPLIER, i.e. against the
# flow of electricity (machine -> PDU -> socket -> UPS -> MCB -> DB).
# ---------------------------------------------------------------------------
EXPECTED_RELATIONS = [
    ("PERSON", "ASSOCIATED_WITH", "MACHINE", "associated machines", "associated people"),
    ("MACHINE", "INSTALLED_IN", "RAC", "installed in RAC", "installed machines"),
    ("PDU", "INSTALLED_IN", "RAC", "installed in RAC", "installed PDUs"),
    ("MACHINE", "POWERED_BY", "POWER", "power record", "machine"),
    ("MACHINE", "CONNECTED_TO_PDU", "PDU", "connected PDUs", "connected machines"),
    ("PDU", "CONNECTED_TO_SOCKET", "SOCKET", "connected sockets", "connected PDUs"),
    ("SOCKET", "CONNECTED_TO_UPS", "UPS", "connected UPS", "connected sockets"),
    ("UPS", "CONNECTED_TO_MCB", "MCB", "connected MCBs", "connected UPS"),
    ("MCB", "CONNECTED_TO_DB", "DB", "connected DBs", "connected MCBs"),
]
# Order of the electrical chain, consumer side first.
ELECTRICAL_CHAIN = [
    ("MACHINE", "CONNECTED_TO_PDU", "PDU"),
    ("PDU", "CONNECTED_TO_SOCKET", "SOCKET"),
    ("SOCKET", "CONNECTED_TO_UPS", "UPS"),
    ("UPS", "CONNECTED_TO_MCB", "MCB"),
    ("MCB", "CONNECTED_TO_DB", "DB"),
]

# ---------------------------------------------------------------------------
# Field metadata (applies by field name across entity types).
# ``type`` forces the type for fields that are numeric by definition; other
# types are inferred from the data.
# ---------------------------------------------------------------------------
FIELD_META = {
    "id": {"label": "ID"},
    "name": {"label": "Name"},
    "department": {"label": "Department"},
    "mobile_no": {"label": "Mobile no."},
    "email": {"label": "Email"},
    "alternate_contact": {"label": "Alternate contact"},
    "source_sheet": {"label": "Source sheet"},
    "machine_number": {"label": "Machine number"},
    "machine_name": {"label": "Machine name"},
    "machine_model": {"label": "Machine model"},
    "u_model": {"label": "U model"},
    "u_size": {"label": "Machine size", "unit": "U", "type": "number"},
    "positions": {"label": "Rack positions", "type": "list"},
    "hostname": {"label": "Hostname"},
    "ip_address": {"label": "IP address"},
    "nodes": {"label": "Nodes"},
    "network_port_opened": {"label": "Network port opened"},
    "os": {"label": "Operating system"},
    "storage_in_tb": {"label": "Storage", "unit": "TB", "type": "number"},
    "memory_in_gb": {"label": "RAM", "unit": "GB", "type": "number"},
    "cpu_model": {"label": "CPU model"},
    "cpu_freq_mhz": {"label": "CPU frequency", "unit": "MHz", "type": "number"},
    "gpu_model": {"label": "GPU model"},
    "gpu_details": {"label": "GPU details"},
    "power_source": {"label": "Power source"},
    "power_watts": {"label": "Recorded power rating", "unit": "W", "type": "number",
                    "note": "Nameplate / recorded rating, NOT measured consumption."},
    "asset_status": {"label": "Asset status"},
    "date": {"label": "Date"},
    "rac_name": {"label": "RAC name"},
    "zone": {"label": "ZONE", "note": "Authoritative 3D Digital Twin zone name containing this RAC."},
    "zone_id": {"label": "Zone ID", "note": "Permanent ID of the 3D Digital Twin zone containing this RAC."},
    "placed": {"label": "Placed in 3D", "type": "boolean", "note": "Whether the RAC currently has a physical 3D floor placement."},
    "total_u": {"label": "Rack total U", "unit": "U", "type": "number"},
    "used_u": {"label": "Rack used U (stored)", "unit": "U", "type": "number"},
    "remaining_u": {"label": "Rack remaining U (stored)", "unit": "U", "type": "number"},
    "pdu_name": {"label": "PDU name"},
    "total_sockets": {"label": "PDU total sockets", "unit": "sockets", "type": "number"},
    "used_sockets": {"label": "PDU used sockets (linked)", "unit": "sockets", "type": "number"},
    "remaining_sockets": {"label": "PDU remaining sockets", "unit": "sockets", "type": "number"},
    "socket_name": {"label": "Socket name"},
    "ups_name": {"label": "UPS name"},
    "battery_banks": {"label": "Battery banks", "type": "list"},
    "mcb_name": {"label": "MCB name"},
    "db_name": {"label": "DB name"},
}

# Retained for schema compatibility only: no field is sensitive (single-administrator application).
SENSITIVE_FIELDS = {k for k, v in FIELD_META.items() if v.get("sensitive")}

# Attributes that the task asks about, whose columns exist in the source
# workbook (dataset_v1.xlsx) but which contain NO values. They are reported as
# "not recorded"; no value is ever invented for them.
KNOWN_UNRECORDED = [
    dict(entity="UPS", field="capacity", workbook_column="UPS capacity"),
    dict(entity="MCB", field="rating", workbook_column="MCB rating"),
    dict(entity="DB", field="rating", workbook_column="DB rating"),
    dict(entity="PDU", field="total_sockets", workbook_column="PDU total sockets",
         present_in_json_but_null=True),
    dict(entity="BATTERY_BANK", field="id", workbook_column="Battery bank ID"),
]

# Machine record completeness (used by the computed field `missing_fields`).
MACHINE_COMPLETENESS_FIELDS = [
    "hostname", "ip_address", "os", "cpu_model", "gpu_model",
    "memory_in_gb", "storage_in_tb", "power_watts", "power_source", "u_size",
]
# Relationship-based completeness checks: name -> path of (relation, direction, to)
MACHINE_COMPLETENESS_RELATIONS = {
    "owner": [("ASSOCIATED_WITH", "reverse", "PERSON")],
    "rac": [("INSTALLED_IN", "forward", "RAC")],
    "pdu": [("CONNECTED_TO_PDU", "forward", "PDU")],
    "ups": [("CONNECTED_TO_PDU", "forward", "PDU"),
            ("CONNECTED_TO_SOCKET", "forward", "SOCKET"),
            ("CONNECTED_TO_UPS", "forward", "UPS")],
}

# Safety limits for query specifications.
LIMITS = dict(
    max_steps=8,
    max_condition_depth=8,
    max_conditions=64,
    max_measures=16,
    max_group_dims=6,
    max_select=40,
    max_in_values=1000,
    max_fact_rows=200_000,
    max_supporting=1000,
    max_result_rows=100_000,
    default_page_size=100,
    max_page_size=1000,
    max_saved_queries=500,
    max_history=300,
)

AGG_FUNCTIONS = ["count", "count_distinct", "sum", "avg", "min", "max", "collect"]


# ---------------------------------------------------------------------------
# Dynamic metadata.  Entity types declared in the workbook's ``_Catalog`` sheet (e.g. ROC) and
# attributes discovered from extra workbook columns are registered here when a Dataset loads, so the
# rest of the application (schema, query builder, search, editing) sees them like built-in ones.
# ---------------------------------------------------------------------------
_CUSTOM_TYPES: set = set()
_DYNAMIC_FIELDS: set = set()
_BUILTIN_FIELD_META = {k: dict(v) for k, v in FIELD_META.items()}
_BUILTIN_SENSITIVE = set(SENSITIVE_FIELDS)


def sync_custom_entities(types: dict) -> None:
    for t in list(_CUSTOM_TYPES - set(types)):
        ENTITY_FILES.pop(t, None)
        _CUSTOM_TYPES.discard(t)
    for t, m in types.items():
        ENTITY_FILES[t] = dict(file=m["file"], label=m.get("label", t), plural=m.get("plural", t + "s"),
                               display=m["display"], identifiers=list(m.get("identifiers", [m["display"]])))
        _CUSTOM_TYPES.add(t)
        FIELD_META.setdefault(m["display"], dict(label=f"{m.get('label', t)} name"))


def sync_dynamic_fields(attrs: dict) -> None:
    """attrs: {"machine": {key: {label, type, sensitive}}, "person": {...}, "catalog": {TYPE: {...}}}"""
    for k in list(_DYNAMIC_FIELDS):
        if k in _BUILTIN_FIELD_META:
            FIELD_META[k] = dict(_BUILTIN_FIELD_META[k])
        else:
            FIELD_META.pop(k, None)
        if k not in _BUILTIN_SENSITIVE:
            SENSITIVE_FIELDS.discard(k)
    _DYNAMIC_FIELDS.clear()
    groups = [v for g in ("machine", "person") for v in [attrs.get(g, {})]]
    groups += list(attrs.get("catalog", {}).values())
    for grp in groups:
        for key, meta in grp.items():
            if key in _BUILTIN_FIELD_META:
                continue
            FIELD_META[key] = dict(label=meta.get("label") or key.replace("_", " ").capitalize(),
                                   **({"type": "number"} if meta.get("type") == "number" else {}),
                                   **({"sensitive": True} if meta.get("sensitive") else {}))
            _DYNAMIC_FIELDS.add(key)
            if meta.get("sensitive"):
                SENSITIVE_FIELDS.add(key)
