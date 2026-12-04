# Copyright (c) 2026, ALYF GmbH and contributors
# For license information, please see license.txt

"""The BWA and its proof, filed as one document.

A BWA goes to a bank or a tax advisor together with the Summen- und
Saldenliste it was drawn from: the first says what the month came to, the
second lets the reader check it account by account. Sent as two files they get
separated, and then the sheet is a claim without its evidence.

Both parts are produced by the reports that own them, with the filters of the
page the download was asked from. Nothing is worked out a second time here, so
the PDF cannot say anything the two reports do not say.
"""

import frappe
from babel.dates import format_date
from frappe import _
from frappe.utils import cint, flt, fmt_money, format_datetime, now_datetime
from frappe.utils.pdf import get_pdf

from erpnext_germany.bookkeeping.ledger import get_companies
from erpnext_germany.utils.periods import get_month_range

BWA_REPORT = "Betriebswirtschaftliche Auswertung"
ACCOUNT_BALANCES_REPORT = "Summen- und Saldenliste"
TEMPLATE = "erpnext_germany/templates/bookkeeping/evaluation_pdf.html"

# What stands in a cell that has no figure. A dash rather than a nought: an
# account that cannot carry an opening balance is not an account with none.
NO_VALUE = "\N{EN DASH}"

# Columns that say what a row is rather than what it amounts to.
TEXT_FIELD_TYPES = ("Data", "Link")

# Left out of the printed list: every figure is in the company currency, and
# the column would only cost the width the figures need.
OMITTED_FIELDS = ("account_currency",)


@frappe.whitelist()
def download(filters: str | dict):
	"""Hand the BWA and the Summen- und Saldenliste back as one PDF."""
	filters = frappe._dict(frappe.parse_json(filters) or {})
	check_access(filters)

	frappe.local.response.filename = get_file_name(filters)
	frappe.local.response.filecontent = get_pdf(render(filters), {"orientation": "Landscape"})
	frappe.local.response.type = "pdf"


def check_access(filters: frappe._dict):
	"""Whoever may not read the two reports may not have them as a file either."""
	if not filters.company:
		frappe.throw(_("Choose the company the evaluation should be drawn up for."))

	for report in (BWA_REPORT, ACCOUNT_BALANCES_REPORT):
		if not frappe.get_cached_doc("Report", report).is_permitted():
			frappe.throw(
				_("You are not permitted to read the report {0}.").format(_(report)), frappe.PermissionError
			)

	# A group is the sum of its companies, so each of them has to be readable.
	for company in get_companies(filters.company) or (filters.company,):
		frappe.has_permission("Company", "read", company, throw=True)


def render(filters: frappe._dict) -> str:
	# Loaded by its fixed path from the app, never from a string someone could
	# have written: the template is code, and only the context is data.
	return frappe.get_template(TEMPLATE).render(get_context(filters))


def get_context(filters: frappe._dict) -> dict:
	# Imported here: the reports import the bookkeeping package, and this module
	# is part of it.
	from erpnext_germany.bookkeeping.report.betriebswirtschaftliche_auswertung import (
		betriebswirtschaftliche_auswertung as bwa_report,
	)
	from erpnext_germany.erpnext_germany.report.summen__und_saldenliste import (
		summen__und_saldenliste as account_balances_report,
	)

	bwa_filters = frappe._dict(filters, evaluation=bwa_report.EVALUATION_BWA)
	bwa_columns, bwa_data = bwa_report.execute(bwa_filters)

	balances_filters = frappe._dict(filters)
	balances_filters.setdefault("hide_empty_rows", 1)
	balances_filters.setdefault("with_previous_year", 0)
	balances_columns, balances_data = account_balances_report.execute(balances_filters)

	companies = get_companies(filters.company)
	return {
		"company": filters.company,
		# Named on the page, because a sum over companies that does not say
		# which companies is not a figure anyone can check.
		"group_members": [company for company in companies or () if company != filters.company],
		"period": get_period_label(filters),
		"cost_center": filters.cost_center,
		"bwa_schema": filters.bwa_schema,
		"printed_on": _("Printed on {0}").format(format_datetime(now_datetime())),
		"sections": [
			{"title": _(BWA_REPORT), "table": as_table(bwa_columns, bwa_data)},
			{"title": _(ACCOUNT_BALANCES_REPORT), "table": as_table(balances_columns, balances_data)},
		],
	}


def get_period_label(filters: frappe._dict) -> str:
	"""The month the evaluation covers, written out."""
	fiscal_year_start = frappe.get_cached_value("Fiscal Year", filters.fiscal_year, "year_start_date")
	if not fiscal_year_start:
		frappe.throw(_("Fiscal Year {0} not found").format(filters.fiscal_year))

	month_start, _month_end = get_month_range(fiscal_year_start, cint(filters.month))
	return format_date(month_start, format="MMMM yyyy", locale=frappe.local.lang)


def get_file_name(filters: frappe._dict) -> str:
	name = f"BWA und SuSa {filters.company} {filters.fiscal_year}-{cint(filters.month):02d}.pdf"
	# Company names carry slashes and ampersands; a file name must not.
	return "".join(character if character.isalnum() or character in " .-_" else "_" for character in name)


def as_table(columns: list[dict], data: list[dict]) -> dict:
	"""A report result as rows of ready-to-print cells.

	Formatted here rather than in the template, so that what a figure looks
	like is decided in one place and can be tested without rendering a page.
	"""
	columns = [column for column in columns if column.get("fieldname") not in OMITTED_FIELDS]
	return {
		"columns": [{"label": column.get("label"), "is_figure": not is_text(column)} for column in columns],
		"rows": [
			{
				"is_result": cint(row.get("is_result")),
				"indent": cint(row.get("indent")),
				"cells": [
					{"text": format_cell(column, row), "is_figure": not is_text(column)} for column in columns
				],
			}
			for row in data
		],
	}


def is_text(column: dict) -> bool:
	return column.get("fieldtype") in TEXT_FIELD_TYPES


def format_cell(column: dict, row: dict) -> str:
	value = row.get(column.get("fieldname"))
	if is_text(column):
		return str(value or "")

	if value is None:
		return NO_VALUE

	# A ratio line holds a percentage in the columns the other lines hold
	# money in, so it has to say so rather than read as an amount.
	if column.get("fieldtype") == "Percent" or cint(row.get("is_ratio")):
		return f"{fmt_money(flt(value), precision=1)} %"

	return fmt_money(flt(value), precision=2)
