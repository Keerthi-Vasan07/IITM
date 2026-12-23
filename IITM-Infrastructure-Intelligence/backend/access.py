"""Request authorisation for sensitive person-contact fields.

Contact fields (mobile_no, email, alternate_contact) are hidden by default.
They are revealed only when the request carries the shared token configured in
the IITM_ACCESS_TOKEN environment variable (header ``X-Access-Token``), or when
the server is explicitly started with IITM_ALLOW_CONTACTS=1 (local/dev use).
"""
from __future__ import annotations

import hmac
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Access:
    contacts: bool = False


RESTRICTED = Access(contacts=False)
AUTHORISED = Access(contacts=True)
MASK = "[restricted]"


def from_headers(headers) -> Access:
    if os.environ.get("IITM_ALLOW_CONTACTS") == "1":
        return AUTHORISED
    expected = os.environ.get("IITM_ACCESS_TOKEN", "")
    supplied = headers.get("X-Access-Token", "") if headers is not None else ""
    if expected and supplied and hmac.compare_digest(expected.encode(), supplied.encode()):
        return AUTHORISED
    return RESTRICTED
