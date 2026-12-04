# Copyright (c) 2026, ALYF GmbH and contributors
# For license information, please see license.txt

"""One way into the ledger for every German evaluation.

The Summen- und Saldenliste is the account-by-account proof behind the BWA,
and the Kontoblatt is the proof behind the Summen- und Saldenliste. All three
have to agree to the cent, and a tax advisor will check exactly that. The
surest way to make them agree is to give them one and the same reading of the
ledger -- including how a general reversal is counted, and which entries are
in scope at all -- rather than three that happen to look alike today.

Totals come from here. The Kontoblatt reads rows rather than totals and so
runs a query of its own, but it cuts that query with the same ``LedgerScope``
and reads a reversal through the same rule (``reversal.reversal_sides``), so
the sheet and the figure it was opened from cannot drift apart.
"""

from datetime import date
from typing import NamedTuple

import frappe
from frappe import _
from frappe.utils import flt
from frappe.utils.nestedset import get_descendants_of

from erpnext_germany.bookkeeping.account_ranges import AccountRange, covered_by
from erpnext_germany.bookkeeping.reversal import net_of_reversals

# Amounts below this count as no movement at all.
ROUNDING_TOLERANCE = 0.005


class LedgerScope(NamedTuple):
	"""Which ledger entries an evaluation is asking about.

	One named model rather than a row of optional arguments, because
	``get_totals(company, None, from_date, to_date, True)`` is not something a
	reader can check, and because the Kontoblatt has to cut its own query the
	same way this one is cut or the two answer different questions.

	Both date bounds are inclusive. ``None`` anywhere means "no limit of that
	kind", which is how the opening balance asks for everything ever booked.
	"""

	company: str
	from_date: date | None = None
	to_date: date | None = None
	cost_centers: list[str] | None = None
	accounts: list[str] | None = None
	skip_period_closing: bool = False
	# Set for a group: every company whose ledger is read. Appended rather than
	# put next to ``company`` so that existing positional callers stay valid.
	companies: tuple[str, ...] | None = None

	@property
	def in_scope(self) -> str | tuple[str, ...]:
		"""The company, or the companies of a group, this scope reads."""
		return self.companies or self.company

	def apply(self, query, gl_entry):
		"""Cut a GL Entry query down to this scope.

		Cancelled entries are never in scope: they were taken back, and an
		evaluation that counted them would show turnover that did not happen.
		A general reversal is a different thing and stays in -- see
		``reversal.reversal_sides`` for how it is read.
		"""
		of_company = (
			gl_entry.company.isin(list(self.companies))
			if self.companies
			else gl_entry.company == self.company
		)
		query = query.where(of_company & (gl_entry.is_cancelled == 0))

		if self.from_date:
			query = query.where(gl_entry.posting_date >= self.from_date)

		if self.to_date:
			query = query.where(gl_entry.posting_date <= self.to_date)

		if self.skip_period_closing:
			query = query.where(gl_entry.voucher_type != "Period Closing Voucher")

		if self.cost_centers is not None:
			query = query.where(gl_entry.cost_center.isin(self.cost_centers))

		if self.accounts is not None:
			query = query.where(gl_entry.account.isin(self.accounts))

		return query


def get_totals(scope: LedgerScope) -> dict[str, frappe._dict]:
	"""Debit and credit totals per account, for the entries in scope.

	A general reversal is read as a minus on the side of the entry it undoes,
	so a corrected mistake leaves the turnover figures where they were instead
	of inflating both sides.
	"""
	gl_entry = frappe.qb.DocType("GL Entry")
	# A group is added up in the currency its companies keep their books in;
	# a single company reads each account in the account's own currency.
	debit, credit = net_of_reversals(gl_entry, scope.in_scope, in_company_currency=bool(scope.companies))

	query = scope.apply(
		frappe.qb.from_(gl_entry)
		.select(gl_entry.account, debit.as_("debit"), credit.as_("credit"))
		.groupby(gl_entry.account),
		gl_entry,
	)

	return {row.account: row for row in query.run(as_dict=True)}


def get_ledger_accounts(companies: tuple[str, ...]) -> dict[str, frappe._dict]:
	"""The ledger accounts of the company, or of every company of a group.

	Shared by the evaluations that assign accounts to lines by number, so that
	the BWA and the UStVA label an account -- and name its company in a group --
	the same way.
	"""
	rows = frappe.get_all(
		"Account",
		filters={"company": ("in", list(companies)), "is_group": 0},
		fields=[
			"name",
			"account_number",
			"account_name",
			"account_label",
			"root_type",
			"account_type",
			"company",
		],
	)
	for_group = len(companies) > 1
	abbreviations = (
		dict(
			frappe.get_all(
				"Company", filters={"name": ("in", list(companies))}, fields=["name", "abbr"], as_list=True
			)
		)
		if for_group
		else {}
	)
	for row in rows:
		row.label = row.account_label or row.account_name
		if for_group:
			# The same number occurs once per company; say whose account it is.
			row.label = f"{row.label} ({abbreviations.get(row.company) or row.company})"

	return {row.name: row for row in rows}


def assign_accounts(
	ranges_by_line: dict[object, tuple[AccountRange, ...]],
	accounts: dict[str, frappe._dict],
) -> dict[object, list[str]]:
	"""Which accounts each line of a form covers, by the line's key.

	Worked out once per evaluation, so every column and every check of it
	reads the same arrangement.
	"""
	return {
		key: sorted(name for name, account in accounts.items() if covered_by(account.account_number, ranges))
		for key, ranges in ranges_by_line.items()
	}


def movement(totals: dict[str, frappe._dict], names: list[str]) -> tuple[float, float]:
	"""Debit and credit of the given accounts in one reading of the ledger."""
	debit = sum(flt(totals.get(name, {}).get("debit")) for name in names)
	credit = sum(flt(totals.get(name, {}).get("credit")) for name in names)
	return debit, credit


def get_cost_centers(cost_center: str | None) -> list[str] | None:
	"""The cost center including all of its descendants, or None for no filter."""
	if not cost_center:
		return None

	return [cost_center, *get_descendants_of("Cost Center", cost_center)]


def get_companies(company: str) -> tuple[str, ...] | None:
	"""The companies a group evaluation reads, or None for a single company.

	A group company carries no ledger of its own in most setups; what is asked
	for when it is chosen is the sum of the companies below it. No elimination
	of intra-group balances happens here: this is the plain sum, and it says so
	wherever it is printed.

	The companies have to keep their books in one currency. Figures in
	different currencies cannot be added up, and converting them is a
	consolidation with rates and dates of its own -- not something to do in
	passing, so the evaluation is refused instead.
	"""
	if not company or not frappe.get_cached_value("Company", company, "is_group"):
		return None

	companies = (company, *get_descendants_of("Company", company))
	check_one_currency(company, companies)
	return companies


def check_one_currency(group: str, companies: tuple[str, ...]):
	"""Refuse a group whose companies keep their books in different currencies."""
	currencies = sorted(
		set(frappe.get_all("Company", filters={"name": ("in", list(companies))}, pluck="default_currency"))
	)
	if len(currencies) > 1:
		frappe.throw(
			_(
				"The companies of {0} keep their books in different currencies ({1}). "
				"A group evaluation adds their figures up and cannot do that across currencies."
			).format(group, ", ".join(currencies))
		)
