# Copyright (c) 2026, ALYF GmbH and contributors
# For license information, please see license.txt

"""The open items of customers or suppliers, per party, as of a day.

Read from the Payment Ledger, the same source ERPNext's own outstanding
amounts come from: everything booked against one voucher adds up to what is
still open on it. A party gets a line with its totals, and under it one line
per open item with its due date, days overdue and dunning level.

The list itself only reads. Its buttons prepare a draft Payment Entry or a
draft Dunning for the selected items (see ``open_item_actions``).
"""

import frappe
from frappe import _
from frappe.utils import cint, date_diff, flt, getdate, nowdate

from erpnext_germany.bookkeeping.ledger import get_companies
from erpnext_germany.bookkeeping.party import OPEN_ITEM_TYPES, party_field

ROUNDING_TOLERANCE = 0.005


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not (filters.company and filters.party_type in OPEN_ITEM_TYPES):
		# Opened with incomplete default filters: nothing to show yet.
		return get_columns(filters), []

	companies = get_companies(filters.company) or (filters.company,)
	report_date = getdate(filters.report_date or nowdate())
	return get_columns(filters), get_data(filters, companies, report_date)


def get_columns(filters: frappe._dict) -> list[dict]:
	party_type = filters.get("party_type") or "Customer"
	return [
		{
			"fieldname": "party",
			"label": _(party_type),
			"fieldtype": "Link",
			"options": party_type,
			"width": 160,
		},
		{"fieldname": "party_name", "label": _("Name"), "fieldtype": "Data", "width": 200},
		{"fieldname": "voucher_type", "label": _("Voucher Type"), "fieldtype": "Data", "width": 120},
		{
			"fieldname": "voucher_no",
			"label": _("Voucher"),
			"fieldtype": "Dynamic Link",
			"options": "voucher_type",
			"width": 160,
		},
		{"fieldname": "posting_date", "label": _("Posting Date"), "fieldtype": "Date", "width": 100},
		{"fieldname": "due_date", "label": _("Due Date"), "fieldtype": "Date", "width": 100},
		{"fieldname": "days_overdue", "label": _("Days Overdue"), "fieldtype": "Int", "width": 90},
		{"fieldname": "invoiced", "label": _("Invoiced"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "outstanding", "label": _("Outstanding"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "overdue", "label": _("Overdue"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "dunning_level", "label": _("Dunning Level"), "fieldtype": "Int", "width": 90},
		{"fieldname": "last_dunning", "label": _("Last Dunning"), "fieldtype": "Date", "width": 100},
		{
			"fieldname": "account",
			"label": _("Account"),
			"fieldtype": "Link",
			"options": "Account",
			"width": 200,
		},
		{
			"fieldname": "company",
			"label": _("Company"),
			"fieldtype": "Link",
			"options": "Company",
			"width": 160,
		},
	]


def get_data(filters: frappe._dict, companies: tuple[str, ...], report_date) -> list[dict]:
	items = get_open_items(filters, companies, report_date)
	if not items:
		return []

	dunnings = get_dunnings([item.voucher_no for item in items if item.voucher_type == "Sales Invoice"])
	names = get_party_names(filters.party_type, {item.party for item in items})
	only_overdue = cint(filters.only_overdue)

	by_party = {}
	for item in items:
		days = date_diff(report_date, item.due_date) if item.due_date else 0
		overdue = item.outstanding if days > 0 and item.outstanding > 0 else 0.0
		if only_overdue and not overdue:
			continue

		level, last = dunnings.get(item.voucher_no, (0, None))
		by_party.setdefault((item.party, item.company), []).append(
			{
				"party": item.party,
				"voucher_type": item.voucher_type,
				"voucher_no": item.voucher_no,
				"posting_date": item.posting_date,
				"due_date": item.due_date,
				"days_overdue": max(days, 0),
				"invoiced": item.invoiced,
				"outstanding": item.outstanding,
				"overdue": overdue,
				"dunning_level": level,
				"last_dunning": last,
				"account": item.account,
				"company": item.company,
				"indent": 1,
				"is_party": 0,
			}
		)

	rows = []
	for (party, company), lines in sorted(
		by_party.items(), key=lambda entry: (names.get(entry[0][0]) or entry[0][0], entry[0][1])
	):
		rows.append(
			{
				"party": party,
				"party_name": names.get(party),
				"outstanding": flt(sum(line["outstanding"] for line in lines), 2),
				"overdue": flt(sum(line["overdue"] for line in lines), 2),
				"dunning_level": max(line["dunning_level"] for line in lines),
				"company": company,
				"indent": 0,
				"is_party": 1,
			}
		)
		rows.extend(lines)
	return rows


def get_open_items(filters: frappe._dict, companies: tuple[str, ...], report_date) -> list[frappe._dict]:
	"""One row per open voucher, as the Payment Ledger stands on the report date."""
	conditions = ""
	values = {
		"companies": companies,
		"party_type": filters.party_type,
		"report_date": report_date,
	}
	if filters.party:
		conditions = "AND ple.party = %(party)s"
		values["party"] = filters.party

	rows = frappe.db.sql(
		f"""
		SELECT
			ple.company,
			ple.party,
			ple.account,
			ple.against_voucher_type AS voucher_type,
			ple.against_voucher_no AS voucher_no,
			MIN(CASE WHEN ple.voucher_no = ple.against_voucher_no THEN ple.posting_date END) AS posting_date,
			MIN(CASE WHEN ple.voucher_no = ple.against_voucher_no THEN ple.due_date END) AS due_date,
			SUM(CASE WHEN ple.voucher_no = ple.against_voucher_no THEN ple.amount ELSE 0 END) AS invoiced,
			SUM(ple.amount) AS outstanding
		FROM `tabPayment Ledger Entry` ple
		WHERE ple.company IN %(companies)s
			AND ple.party_type = %(party_type)s
			AND ple.delinked = 0
			AND ple.posting_date <= %(report_date)s
			{conditions}
		GROUP BY ple.company, ple.party, ple.account, ple.against_voucher_type, ple.against_voucher_no
		HAVING ABS(SUM(ple.amount)) >= {ROUNDING_TOLERANCE}
		ORDER BY due_date, posting_date, voucher_no
		""",
		values,
		as_dict=True,
	)
	for row in rows:
		row.invoiced = flt(row.invoiced, 2)
		row.outstanding = flt(row.outstanding, 2)
	return rows


def get_dunnings(invoices: list[str]) -> dict[str, tuple[int, object]]:
	"""Highest dunning level and date of the last submitted Dunning per invoice."""
	if not invoices:
		return {}

	rows = frappe.db.sql(
		"""
		SELECT overdue.sales_invoice, MAX(overdue.dunning_level), MAX(dunning.posting_date)
		FROM `tabOverdue Payment` overdue
		JOIN `tabDunning` dunning ON dunning.name = overdue.parent
		WHERE dunning.docstatus = 1 AND overdue.sales_invoice IN %(invoices)s
		GROUP BY overdue.sales_invoice
		""",
		{"invoices": tuple(invoices)},
	)
	return {invoice: (cint(level), last) for invoice, level, last in rows}


def get_party_names(party_type: str, parties: set[str]) -> dict[str, str]:
	if not parties:
		return {}

	# customer_name or supplier_name on the party itself.
	fieldname = f"{party_field(party_type)}_name"
	return dict(
		frappe.get_all(
			party_type,
			filters={"name": ("in", list(parties))},
			fields=["name", fieldname],
			as_list=True,
		)
	)
