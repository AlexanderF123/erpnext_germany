# Copyright (c) 2026, ALYF GmbH and Contributors
# See license.txt

from erpnext.accounts.doctype.sales_invoice.test_sales_invoice import create_sales_invoice
from erpnext.accounts.utils import get_fiscal_year
from frappe.tests.utils import FrappeTestCase
from frappe.utils import nowdate

from erpnext_germany.bookkeeping.report.saldenvortrag_pruefung import saldenvortrag_pruefung as report

COMPANY = "_Test Company"


class TestSaldenvortragPruefung(FrappeTestCase):
	def run_report(self, **overrides):
		filters = {"company": COMPANY, "fiscal_year": get_fiscal_year(nowdate(), company=COMPANY)[0]}
		filters.update(overrides)
		return report.execute(filters)[1]

	def test_without_filters_nothing_is_shown(self):
		self.assertEqual(report.execute({}), (report.get_columns(), []))

	def test_every_section_is_shown_even_when_clean(self):
		sections = [row["label"] for row in self.run_report() if row["is_section"]]
		self.assertEqual(len(sections), 3)

	def test_an_open_invoice_is_carried_as_an_open_item(self):
		invoice = create_sales_invoice(company=COMPANY, posting_date=nowdate())

		rows = self.run_report()

		line = next(
			row
			for row in rows
			if not row["is_section"]
			and row.get("party") == invoice.customer
			and row.get("account") == invoice.debit_to
		)
		# The test customer may carry other items from other tests; what has to
		# hold is that ledger and open items tell the same story.
		self.assertAlmostEqual(line["difference"], 0.0, places=2)

	def test_a_year_with_entries_but_no_closing_voucher_is_reported(self):
		create_sales_invoice(company=COMPANY, posting_date=nowdate())

		rows = self.run_report(only_findings=1)

		result = [
			row
			for row in rows
			if not row["is_section"] and row.get("company") == COMPANY and row.get("label")
		]
		self.assertTrue(any(row["finding_count"] for row in result))
