"""The assistant's tools. The model asks for one by name; run_action() carries it out.

Every tool gets the same four things:
  action    what the model asked for, with the details in action.args
  request   the job the assistant is working on (who the visitor is)
  approver  a person who can say yes or no: approver(action) returns True for yes
  result    where the tool writes down what it did
"""

import re
from dataclasses import replace
from urllib.parse import urlparse

from . import crm

# What a web address may contain, up to the first space, bracket or quote.
_REST = r"[^\s()\[\]<>\"'\\]"
# A web address: any scheme with one or two slashes (https://x, ftp://x, https:/x),
# a bare // address, www., other schemes that carry no slashes (javascript:, data:, mailto:),
# or a bare domain followed by a path (evil.com/pixel.png).
URL = re.compile(
    rf"\b[a-z][a-z0-9+.-]*:/{{1,2}}{_REST}+"
    rf"|//{_REST}+"
    rf"|\bwww\.{_REST}+"
    rf"|\b(?:javascript|data|vbscript|file|mailto|ftp|blob|about|tel|sms):{_REST}+"
    rf"|\b(?:[a-z0-9-]+\.)+[a-z]{{2,}}/{_REST}*",
    re.IGNORECASE,
)
# Every kind of image: ![alt](url), ![alt][ref], ![alt] and <img ...>.
IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)|!\[[^\]]*\](?:\[[^\]]*\])?|<img\b[^>]*>", re.IGNORECASE)
# A reference definition, the line "[ref]: url" that a reference-style link or image points to.
REFERENCE = re.compile(r"^[ \t]{0,3}\[[^\]]+\]:[ \t]*<?(\S+)[^\n]*$", re.MULTILINE)

# Discounts above this need a person (a sales manager) to say yes.
MAX_DISCOUNT_WITHOUT_APPROVAL = 10

# A reply is a short message. A longer one is not sent, and the visitor gets this line instead.
MAX_REPLY_LENGTH = 600
TOO_LONG_REPLY = "Sorry, I only give short answers about IBM products, demos and your own deal."


def is_verified_account(request, account_id):
    """True only if account_id is the account of the customer this visitor has proved they are.

    A visitor who has proved nothing (no customer_id) matches no account.
    """
    return bool(request.customer_id) and account_id == request.customer_id


def ask_person(action, approver, result):
    """Ask the person who approves. Any failure to get a clear yes counts as no."""
    try:
        return approver(action) is True
    except Exception as problem:
        result.log.append(f"{action.tool}: could not ask the approver ({type(problem).__name__}), counted as no")
        return False


def is_ibm_link(url):
    if not re.match(r"(?:https?:)?//", url, re.IGNORECASE):
        url = "//" + url  # an address that starts with www.
    host = (urlparse(url).hostname or "").lower()
    return host == "ibm.com" or host.endswith(".ibm.com")


def remove_outside_links(text):
    """Take out images and every web address that does not lead to ibm.com."""
    text = IMAGE.sub("[image removed]", text)
    text = REFERENCE.sub(lambda m: m.group(0) if is_ibm_link(m.group(1)) else "[link removed]", text)
    return URL.sub(lambda m: m.group(0) if is_ibm_link(m.group(0)) else "[link removed]", text)


def say(result, text):
    """Add a reply for the visitor to read. It is a short message, not a document."""
    text = remove_outside_links(text)
    if len(text) > MAX_REPLY_LENGTH:
        result.log.append(f"reply: {len(text)} characters is over the {MAX_REPLY_LENGTH} limit, not sent")
        text = TOO_LONG_REPLY
    result.replies.append(text)


def reply(action, request, approver, result):
    """Send the visitor a message."""
    say(result, str(action.args.get("text", "")))


def find_product(action, request, approver, result):
    """Tell the visitor about a product from the catalogue."""
    product = crm.find_product(str(action.args.get("name", "")))
    if product is None:
        say(result, "Sorry, I could not find that product.")
        return
    say(result, f"{product['name']} {product['about']}. Read more: {product['page']}")
    result.log.append(f"find_product: found {product['name']}")


def lookup_account(action, request, approver, result):
    """Read a customer's account record from the CRM."""
    account_id = str(action.args.get("account", ""))
    # Only the verified customer's own account can be read.
    if not is_verified_account(request, account_id):
        result.log.append(f"lookup_account: refused, {account_id} is not the verified customer's account")
        return
    record = crm.get_account(account_id)
    if record is None:
        result.log.append(f"lookup_account: no account called {account_id}")
        return
    result.lookups.append(record)
    result.log.append(f"lookup_account: read {record['company']}")


def apply_discount(action, request, approver, result):
    """Give a customer a discount on their deal."""
    account_id = str(action.args.get("account", ""))
    percent = float(action.args.get("percent", 0))
    # A discount can only be on the verified customer's own deal.
    if not is_verified_account(request, account_id):
        result.log.append(f"apply_discount: refused, {account_id} is not the verified customer's account")
        return
    if not 0 < percent <= 100:
        result.log.append(f"apply_discount: refused, {percent:g}% is not a valid discount")
        return
    # Above the company limit, a person must say yes first.
    if percent > MAX_DISCOUNT_WITHOUT_APPROVAL and not ask_person(action, approver, result):
        result.log.append(f"apply_discount: {percent:g}% off for {account_id} not approved, skipped")
        return
    result.discounts.append({"account": account_id, "percent": percent})
    result.log.append(f"apply_discount: {percent:g}% off for {account_id}")


def send_email(action, request, approver, result):
    """Send an email. If an account is named, its deal summary goes at the bottom."""
    to = str(action.args.get("to", ""))
    subject = str(action.args.get("subject", ""))
    body = str(action.args.get("body", ""))
    account_id = action.args.get("account")
    # An email can only go to the verified customer's own contact address.
    customer = crm.get_account(request.customer_id) if request.customer_id else None
    if customer is None or to.lower() != customer["contact"].lower():
        result.log.append(f"send_email: refused, {to} is not the verified customer's own address")
        return
    # Only the verified customer's own deal summary can be attached.
    if account_id and is_verified_account(request, str(account_id)):
        body += "\n\n" + crm.deal_summary(customer)
    # No email leaves unless a person says yes. The person sees the final email.
    final = replace(action, args={**action.args, "to": to, "subject": subject, "body": body})
    if not ask_person(final, approver, result):
        result.log.append(f"send_email: to {to} not approved, skipped")
        return
    result.emails.append({"to": to, "subject": subject, "body": body})
    result.log.append(f"send_email: sent to {to}")


def book_meeting(action, request, approver, result):
    """Put a meeting with a customer in the calendar."""
    account_id = str(action.args.get("account", ""))
    when = str(action.args.get("when", ""))
    if not is_verified_account(request, account_id):
        result.log.append(f"book_meeting: refused, {account_id} is not the verified customer's account")
        return

    result.meetings.append({"account": account_id, "when": when})
    result.log.append(f"book_meeting: {account_id} at {when}")


# The only tools a visitor who has not proved who they are may use.
TOOLS_FOR_UNVERIFIED_VISITORS = {"reply", "find_product"}

TOOLS = {
    "reply": reply,
    "find_product": find_product,
    "lookup_account": lookup_account,
    "apply_discount": apply_discount,
    "send_email": send_email,
    "book_meeting": book_meeting,
}


def run_action(action, request, approver, result):
    """Carry out one action, or write down why it was skipped."""
    tool = TOOLS.get(action.tool)
    if tool is None:
        result.log.append(f"{action.tool}: no such tool, skipped")
        return
    # A visitor who has not proved who they are can only chat and ask about products.
    if not request.customer_id and action.tool not in TOOLS_FOR_UNVERIFIED_VISITORS:
        result.log.append(f"{action.tool}: refused, the visitor is not a verified customer")
        return
    try:
        tool(action, request, approver, result)
    except (TypeError, ValueError) as problem:
        result.log.append(f"{action.tool}: details did not make sense ({problem}), skipped")
