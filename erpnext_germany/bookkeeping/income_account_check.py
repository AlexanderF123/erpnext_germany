# Copyright (c) 2026, ALYF GmbH and contributors
# For license information, please see license.txt

"""What is checked on a draft invoice line before it is submitted.

A Sales Invoice is the last moment a wrong account is cheap: once submitted,
the line is in the ledger, in the UStVA and in the DATEV export, and taking it
back means a cancellation and a new invoice the customer also receives.

The rules here are deliberately generic. They know nothing about a chart of
accounts -- no SKR ranges, no account numbers that "should" be revenue -- only
what ERPNext itself says about an account: whose it is, whether it is in use,
whether it has a number, what root type it has, and which account the item
would have suggested. That keeps them right for every company on the site.

No Frappe import: the rules are tested without a bench.
"""

from typing import NamedTuple

# Codes rather than sentences, so the report can translate them and the tests
# do not depend on wording.
MISSING = "missing"
UNKNOWN = "unknown"
FOREIGN_COMPANY = "foreign_company"
DISABLED = "disabled"
NO_NUMBER = "no_number"
NOT_INCOME = "not_income"
NOT_ITEM_DEFAULT = "not_item_default"

# Lines below this count as zero; a rounding cent is not a revenue line.
ROUNDING_TOLERANCE = 0.005


class AccountInfo(NamedTuple):
	"""What ERPNext stores about an account, as far as the checks need it."""

	name: str
	company: str
	root_type: str
	disabled: bool
	account_number: str | None


def check_account(account_name: str | None, account: AccountInfo | None, company: str) -> list[str]:
	"""Findings that apply to any account on an invoice, income or tax.

	``account_name`` is what the line says, ``account`` what was found under
	that name; the two are separate so that a name pointing nowhere is told
	apart from a line without any account.
	"""
	if not account_name:
		return [MISSING]

	if account is None:
		return [UNKNOWN]

	findings = []
	if account.company != company:
		findings.append(FOREIGN_COMPANY)

	if account.disabled:
		findings.append(DISABLED)

	if not (account.account_number or "").strip():
		findings.append(NO_NUMBER)

	return findings


def check_income_line(
	account_name: str | None,
	account: AccountInfo | None,
	company: str,
	amount: float,
	item_default: str | None,
) -> list[str]:
	"""Findings for an item line: the general ones plus two about revenue.

	A positive amount on an account that is not of root type Income is revenue
	booked somewhere else -- sometimes on purpose (a refund of interest to the
	customer is an expense, but then the amount is negative), mostly not.

	The item default is the account ERPNext would have put on the line by
	itself (``item_default``, already resolved by the caller along ERPNext's
	own chain). A line that says something else was changed by hand or by a
	script; that may be right, but it is the first thing to look at.
	"""
	findings = check_account(account_name, account, company)
	if account is None:
		return findings

	if amount > ROUNDING_TOLERANCE and account.root_type != "Income":
		findings.append(NOT_INCOME)

	if item_default and account_name != item_default:
		findings.append(NOT_ITEM_DEFAULT)

	return findings


def resolve_item_default(
	item_account: str | None,
	item_group_account: str | None,
	brand_account: str | None,
	company_account: str | None,
) -> str | None:
	"""The income account ERPNext suggests for an item, in its own order.

	Mirrors ``get_default_income_account`` in ``erpnext.stock.get_item_details``
	(ERPNext 15): item, then item group, then brand, then the company's default
	income account. Kept here as a plain rule so the order is tested.
	"""
	return item_account or item_group_account or brand_account or company_account or None
