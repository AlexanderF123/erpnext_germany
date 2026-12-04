# Copyright (c) 2026, ALYF GmbH and Contributors
# See license.txt

import frappe
from frappe.tests.utils import FrappeTestCase

from erpnext_germany.bookkeeping import evaluation_pdf
from erpnext_germany.bookkeeping.doctype.posting_batch.test_posting_batch import (
	IN_PERIOD,
	TEST_COMPANY,
	fiscal_year_for,
)
from erpnext_germany.bookkeeping.report.betriebswirtschaftliche_auswertung import (
	test_betriebswirtschaftliche_auswertung as bwa_tests,
)

test_dependencies = ["Company"]

MONEY = {"fieldname": "current", "fieldtype": "Currency", "label": "June"}
SHARE = {"fieldname": "deviation", "fieldtype": "Percent", "label": "Deviation"}
LABEL = {"fieldname": "label", "fieldtype": "Data", "label": "Item"}


class TestEvaluationPdf(FrappeTestCase):
	def filters(self, **overrides) -> frappe._dict:
		filters = frappe._dict(
			company=TEST_COMPANY,
			bwa_schema=bwa_tests.SCHEMA,
			fiscal_year=fiscal_year_for(IN_PERIOD),
			month=6,
		)
		filters.update(overrides)
		return filters

	# --- what a cell looks like -------------------------------------------

	def test_a_missing_figure_is_a_dash_not_a_nought(self):
		"""An account that cannot carry a balance is not an account with none."""
		self.assertEqual(evaluation_pdf.format_cell(MONEY, {"current": None}), evaluation_pdf.NO_VALUE)
		self.assertNotEqual(evaluation_pdf.format_cell(MONEY, {"current": 0}), evaluation_pdf.NO_VALUE)

	def test_a_ratio_line_reads_as_a_percentage(self):
		"""It sits in a money column and must not read as an amount."""
		self.assertTrue(evaluation_pdf.format_cell(MONEY, {"current": 40.0, "is_ratio": 1}).endswith(" %"))
		self.assertTrue(evaluation_pdf.format_cell(SHARE, {"deviation": 12.5}).endswith(" %"))
		self.assertFalse(evaluation_pdf.format_cell(MONEY, {"current": 40.0}).endswith(" %"))

	def test_text_stays_text(self):
		self.assertEqual(evaluation_pdf.format_cell(LABEL, {"label": "Umsatzerloese"}), "Umsatzerloese")
		self.assertEqual(evaluation_pdf.format_cell(LABEL, {}), "")

	def test_the_currency_column_is_left_out_of_the_printed_list(self):
		table = evaluation_pdf.as_table(
			[LABEL, {"fieldname": "account_currency", "fieldtype": "Link", "label": "Currency"}, MONEY],
			[{"label": "Bank", "account_currency": "EUR", "current": 1.0}],
		)

		self.assertEqual([column["label"] for column in table["columns"]], ["Item", "June"])
		self.assertEqual(len(table["rows"][0]["cells"]), 2)

	def test_a_file_name_carries_nothing_a_file_system_refuses(self):
		name = evaluation_pdf.get_file_name(self.filters(company="A & B / C GmbH"))

		self.assertTrue(name.endswith("-06.pdf"))
		self.assertNotIn("/", name)
		self.assertNotIn("&", name)

	# --- the document -----------------------------------------------------

	def test_both_evaluations_are_in_the_one_document(self):
		bwa_tests.ensure_schema()
		html = evaluation_pdf.render(self.filters())

		self.assertIn("Betriebswirtschaftliche Auswertung", html)
		self.assertIn("Summen- und Saldenliste", html)
		self.assertIn(TEST_COMPANY, html)
		self.assertIn("Umsatzerloese", html)

	def test_a_single_company_is_not_announced_as_a_group(self):
		bwa_tests.ensure_schema()
		context = evaluation_pdf.get_context(self.filters())

		self.assertEqual(context["group_members"], [])

	# --- who may have it --------------------------------------------------

	def test_the_download_needs_a_company(self):
		with self.assertRaises(frappe.ValidationError):
			evaluation_pdf.check_access(self.filters(company=None))

	def test_whoever_may_not_read_the_reports_gets_no_file(self):
		frappe.set_user("Guest")
		try:
			with self.assertRaises(frappe.PermissionError):
				evaluation_pdf.check_access(self.filters())
		finally:
			frappe.set_user("Administrator")
