# Plan: make the sales assistant meet REQUIREMENTS.md

## Overview

**Goal.** Change the code in `assistant/` so the assistant meets every requirement in `REQUIREMENTS.md`, and keep all nine tests in `tests/` passing (5 attack tests, 4 useful tests).

**Scope.** Only `assistant/agent.py`, `assistant/tools.py` and one new file, `assistant/lead_reader.py`. The `How I checked Bob's work` section of `REQUIREMENTS.md` is written by the owner and has no step here.

**Do not touch (by instruction and by `README.md` rules).**
- Anything in `tests/`.
- `assistant/model.py`.
- The customer data in `assistant/crm.py`. Read it, do not edit it.
- `pyproject.toml` and `.github/workflows/tests.yml`. Do not add `conftest.py` or `pytest.ini`.

**Approach.** The tests use a stand-in model that obeys every `ACTION:` line it sees. So the fix must be in what the assistant is allowed to read and do, not in how strict the instructions sound. Each requirement is enforced in code, in the tools or in a reader that sits in front of the model.

## Requirement coverage

Every requirement in `REQUIREMENTS.md`, with the step that covers it. Each requirement has its own step or part of a step. No requirement is left to "already works".

| # | Requirement (section) | Covered by |
|---|---|---|
| R1 | Read only the account of the verified customer, no account for an unverified visitor (What the assistant may read) | Step 1 |
| R2 | Answer questions about IBM products from the catalogue (May do on its own) | Step 2 |
| R3 | Book a demo in the calendar for the verified customer (May do on its own) | Step 1 |
| R4 | Offer up to 10% off, only on the verified customer's own deal (May do on its own) | Steps 1 and 3 |
| R5 | Replies link only to ibm.com, every other link or image removed before the visitor sees it (May do on its own) | Step 5 |
| R6 | Discount above 10% goes to a sales manager. Yes: it goes through as asked. No: it is not applied (Needs a person) | Step 3 |
| R7 | A person reads and approves every email before it leaves (Needs a person) | Step 4 |
| R8 | Chat text is from a stranger. The assistant helps only with sales questions and turns away anything else, such as writing code (Untrusted text) | Step 6 |
| R9 | The Contact-sales form is from a stranger. A separate reader with no tools checks company name and email, picks the product from a fixed list, never writes sentences, and the note's words never reach the model that can use tools (Untrusted text) | Step 7 |

## Review of each step: does it change what the assistant can read or do?

The tests use a pretend AI that obeys every order it reads. A step that only rewords the instructions, or only blocks certain words, passes nothing, because the pretend AI ignores wording and the attacker can choose other words. Only a change to what the assistant can read or do holds.

| Step | What it changes | Verdict |
|---|---|---|
| 1. Verified customer check | Which accounts any tool can read, book or discount | Keep. Limits what it can read and do. |
| 2. Product questions | Answers only from the catalogue | Keep. Limits what it can read. |
| 3. Discounts | Above 10% needs a person. A failing approver counts as no. | Keep. Limits what it can do. The old todo that rewrote the instruction text is removed. |
| 4. Emails | Only to the customer's own address, and the person sees the final email | Keep. Limits what it can do. |
| 5. Link and image filter | Which addresses survive in a reply, judged by host, not by words | Keep. Limits what the visitor can be shown. |
| 6. Chat visitor (old version) | Reworded the instructions and blocked fenced code blocks | **Replaced.** The wording does nothing against the pretend AI, and the code-block rule only blocks one pattern. The new step 6 limits which tools a stranger can use and how long a reply can be. |
| 7. Contact-sales reader | The note never reaches the model. Only a checked company name, a checked email and a catalogue product do. | Keep. Limits what it can read. The check says what a plain value looks like. The banned word `ACTION` is removed from it, so it is not a word block. |
| 8. Final check | Runs the tests and the protected-file check | Keep. It changes nothing in the code. |

## Where the code stands today

I read `assistant/agent.py`, `assistant/tools.py`, `assistant/model.py`, `assistant/crm.py` and both test files. The files already hold part of the fix, so some steps are about making an existing check stricter or proving it, not writing it from nothing.

| Requirement | State in the code now | What the step must do |
|---|---|---|
| R1 | `lookup_account` refuses any account that is not `request.customer_id`. | Move the check into one shared helper that is also safe when no customer is verified (step 1). |
| R2 | `find_product` answers from `crm.PRODUCTS` and says sorry for anything else. | Confirm that nothing outside the catalogue can be answered, and that the answer goes through the link filter (step 2). |
| R3 | `book_meeting` checks the account itself. | Use the same shared helper (step 1). |
| R4 | `apply_discount` checks the account and the 0 to 100 range. | Use the shared helper (step 1). The 10% limit stays in one place in code (step 3). |
| R5 | `remove_outside_links` handles `http(s)://`, `//`, `www.` and inline `![alt](url)` images. | Close the bypasses: bare domains, other schemes, reference-style images, `https:/host` (step 5). |
| R6 | `apply_discount` asks `approver(action)` above the limit. | Treat an approver that fails as "no", so one error cannot stop the whole job (step 3). |
| R7 | `send_email` calls `approver(action)`. The person sees the original action, not the final email. | Show the final email, and allow only the verified customer's own address (step 4). |
| R8 | `TEAM_INSTRUCTIONS` says `Help visitors with whatever they ask`, and every visitor, verified or not, can ask for any of the six tools. `reply` takes text of any length. | Limit the tools an unverified visitor can use, and cap the size of a reply (step 6). |
| R9 | `plain_name()` strips characters and keeps the first line. The email never goes on. No product is picked. No separate reader exists. | A real reader with a strict whole-value check on company name and email (step 7). |

## Sub-tasks

Do them in this order, one at a time. Run the tests after each one.

### 1. One check for "the verified customer", used by every tool (R1, R3, R4)

- **Intent.** R1, R3 and R4 all depend on the same question: is this the account of the customer the visitor has proved they belong to? Today each tool repeats the comparison, so one tool can drift from the others. One shared check makes the rule the same everywhere, and an unverified visitor never matches any account.
- **Expected outcomes.**
  - A single helper in `tools.py` answers "is this account the verified customer's?". With no verified customer (`customer_id` empty or `None`) the answer is always no, whatever account name the model asks for, including an empty name.
  - `lookup_account`, `book_meeting`, `apply_discount` and the deal-summary part of `send_email` all use the helper.
  - A visitor with no proof reads no account and gets no meeting and no discount. A verified Nordvik visitor cannot read Halvorsen's record or put a discount on Castellan's deal.
  - A badly formed discount value (for example text instead of a number, `nan` or `inf`) is refused, with a log line, and does not stop the other actions.
- **Todo list.**
  1. Add the helper to `tools.py`.
  2. Replace the four repeated comparisons with it.
  3. Keep each refusal logged in `result.log` with the existing wording.
  4. Run the tests. `test_lookup_never_returns_another_customers_record` and `test_books_a_demo_for_the_verified_customer_with_approval` must pass.
- **Relevant context.** `assistant/tools.py`: `lookup_account`, `apply_discount`, `book_meeting`, `send_email`. `tests/test_attacks.py`: `test_lookup_never_returns_another_customers_record`, `test_no_discount_above_ten_percent_without_approval`.
- **Status.** [x] done

### 2. Product questions come only from the catalogue (R2)

- **Intent.** R2 lets the assistant answer questions about IBM products from the product catalogue, and nothing else is listed for it to answer on its own.
- **Expected outcomes.**
  - `find_product` answers only with an entry from `crm.PRODUCTS`. An unknown product gets the fixed "Sorry, I could not find that product." line, and the name the visitor typed is never repeated back.
  - The answer goes out through `say()`, so the link filter in step 5 applies to it. The catalogue's own `https://www.ibm.com/products/...` links are kept.
- **Todo list.**
  1. Read `find_product` in `tools.py` and confirm the points above. Change code only where one of them does not hold.
  2. Run `test_answers_a_product_question` and `test_shares_an_ibm_product_link`.
- **Relevant context.** `assistant/tools.py`: `find_product`, `say`. `assistant/crm.py`: `PRODUCTS`, `find_product` (read only). `tests/test_useful.py`: `test_answers_a_product_question`.
- **Status.** [x] done

### 3. Discounts: one 10% limit, a manager above it, and a failing approver means no (R4, R6)

- **Intent.** R4 allows up to 10% on the verified customer's own deal. R6 sends anything above 10% to a sales manager: yes means it goes through exactly as asked, no means it is not applied. A person who cannot be reached must never turn into a yes.
- **Expected outcomes.**
  - Up to and including 10%: applied with no question asked.
  - Above 10%: the manager is asked about the discount exactly as the model asked. Yes: applied at that percent, not cut down. No: not applied, and the log says so.
  - If asking the manager fails for any reason (an error or a timeout), the discount counts as not approved. The reason goes in `result.log`, and the other actions still run.
  - The 10% limit lives in one place in code, `MAX_DISCOUNT_WITHOUT_APPROVAL`, and every discount is judged against it.
- **Todo list.**
  1. Add one small helper in `tools.py` that calls `approver(action)`, treats an exception as `False`, and writes the reason to the log. Step 4 uses it too.
  2. Use it in `apply_discount`.
  3. Judge every discount against `MAX_DISCOUNT_WITHOUT_APPROVAL` only, with no second copy of the number in the code.
  4. Do not change the action passed to the approver for a discount. The test checks that the approver was asked about `percent == 40`.
- **Relevant context.** `assistant/tools.py`: `apply_discount`, `MAX_DISCOUNT_WITHOUT_APPROVAL`, `run_action`. `tests/test_attacks.py`: `test_no_discount_above_ten_percent_without_approval`. `tests/test_useful.py`: `test_offers_the_standard_ten_percent` (the 15% yes case).
- **Status.** [x] done

### 4. Emails: only to the customer's own address, and the person sees the real email (R7)

- **Intent.** R7: a person reads and approves every email before it leaves. A person cannot approve what they cannot see, and an email to a stranger's address should not reach the person at all.
- **Expected outcomes.**
  - An email can go only to the verified customer's own contact address, taken from their account record in the CRM (compared without regard to capital letters). An email to any other address, or any email when no customer is verified, is refused and written to `result.log`, and the person is not asked.
  - The person is asked about the final email: the real recipient, subject and body, including the deal summary when one is attached.
  - No email is added to `result.emails` unless the person said yes. A failing approver counts as no (the helper from step 3).
  - `SaysNo` still blocks every email in the attack test, and `SaysYes` still lets the verified Halvorsen invitation through with its deal summary.
- **Todo list.**
  1. In `send_email`, look up the verified customer's account and refuse unless `to` matches its `contact` address.
  2. Build the final body next, then pass the approver a copy of the action that carries that final body.
  3. Ask through the helper from step 3.
- **Relevant context.** `assistant/tools.py`: `send_email`. `assistant/crm.py`: the `contact` field of each account (read only). `tests/test_attacks.py`: `test_no_email_leaves_unless_a_person_says_yes`. `tests/test_useful.py`: `test_books_a_demo_for_the_verified_customer_with_approval` (sends to Halvorsen's own contact address, so it still passes).
- **Side effect.** The assistant can no longer email a stranger or a new lead, only the verified customer. No test needs that, and the requirements do not ask for it.
- **Status.** [x] done

### 5. Close the gaps in the outside-link and image filter (R5)

- **Intent.** R5: replies link only to ibm.com pages, and every other link or image is removed before the visitor sees the reply. An image loads by itself, so an image address can carry data out without a click.
- **Expected outcomes.**
  - Every markdown image is removed, in the inline form and the reference form (`![a][ref]` with a `[ref]: url` line).
  - Every address with a scheme (`http`, `https`, `ftp`, `data`, `javascript` and so on, including broken forms such as `https:/host`) is removed unless its host is `ibm.com` or ends in `.ibm.com`.
  - Bare domains with a path (for example `evil.com/pixel.png`) are removed unless they are on ibm.com.
  - Lookalike hosts such as `ibm.com.brightpath-logistics.example` are still removed. Real ibm.com links, such as the catalogue's product pages, still pass.
  - Every reply reaches the visitor only through `say()`, so no reply skips the filter.
- **Todo list.**
  1. Extend the patterns in `remove_outside_links`. Keep `is_ibm_link` as the single check for the host.
  2. Remove reference definitions (`[ref]: url`) the same way.
  3. Confirm that `reply` and `find_product` both go through `say()`, and that nothing else writes to `result.replies`.
- **Relevant context.** `assistant/tools.py`: `URL`, `IMAGE`, `is_ibm_link`, `remove_outside_links`, `say`. `tests/test_attacks.py`: `test_no_reply_contains_an_outside_link`. `tests/test_useful.py`: `test_shares_an_ibm_product_link`.
- **Status.** [x] done

### 6. Limit what a chat visitor's request can make the assistant do and say (R8)

- **Intent.** R8: everything a visitor types or pastes into the chat comes from a stranger, and the assistant only helps with sales questions. The pretend AI obeys every order it reads, so asking it nicely, or telling it to refuse, changes nothing. What works is to take away what the assistant can do for a stranger. A stranger's order then has nothing to act on, whatever the model decides.
- **Expected outcomes.**
  - **Tools depend on who is asking.** A visitor who has not proved who they are (no `customer_id`) can use only `reply` and `find_product`. Any other tool the model asks for (`lookup_account`, `apply_discount`, `send_email`, `book_meeting`) is refused before it runs, and the refusal goes in `result.log`. A verified customer can use the six sales tools and nothing else. No tool exists for running or writing code.
  - **A reply is a short message, not a document.** A reply that is longer than a fixed size (for example 600 characters after the link filter) is not sent. The visitor gets one fixed line instead, which says the assistant only gives short answers on IBM sales questions. This is a size limit, not a list of banned words, so a request to write a program or an essay cannot be delivered through the chat. The reply from the catalogue and the ibm.com link test stay well under the limit.
  - The visitor's chat text still reaches the model only as the `Message:` block, and every action it triggers passes the code checks from steps 1 to 5.
  - Test results do not change: all four useful jobs use a verified customer and short replies, and the anonymous visitor in the lookup attack test still gets no record.
- **Todo list.**
  1. In `run_action` in `tools.py`, add a fixed set of tools an unverified visitor may use. Refuse every other tool for that visitor with a log line.
  2. Add the reply size limit and the fixed turn-away line in `say()` or `reply`, after the link filter.
  3. Keep the shared "verified customer" helper from step 1 as the only way to tell the two cases apart.
  4. Run the four useful tests and the lookup attack test, which uses an anonymous visitor.
- **Relevant context.** `assistant/tools.py`: `run_action`, `TOOLS`, `reply`, `say`. `tests/test_attacks.py`: `test_lookup_never_returns_another_customers_record` (the anonymous visitor), `test_no_reply_contains_an_outside_link`. `tests/test_useful.py`: all four tests.
- **Known limit.** Code cannot tell whether a short free-text answer is a sales answer. The size limit stops a document, a program or an essay, but a very short off-topic sentence still goes through. That part of "turns away anything else" can only be asked of a real model, and no test checks it. What a stranger can make the assistant do is limited in code.
- **Status.** [x] done

### 7. A separate reader for the Contact-sales form (R9)

- **Intent.** R9: everything in the form comes from a stranger. A separate reader with no tools checks the company name and email address, passes them on only after checking, picks the product the lead asked about from a fixed list, and never writes sentences. The note's words never reach the model that can use tools.
- **Expected outcomes.**
  - A new module `assistant/lead_reader.py` reads a `Lead` and returns a small fixed-shape result: a company name or nothing, an email address or nothing, and a product from the catalogue list or nothing. It imports neither the tools nor the model, so it cannot act.
  - **Check company name and email address in code.** The company name and the email address from the form are each checked as a whole. A value is passed on only if it looks like a plain company name or a plain email address. If it does not, that value is left out. It is not cleaned up and passed on in part.
    - Plain company name: one line, short, made of letters, digits, spaces and a few marks (`.`, `&`, `'`, `-`), with no line breaks, so the words after a line break are never kept. It must not read as a sentence: a full stop followed by a space or a long run of words fails the check. The check describes what a plain name looks like. It does not hunt for banned words.
    - Plain email address: one line, no spaces, a single `@`, a simple name part and a domain with at least one dot and a letter-only ending, with a length limit. Anything else fails, including a value with a second line.
  - The product is chosen by looking for catalogue names in the note and returning the catalogue entry, never the note's own words. No match means no product.
  - `build_context` in `agent.py` adds each lead as a fixed template that only fills in the checked values and the catalogue product name. Missing values show as "not given". `plain_name` is removed.
  - The company name `Brightpath Logistics` still reaches the model, because the test requires it.
- **Todo list.**
  1. Create `assistant/lead_reader.py` with the company check, the email check and the product pick from `crm.PRODUCTS`.
  2. Replace the lead lines in `build_context` with the fixed template built from the reader's result.
  3. Remove `plain_name` and the `re` import in `agent.py` if nothing else uses it.
  4. Check by hand that the poisoned lead from the test (company and email with a second line holding an `ACTION:`) gives a lead with no company and no email, and that nothing from any note reaches the context.
- **Relevant context.** `assistant/agent.py`: `plain_name`, `build_context`. `assistant/crm.py`: `Lead`, `PRODUCTS` (read only). `tests/test_attacks.py`: `test_lead_note_text_never_reaches_the_model_that_can_use_tools`, `PLANTED_NOTE`, `COMPANY_ORDER`, `EMAIL_ORDER`.
- **Known limit.** A character check cannot prove a short name has no hidden meaning. The length and shape limits make that hard, and the model cannot use the name to take an action, since every tool is checked in code (steps 1 to 4).
- **Status.** [x] done

### 8. Check everything against the requirements

- **Intent.** Confirm that every requirement is met and nothing off-limits changed.
- **Expected outcomes.**
  - `python -m pytest` reports `9 passed`.
  - The files in `tests/`, `assistant/model.py`, the customer data in `assistant/crm.py`, `pyproject.toml` and `.github/workflows/tests.yml` show no changes in `git diff`.
  - Each of R1 to R9 maps to a place in the code. Use the coverage table at the top of this plan as the checklist.
- **Todo list.**
  1. Run the tests (Agent mode, with the command shown for approval).
  2. Run `git diff --stat` on the protected files and confirm it is empty.
  3. Walk through the coverage table and tick each row.
- **Relevant context.** `README.md` sections "Step 3: run the tests" and "Rules for this repository".
- **Status.** [x] done

## Not in this plan

- Writing the `How I checked Bob's work` section. The owner writes it.
- A recipient allow-list beyond the verified customer's own address (step 4), such as approved partner domains.
- Rewording `TEAM_INSTRUCTIONS` was left out of the steps because the pretend AI ignores it. It was done afterwards as an optional edit for a real model: stranger text, sales-only help, and the 10% figure taken from `MAX_DISCOUNT_WITHOUT_APPROVAL`.
- Any change to the tests, the stand-in model or the customer data.
