# Copyright (c) 2026, ALYF GmbH and contributors
# For license information, please see license.txt

"""The Umsatzsteuer-Voranmeldung: one period's VAT, Kennzahl by Kennzahl.

The arrangement comes from a UStVA Schema, the figures from the same reading
of the ledger the BWA and the Summen- und Saldenliste use, so the return, the
BWA and the account balances of a month cannot tell three different stories.
Every Kennzahl can be opened to the accounts behind it, and every account from
there to its Kontoblatt.

What the report adds to the arrangement is a check it cannot do for itself:
every income or tax account that moved in the period and that no Kennzahl
covers is listed below the return, unless the schema excludes it on purpose.
A return that silently leaves a revenue account out is the expensive kind of
wrong. And an account that two Kennzahlen cover is refused outright, because
it would be declared twice.

Chosen for a group company, the return is the sum of the companies below it,
which is what the controlling company of an Organschaft declares.
"""

from datetime import date

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate

from erpnext_germany.bookkeeping.bwa import covered_by, row_amount
from erpnext_germany.bookkeeping.ledger import (
	LedgerScope,
	get_companies,
	get_ledger_accounts,
	get_totals,
)
from erpnext_germany.bookkeeping.ustva import BASE, PAYABLE_CODE, Line, line_of, payable

# Amounts below this count as no movement at all.
ROUNDING_TOLERANCE = 0.005

# Accounts that belong in a return: revenue, and the accounts tax is booked to.
INCOME_ROOT_TYPE = "Income"
TAX_ACCOUNT_TYPE = "Tax"


def execute(filters=None):
	filters = frappe._dict(filters or {})
	schema = get_schema(filters.ustva_schema)
	from_date, to_date = get_period(filters)

	companies = get_companies(filters.company)
	totals = get_totals(
		LedgerScope(
			company=filters.company,
			from_date=from_date,
			to_date=to_date,
			skip_period_closing=True,
			companies=companies,
		)
	)
	accounts = get_ledger_accounts(companies or (filters.company,))

	rows = schema.as_rows()
	assignment = assign_accounts(rows, accounts)
	lines = {row.code: line_of(row, *movement(totals, assignment[row.code])) for row in rows}

	data = []
	for row in rows:
		data.append(kennzahl_row(row.code, row.label, lines[row.code], from_date, to_date))
		if cint(filters.show_accounts):
			data.extend(account_rows(row, assignment[row.code], accounts, totals, from_date, to_date))

	data.append(
		kennzahl_row(
			PAYABLE_CODE,
			_("Remaining advance payment (a refund if negative)"),
			Line(base=None, tax=payable(rows, lines)),
			from_date,
			to_date,
			is_result=True,
		)
	)
	data.extend(unassigned_rows(assignment, schema.excluded_ranges(), accounts, totals, from_date, to_date))
	return get_columns(), data


def get_schema(name: str | None):
	if not name:
		frappe.throw(_("Choose the arrangement the return should be drawn up in."))

	return frappe.get_doc("UStVA Schema", name)


def get_period(filters: frappe._dict) -> tuple[date, date]:
	if not filters.from_date or not filters.to_date:
		frappe.throw(_("Choose the period of the return."))

	from_date, to_date = getdate(filters.from_date), getdate(filters.to_date)
	if from_date > to_date:
		frappe.throw(_("The period ends before it starts."))

	return from_date, to_date


def get_columns() -> list[dict]:
	return [
		{"fieldname": "code", "label": _("Kennzahl"), "fieldtype": "Data", "width": 90},
		{"fieldname": "label", "label": _("Item", context="UStVA column"), "fieldtype": "Data", "width": 420},
		{"fieldname": "base", "label": _("Bemessungsgrundlage"), "fieldtype": "Currency", "width": 170},
		{"fieldname": "tax", "label": _("Tax"), "fieldtype": "Currency", "width": 150},
	]


def assign_accounts(rows, accounts: dict[str, frappe._dict]) -> dict[str, list[str]]:
	"""Which accounts each Kennzahl covers.

	An account under two Kennzahlen would be declared twice, so the return is
	refused rather than drawn up -- the form has to be corrected first.
	"""
	assignment = {
		row.code: sorted(
			name for name, account in accounts.items() if covered_by(account.account_number, row.ranges)
		)
		for row in rows
	}

	owner = {}
	for code, names in assignment.items():
		for name in names:
			if name in owner:
				frappe.throw(
					_("Account {0} is covered by Kennzahl {1} and by Kennzahl {2}.").format(
						name, owner[name], code
					),
					title=_("Account Declared Twice"),
				)
			owner[name] = code

	return assignment


def movement(totals: dict, names: list[str]) -> tuple[float, float]:
	"""Debit and credit of the given accounts in the period."""
	debit = sum(flt(totals.get(name, {}).get("debit")) for name in names)
	credit = sum(flt(totals.get(name, {}).get("credit")) for name in names)
	return debit, credit


def kennzahl_row(
	code: str, label: str, line: Line, from_date: date, to_date: date, is_result: bool = False
) -> dict:
	return {
		"code": code,
		"label": label,
		"indent": 0,
		"is_result": int(is_result),
		"base": line.base,
		"tax": line.tax,
		"period_from_date": from_date,
		"period_to_date": to_date,
	}


def account_rows(
	row, names: list[str], accounts: dict, totals: dict, from_date: date, to_date: date
) -> list[dict]:
	"""The accounts behind one Kennzahl, read in the direction it reads in.

	Shown to the cent: the cents of a base are dropped once, on the Kennzahl,
	not per account.
	"""
	column = "base" if row.row_type == BASE else "tax"
	rows = []
	for name in names:
		amount = row_amount(row.sign, *movement(totals, [name]))
		if abs(amount) >= ROUNDING_TOLERANCE:
			rows.append(detail_row(accounts[name], name, column, amount, from_date, to_date))

	return rows


def detail_row(
	account: frappe._dict, name: str, column: str, amount: float, from_date: date, to_date: date
) -> dict:
	return {
		"label": f"{account.account_number or ''} {account.label}".strip(),
		"account": name,
		# The account's own company, so the way to the Kontoblatt leads into
		# the right books when the return was drawn up for a group.
		"company": account.company,
		"indent": 1,
		"is_result": 0,
		column: amount,
		"period_from_date": from_date,
		"period_to_date": to_date,
	}


def unassigned_rows(
	assignment: dict[str, list[str]],
	excluded,
	accounts: dict[str, frappe._dict],
	totals: dict,
	from_date: date,
	to_date: date,
) -> list[dict]:
	"""Income and tax accounts that moved and that no Kennzahl covers.

	Listed rather than added in: which Kennzahl a turnover belongs to is a
	decision about the law, not about arithmetic, and a report must not take
	it. Read as credit minus debit, the way a turnover or an output tax reads,
	because there is no Kennzahl here to say which way is up.
	"""
	covered = {name for names in assignment.values() for name in names}
	loose = []
	for name, account in sorted(accounts.items(), key=lambda entry: entry[1].account_number or ""):
		if name in covered or covered_by(account.account_number, excluded):
			continue

		is_tax = account.account_type == TAX_ACCOUNT_TYPE
		if not is_tax and account.root_type != INCOME_ROOT_TYPE:
			continue

		debit, credit = movement(totals, [name])
		amount = credit - debit
		if abs(amount) >= ROUNDING_TOLERANCE:
			loose.append(detail_row(account, name, "tax" if is_tax else "base", amount, from_date, to_date))

	if not loose:
		return []

	heading = {
		"label": _("Not covered by the return"),
		"indent": 0,
		"is_result": 1,
		"period_from_date": from_date,
		"period_to_date": to_date,
	}
	return [heading, *loose]
