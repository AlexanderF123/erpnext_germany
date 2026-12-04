# Copyright (c) 2026, ALYF GmbH and contributors
# For license information, please see license.txt

"""Draft Sales Invoices, line by line, with the accounts they would book to.

Read-only on purpose. The report shows what a submit would put into the
ledger and what looks wrong about it; submitting stays in the invoice itself,
where ERPNext's own validation runs and where a person decides.

One row per invoice, and under it one row per item line and per tax line with
its account and cost center. What the rules in ``income_account_check`` find
is written next to the line it concerns.
"""

import frappe
from erpnext.setup.doctype.brand.brand import get_brand_defaults
from erpnext.setup.doctype.item_group.item_group import get_item_group_defaults
from erpnext.stock.doctype.item.item import get_item_defaults
from frappe import _
from frappe.utils import cint, flt, getdate

from erpnext_germany.bookkeeping.income_account_check import (
	DISABLED,
	FOREIGN_COMPANY,
	MISSING,
	NO_NUMBER,
	NOT_INCOME,
	NOT_ITEM_DEFAULT,
	UNKNOWN,
	AccountInfo,
	check_account,
	check_income_line,
	resolve_item_default,
)
from erpnext_germany.bookkeeping.ledger import get_companies

ITEM = "Item"
TAX = "Tax"


def finding_labels() -> dict[str, str]:
	return {
		MISSING: _("No account"),
		UNKNOWN: _("Account does not exist"),
		FOREIGN_COMPANY: _("Account of another company"),
		DISABLED: _("Account disabled"),
		NO_NUMBER: _("Account without number"),
		NOT_INCOME: _("Positive amount on an account that is not Income"),
		NOT_ITEM_DEFAULT: _("Deviates from the item's default income account"),
	}


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not (filters.company and filters.from_date and filters.to_date):
		# The report opens with its default filters; an incomplete set is not
		# an error worth a dialog, just nothing to show yet.
		return get_columns(), []

	companies = get_companies(filters.company) or (filters.company,)
	return get_columns(), get_data(filters, companies)


def get_columns() -> list[dict]:
	return [
		{
			"fieldname": "invoice",
			"label": _("Sales Invoice"),
			"fieldtype": "Link",
			"options": "Sales Invoice",
			"width": 160,
		},
		{"fieldname": "posting_date", "label": _("Posting Date"), "fieldtype": "Date", "width": 100},
		{
			"fieldname": "customer",
			"label": _("Customer"),
			"fieldtype": "Link",
			"options": "Customer",
			"width": 160,
		},
		{"fieldname": "line_type", "label": _("Line"), "fieldtype": "Data", "width": 70},
		{"fieldname": "item_code", "label": _("Item"), "fieldtype": "Link", "options": "Item", "width": 160},
		{
			"fieldname": "account",
			"label": _("Account"),
			"fieldtype": "Link",
			"options": "Account",
			"width": 240,
		},
		{
			"fieldname": "cost_center",
			"label": _("Cost Center"),
			"fieldtype": "Link",
			"options": "Cost Center",
			"width": 160,
		},
		{"fieldname": "amount", "label": _("Amount"), "fieldtype": "Currency", "width": 110},
		{
			"fieldname": "item_default",
			"label": _("Default Income Account"),
			"fieldtype": "Link",
			"options": "Account",
			"width": 240,
		},
		{"fieldname": "findings", "label": _("Findings"), "fieldtype": "Data", "width": 360},
		{
			"fieldname": "company",
			"label": _("Company"),
			"fieldtype": "Link",
			"options": "Company",
			"width": 160,
		},
	]


def get_data(filters: frappe._dict, companies: tuple[str, ...]) -> list[dict]:
	invoices = get_invoices(companies, getdate(filters.from_date), getdate(filters.to_date))
	if not invoices:
		return []

	names = [invoice.name for invoice in invoices]
	items = group_by_parent(get_item_lines(names))
	taxes = group_by_parent(get_tax_lines(names))
	accounts = get_accounts(items, taxes)
	labels = finding_labels()
	defaults = {}
	only_findings = cint(filters.only_findings)

	rows = []
	for invoice in invoices:
		lines = []
		for item in items.get(invoice.name, []):
			default = item_default(item.item_code, invoice.company, defaults)
			codes = check_income_line(
				item.income_account,
				accounts.get(item.income_account),
				invoice.company,
				flt(item.base_net_amount),
				default,
			)
			lines.append(
				line_row(
					invoice,
					ITEM,
					item.income_account,
					item.cost_center,
					item.base_net_amount,
					codes,
					labels,
					item_code=item.item_code,
					item_default=default,
				)
			)

		for tax in taxes.get(invoice.name, []):
			codes = check_account(tax.account_head, accounts.get(tax.account_head), invoice.company)
			lines.append(
				line_row(
					invoice,
					TAX,
					tax.account_head,
					tax.cost_center,
					tax.base_tax_amount_after_discount_amount,
					codes,
					labels,
				)
			)

		count = sum(line["finding_count"] for line in lines)
		if only_findings and not count:
			continue

		rows.append(
			{
				"invoice": invoice.name,
				"posting_date": invoice.posting_date,
				"customer": invoice.customer,
				"amount": invoice.base_grand_total,
				"findings": _("{0} findings").format(count) if count else "",
				"finding_count": count,
				"company": invoice.company,
				"indent": 0,
				"is_invoice": 1,
			}
		)
		rows.extend(line for line in lines if line["finding_count"] or not only_findings)

	return rows


def line_row(invoice, line_type, account, cost_center, amount, codes, labels, **extra) -> dict:
	return {
		"invoice": invoice.name,
		"line_type": _(line_type),
		"account": account,
		"cost_center": cost_center,
		"amount": amount,
		"findings": "; ".join(labels[code] for code in codes),
		"finding_count": len(codes),
		"company": invoice.company,
		"indent": 1,
		"is_invoice": 0,
		**extra,
	}


def get_invoices(companies: tuple[str, ...], from_date, to_date) -> list[frappe._dict]:
	return frappe.get_all(
		"Sales Invoice",
		filters={
			"docstatus": 0,
			"company": ("in", list(companies)),
			"posting_date": ("between", (from_date, to_date)),
		},
		fields=["name", "company", "customer", "posting_date", "base_grand_total"],
		order_by="posting_date asc, name asc",
	)


def get_item_lines(invoices: list[str]) -> list[frappe._dict]:
	return frappe.get_all(
		"Sales Invoice Item",
		filters={"parent": ("in", invoices), "parenttype": "Sales Invoice"},
		fields=["parent", "idx", "item_code", "income_account", "cost_center", "base_net_amount"],
		order_by="parent asc, idx asc",
	)


def get_tax_lines(invoices: list[str]) -> list[frappe._dict]:
	return frappe.get_all(
		"Sales Taxes and Charges",
		filters={"parent": ("in", invoices), "parenttype": "Sales Invoice"},
		fields=["parent", "idx", "account_head", "cost_center", "base_tax_amount_after_discount_amount"],
		order_by="parent asc, idx asc",
	)


def group_by_parent(lines: list[frappe._dict]) -> dict[str, list[frappe._dict]]:
	grouped = {}
	for line in lines:
		grouped.setdefault(line.parent, []).append(line)
	return grouped


def get_accounts(items: dict, taxes: dict) -> dict[str, AccountInfo]:
	names = {line.income_account for lines in items.values() for line in lines if line.income_account}
	names |= {line.account_head for lines in taxes.values() for line in lines if line.account_head}
	if not names:
		return {}

	return {
		account.name: AccountInfo(
			account.name,
			account.company,
			account.root_type,
			bool(account.disabled),
			account.account_number,
		)
		for account in frappe.get_all(
			"Account",
			filters={"name": ("in", list(names))},
			fields=["name", "company", "root_type", "disabled", "account_number"],
		)
	}


def item_default(item_code: str | None, company: str, cache: dict) -> str | None:
	"""The income account ERPNext would suggest for this item in this company."""
	key = (item_code, company)
	if key not in cache:
		cache[key] = resolve_item_default(*default_sources(item_code, company))
	return cache[key]


def default_sources(item_code: str | None, company: str) -> tuple:
	company_account = frappe.get_cached_value("Company", company, "default_income_account")
	if not item_code or not frappe.db.exists("Item", item_code):
		return None, None, None, company_account

	return (
		get_item_defaults(item_code, company).get("income_account"),
		get_item_group_defaults(item_code, company).get("income_account"),
		get_brand_defaults(item_code, company).get("income_account"),
		company_account,
	)
