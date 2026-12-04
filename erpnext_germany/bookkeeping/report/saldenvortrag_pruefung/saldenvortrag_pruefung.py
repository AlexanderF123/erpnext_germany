# Copyright (c) 2026, ALYF GmbH and contributors
# For license information, please see license.txt

"""Is a fiscal year ready to be carried into the next one?

Read-only. ERPNext carries balances forward by itself (see ``carryforward``);
this report does not post anything, it shows whether the three things that
can still go wrong have gone wrong:

1. Result -- per company: what the income and expense accounts still hold at
   the end of the year, and whether a Period Closing Voucher was submitted.
2. Balance sheet -- per account: closing balance, opening entries booked in
   the next year on top of it, and the opening those would make.
3. Debtors and creditors -- per party and account: the ledger balance at the
   end of the year against their open items, and payments that were never
   allocated to the invoice they settle.
"""

from datetime import date

import frappe
from erpnext.accounts.utils import FiscalYearError, get_fiscal_year
from frappe import _
from frappe.query_builder.functions import Sum
from frappe.utils import add_days, add_years, cint, flt, getdate

from erpnext_germany.bookkeeping.carryforward import (
	BALANCE_SHEET,
	NO_CLOSING_VOUCHER,
	NO_PARTY,
	OK,
	OPENING_POSTED,
	PARTY_DIFFERENCE,
	PROFIT_AND_LOSS,
	RESULT_NOT_CLOSED,
	UNALLOCATED,
	AccountCarryForward,
	PartyBalance,
	is_zero,
	result_status,
)
from erpnext_germany.bookkeeping.ledger import LedgerScope, get_companies, get_ledger_accounts, get_totals

RECEIVABLE = "Receivable"
PAYABLE = "Payable"


def status_labels() -> dict[str, str]:
	return {
		OK: _("OK"),
		OPENING_POSTED: _("Opening entry booked in the next year"),
		RESULT_NOT_CLOSED: _("Result of the year not closed"),
		NO_CLOSING_VOUCHER: _("No Period Closing Voucher"),
		PARTY_DIFFERENCE: _("Ledger and open items differ"),
		UNALLOCATED: _("Payment not allocated to open invoice"),
		NO_PARTY: _("Entries without party"),
	}


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not (filters.company and filters.fiscal_year):
		# Opened with incomplete default filters: nothing to show yet.
		return get_columns(), []

	companies = get_companies(filters.company) or (filters.company,)
	year_start, year_end = frappe.get_cached_value(
		"Fiscal Year", filters.fiscal_year, ["year_start_date", "year_end_date"]
	)
	period = Period(getdate(year_start), getdate(year_end), filters.company)
	return get_columns(), get_data(companies, period, cint(filters.only_findings))


class Period:
	"""The year being closed and the one it is carried into."""

	def __init__(self, start: date, end: date, company: str):
		self.start = start
		self.end = end
		self.next_start = add_days(end, 1)
		self.next_end = next_year_end(self.next_start, end, company)


def next_year_end(next_start: date, end: date, company: str) -> date:
	"""The last day of the fiscal year after ``end``.

	Taken from the Fiscal Year if one is set up already; otherwise a year
	after ``end``, which is what the next fiscal year will be in all but
	the rare case of a shortened year.
	"""
	try:
		_name, _start, next_end = get_fiscal_year(next_start, company=company, verbose=0)
		return getdate(next_end)
	except FiscalYearError:
		return getdate(add_years(end, 1))


def get_columns() -> list[dict]:
	return [
		{"fieldname": "label", "label": _("Check"), "fieldtype": "Data", "width": 300},
		{
			"fieldname": "account",
			"label": _("Account"),
			"fieldtype": "Link",
			"options": "Account",
			"width": 240,
		},
		{"fieldname": "party_type", "label": _("Party Type"), "fieldtype": "Data", "width": 90},
		{
			"fieldname": "party",
			"label": _("Party"),
			"fieldtype": "Dynamic Link",
			"options": "party_type",
			"width": 160,
		},
		{"fieldname": "closing", "label": _("Closing Balance"), "fieldtype": "Currency", "width": 130},
		{
			"fieldname": "opening_postings",
			"label": _("Opening Entries Next Year"),
			"fieldtype": "Currency",
			"width": 130,
		},
		{
			"fieldname": "opening",
			"label": _("Opening Balance Next Year"),
			"fieldtype": "Currency",
			"width": 130,
		},
		{"fieldname": "open_items", "label": _("Open Items"), "fieldtype": "Currency", "width": 130},
		{"fieldname": "difference", "label": _("Difference"), "fieldtype": "Currency", "width": 110},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 300},
		{
			"fieldname": "company",
			"label": _("Company"),
			"fieldtype": "Link",
			"options": "Company",
			"width": 160,
		},
	]


def get_data(companies: tuple[str, ...], period: Period, only_findings: int) -> list[dict]:
	labels = status_labels()
	accounts = get_ledger_accounts(companies)
	sections = [
		(_("Result of the Year"), result_rows(companies, period, accounts)),
		(_("Balance Sheet Accounts"), balance_sheet_rows(companies, period, accounts)),
		(_("Debtors and Creditors"), party_rows(companies, period, accounts)),
	]

	rows = []
	for title, lines in sections:
		findings = [line for line in lines if line["status"] != OK]
		shown = findings if only_findings else lines
		rows.append(
			{
				"label": title,
				"status": labels[OK] if not findings else _("{0} findings").format(len(findings)),
				"finding_count": len(findings),
				"indent": 0,
				"is_section": 1,
			}
		)
		for line in shown:
			line["finding_count"] = 0 if line["status"] == OK else 1
			line["status"] = labels[line["status"]]
			line["indent"] = 1
			line["is_section"] = 0
			rows.append(line)

	return rows


def result_rows(companies: tuple[str, ...], period: Period, accounts: dict) -> list[dict]:
	rows = []
	for company in companies:
		totals = get_totals(
			# companies set: read in company currency, like the opening postings.
			LedgerScope(company=company, from_date=period.start, to_date=period.end, companies=(company,))
		)
		remaining = sum(
			flt(row.debit) - flt(row.credit)
			for name, row in totals.items()
			if accounts.get(name) and accounts[name].root_type in PROFIT_AND_LOSS
		)
		has_voucher = bool(
			frappe.db.exists(
				"Period Closing Voucher",
				{"company": company, "docstatus": 1, "period_end_date": period.end},
			)
		)
		if is_zero(remaining) and not has_voucher and not totals:
			# A company without a single entry in the year has nothing to close.
			continue

		rows.append(
			{
				"label": _("Profit and loss accounts at year end"),
				"closing": remaining,
				"status": result_status(remaining, has_voucher),
				"company": company,
			}
		)
	return rows


def balance_sheet_rows(companies: tuple[str, ...], period: Period, accounts: dict) -> list[dict]:
	opening_postings = get_opening_postings(companies, period)
	rows = []
	for company in companies:
		# companies set: closing in company currency, the currency the opening
		# postings below are summed in. An account in a foreign currency would
		# otherwise compare two different units.
		totals = get_totals(LedgerScope(company=company, to_date=period.end, companies=(company,)))
		names = set(totals) | set(opening_postings.get(company, {}))
		for name in sorted(names):
			account = accounts.get(name)
			if not account or account.root_type not in BALANCE_SHEET:
				continue

			row = totals.get(name)
			carry = AccountCarryForward(
				closing=(flt(row.debit) - flt(row.credit)) if row else 0.0,
				opening_postings=opening_postings.get(company, {}).get(name, 0.0),
			)
			if is_zero(carry.closing) and is_zero(carry.opening_postings):
				continue

			rows.append(
				{
					"label": account.label,
					"account": name,
					"closing": carry.closing,
					"opening_postings": carry.opening_postings,
					"opening": carry.opening,
					"status": carry.status,
					"company": company,
				}
			)
	return rows


def get_opening_postings(companies: tuple[str, ...], period: Period) -> dict[str, dict[str, float]]:
	"""Opening entries booked in the next year, per company and account."""
	result = {}
	for row in frappe.get_all(
		"GL Entry",
		filters={
			"company": ("in", list(companies)),
			"is_cancelled": 0,
			"is_opening": "Yes",
			"posting_date": ("between", (period.next_start, period.next_end)),
		},
		fields=["company", "account", "sum(debit) as debit", "sum(credit) as credit"],
		group_by="company, account",
	):
		result.setdefault(row.company, {})[row.account] = flt(row.debit) - flt(row.credit)
	return result


def party_rows(companies: tuple[str, ...], period: Period, accounts: dict) -> list[dict]:
	ledger = get_party_ledger(companies, period)
	open_items = get_open_items(companies, period)

	rows = []
	for key in sorted(set(ledger) | set(open_items), key=lambda key: tuple(str(part) for part in key)):
		company, name, party_type, party = key
		account = accounts.get(name)
		if not account:
			continue

		debits, credits = open_items.get(key, (0.0, 0.0))
		balance = PartyBalance(ledger.get(key, 0.0), debits, credits)
		if not party:
			status = NO_PARTY
		elif is_zero(balance.ledger) and is_zero(debits) and is_zero(credits):
			continue
		else:
			status = balance.status

		rows.append(
			{
				"label": account.label,
				"account": name,
				"party_type": party_type or "",
				"party": party,
				"closing": balance.ledger,
				"open_items": balance.open_items,
				"difference": balance.difference,
				"status": status,
				"company": company,
			}
		)
	return rows


def get_party_ledger(companies: tuple[str, ...], period: Period) -> dict[tuple, float]:
	"""Ledger balance per company, account and party at the end of the year.

	In the direction the Payment Ledger keeps it: a receivable is debit minus
	credit, a payable credit minus debit.
	"""
	gl_entry = frappe.qb.DocType("GL Entry")
	account = frappe.qb.DocType("Account")
	query = (
		frappe.qb.from_(gl_entry)
		.join(account)
		.on(account.name == gl_entry.account)
		.select(
			gl_entry.company,
			gl_entry.account,
			account.account_type,
			gl_entry.party_type,
			gl_entry.party,
			Sum(gl_entry.debit).as_("debit"),
			Sum(gl_entry.credit).as_("credit"),
		)
		.where(
			gl_entry.company.isin(list(companies))
			& (gl_entry.is_cancelled == 0)
			& (gl_entry.posting_date <= period.end)
			& account.account_type.isin([RECEIVABLE, PAYABLE])
		)
		.groupby(gl_entry.company, gl_entry.account, gl_entry.party_type, gl_entry.party)
	)

	result = {}
	for row in query.run(as_dict=True):
		amount = flt(row.debit) - flt(row.credit)
		if row.account_type == PAYABLE:
			amount = -amount
		result[(row.company, row.account, row.party_type or "", row.party or "")] = amount
	return result


def get_open_items(companies: tuple[str, ...], period: Period) -> dict[tuple, tuple[float, float]]:
	"""Open debits and open credits per company, account and party at year end.

	Read from the Payment Ledger the way ERPNext reads outstanding amounts:
	everything booked against one voucher adds up to what is still open on
	it. A positive remainder is owed, a negative one a credit that was never
	set against anything.
	"""
	rows = frappe.db.sql(
		"""
		SELECT company, account, party_type, party, SUM(amount) AS outstanding
		FROM `tabPayment Ledger Entry`
		WHERE company IN %(companies)s
			AND delinked = 0
			AND posting_date <= %(end)s
		GROUP BY company, account, party_type, party, against_voucher_type, against_voucher_no
		""",
		{"companies": companies, "end": period.end},
		as_dict=True,
	)

	result = {}
	for row in rows:
		outstanding = flt(row.outstanding)
		if is_zero(outstanding):
			continue

		key = (row.company, row.account, row.party_type or "", row.party or "")
		debits, credits = result.get(key, (0.0, 0.0))
		if outstanding > 0:
			debits += outstanding
		else:
			credits += outstanding
		result[key] = (debits, credits)
	return result
