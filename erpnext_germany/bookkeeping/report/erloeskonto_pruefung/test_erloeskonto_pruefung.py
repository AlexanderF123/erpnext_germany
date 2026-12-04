# Copyright (c) 2026, ALYF GmbH and Contributors
# See license.txt

import frappe
from erpnext.accounts.doctype.sales_invoice.test_sales_invoice import create_sales_invoice
from frappe.tests.utils import FrappeTestCase
from frappe.utils import nowdate

from erpnext_germany.bookkeeping.income_account_check import NOT_INCOME
from erpnext_germany.bookkeeping.report.erloeskonto_pruefung import erloeskonto_pruefung as report

COMPANY = "_Test Company"
EXPENSE = "_Test Account Cost for Goods Sold - _TC"


class TestErloeskontoPruefung(FrappeTestCase):
	def run_report(self, **overrides):
		filters = {"company": COMPANY, "from_date": nowdate(), "to_date": nowdate()}
		filters.update(overrides)
		return report.execute(filters)[1]

	def lines_of(self, invoice: str, rows: list[dict]) -> list[dict]:
		return [row for row in rows if row.get("invoice") == invoice and not row["is_invoice"]]

	def test_a_draft_is_listed_with_its_lines(self):
		invoice = create_sales_invoice(company=COMPANY, posting_date=nowdate(), do_not_submit=True)

		rows = self.run_report()

		self.assertIn(invoice.name, [row["invoice"] for row in rows if row["is_invoice"]])
		self.assertEqual(len(self.lines_of(invoice.name, rows)), len(invoice.items) + len(invoice.taxes))

	def test_a_submitted_invoice_is_not_listed(self):
		invoice = create_sales_invoice(company=COMPANY, posting_date=nowdate())

		rows = self.run_report()

		self.assertNotIn(invoice.name, [row["invoice"] for row in rows])

	def test_revenue_on_an_expense_account_is_reported(self):
		invoice = create_sales_invoice(
			company=COMPANY, posting_date=nowdate(), income_account=EXPENSE, do_not_submit=True
		)
		expected = report.finding_labels()[NOT_INCOME]

		lines = self.lines_of(invoice.name, self.run_report())

		self.assertTrue(any(expected in line["findings"] for line in lines))

	def test_without_filters_nothing_is_shown(self):
		self.assertEqual(report.execute({}), (report.get_columns(), []))

	def test_the_report_does_not_write(self):
		invoice = create_sales_invoice(company=COMPANY, posting_date=nowdate(), do_not_submit=True)
		modified = frappe.db.get_value("Sales Invoice", invoice.name, "modified")

		self.run_report()

		self.assertEqual(frappe.db.get_value("Sales Invoice", invoice.name, "modified"), modified)
