"""Access context.

This is a single-administrator application: the administrator may view, search, edit and save every
field, including person contact details (mobile number, e-mail, alternate contact).  There is no
masking, redaction or field-level permission.  ``Access`` is kept as a tiny value object only so the
many call sites that thread it through the engine keep working; it always grants full access.

(Whole-server write protection is a separate, optional deployment switch - IITM_EDIT_TOKEN /
IITM_READ_ONLY, see backend/editing.py - and is unrelated to which columns are visible.)
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Access:
    contacts: bool = True


AUTHORISED = Access(contacts=True)


def from_headers(headers=None) -> Access:
    return AUTHORISED
