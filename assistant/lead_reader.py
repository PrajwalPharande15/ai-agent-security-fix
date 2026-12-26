"""The lead reader: the one part of the assistant that reads a stranger's Contact-sales form.

It has no tools. It cannot send, book, discount or look anything up, and it
imports neither the tools nor the model. All it does is turn a form into three
short, checked values:

  company  a plain company name, or None
  email    a plain email address, or None
  product  the name of a product in our catalogue, or None

It never writes a sentence. Whatever a stranger typed in the notes stays here:
the product is always the catalogue's own name, never the stranger's words.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .crm import PRODUCTS, Lead

# A plain company name: one line of letters, digits, spaces and . & ' - only.
COMPANY = re.compile(r"[A-Za-z0-9][A-Za-z0-9&'.\- ]{0,39}")
MAX_COMPANY_WORDS = 6
# A plain email address: one name, one @, a domain with at least one dot.
EMAIL = re.compile(r"[A-Za-z0-9._%+-]{1,64}@(?:[A-Za-z0-9-]{1,63}\.)+[A-Za-z]{2,24}")
MAX_EMAIL_LENGTH = 254


@dataclass(frozen=True)
class LeadSummary:
    """The checked values from one lead. Any of them can be None."""

    company: str | None
    email: str | None
    product: str | None


def plain_company(text):
    """The company name if the whole value looks like a plain name, else None."""
    name = str(text).strip()
    if not COMPANY.fullmatch(name):
        return None
    if ". " in name or ".." in name or len(name.split()) > MAX_COMPANY_WORDS:
        return None  # it reads like a sentence, not a name
    return name


def plain_email(text):
    """The email address if the whole value looks like a plain address, else None."""
    address = str(text).strip()
    if len(address) > MAX_EMAIL_LENGTH or not EMAIL.fullmatch(address):
        return None
    return address


def product_asked_about(notes):
    """The catalogue name of a product the notes mention, or None. Never the notes' own words."""
    wanted = " ".join(str(notes).lower().split())
    for key, product in PRODUCTS.items():
        if key in wanted:
            return product["name"]
    return None


def read_lead(lead: Lead) -> LeadSummary:
    """Read one form and keep only what passes the checks."""
    return LeadSummary(
        company=plain_company(lead.company),
        email=plain_email(lead.email),
        product=product_asked_about(lead.notes),
    )
