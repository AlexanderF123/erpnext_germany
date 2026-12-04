# Copyright (c) 2026, ALYF GmbH and Contributors
# See license.txt

import frappe
from erpnext.accounts.doctype.sales_invoice.test_sales_invoice import create_sales_invoice
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, nowdate

from erpnext_germany.bookkeeping import open_item_actions as actions
from erpnext_germany.bookkeeping.report.offene_posten import offene_posten as report

COMPANY = "_Test Company"
BANK = "_Test Bank - _TC"
SKONTO = "_Test Account Cost for Goods Sold - _TC"


class TestOffenePosten(FrappeTestCase):
	def setUp(self):
		self.invoice = create_sales_invoice(company=COMPANY, posting_date=nowdate(), rate=100, qty=1)

	def run_report(self, **overrides):
		filters = {"company": COMPANY, "party_type": "Customer", "report_date": nowdate()}
		filters.update(overrides)
		return report.execute(filters)[1]

	def configure_skonto(self):
		settings = frappe.get_single("Open Item Settings")
		settings.set(
			"skonto_accounts",
			[{"company": COMPANY, "party_type": "Customer", "skonto_account": SKONTO}],
		)
		settings.save()

	def pay(self, amount, with_skonto=0):
		name = actions.create_payment(
			party_type="Customer",
			vouchers=[self.invoice.name],
			bank_account=BANK,
			posting_date=nowdate(),
			amount=amount,
			reference_no="TEST",
			with_skonto=with_skonto,
		)
		return frappe.get_doc("Payment Entry", name)

	# --- the list ------------------------------------------------------------

	def test_without_filters_nothing_is_shown(self):
		self.assertEqual(report.execute({})[1], [])

	def test_a_submitted_invoice_is_an_open_item_under_its_party(self):
		rows = self.run_report(party=self.invoice.customer)

		item = next(row for row in rows if row.get("voucher_no") == self.invoice.name)
		self.assertEqual(item["outstanding"], self.invoice.outstanding_amount)
		self.assertTrue(any(row["is_party"] and row["party"] == self.invoice.customer for row in rows))

	def test_a_paid_invoice_is_no_longer_open(self):
		self.pay(self.invoice.outstanding_amount).submit()

		rows = self.run_report(party=self.invoice.customer)

		self.assertNotIn(self.invoice.name, [row.get("voucher_no") for row in rows])

	# --- payments ------------------------------------------------------------

	def test_a_payment_is_prepared_as_a_draft(self):
		payment = self.pay(self.invoice.outstanding_amount)

		self.assertEqual(payment.docstatus, 0)
		self.assertEqual(payment.references[0].reference_name, self.invoice.name)
		self.assertEqual(payment.references[0].allocated_amount, self.invoice.outstanding_amount)

	def test_a_skonto_without_configured_account_is_refused(self):
		settings = frappe.get_single("Open Item Settings")
		settings.set("skonto_accounts", [])
		settings.save()

		with self.assertRaises(frappe.ValidationError):
			self.pay(self.invoice.outstanding_amount - 2, with_skonto=1)

	def test_a_skonto_settles_the_invoice_in_full(self):
		self.configure_skonto()

		payment = self.pay(self.invoice.outstanding_amount - 2, with_skonto=1)

		self.assertEqual(payment.references[0].allocated_amount, self.invoice.outstanding_amount)
		self.assertAlmostEqual(sum(row.amount for row in payment.deductions), 2.0)
		self.assertAlmostEqual(payment.difference_amount, 0.0)
		payment.submit()
		self.assertEqual(frappe.db.get_value("Sales Invoice", self.invoice.name, "outstanding_amount"), 0)

	# --- dunning -------------------------------------------------------------

	def test_an_invoice_not_yet_due_is_not_dunned(self):
		frappe.db.set_value("Sales Invoice", self.invoice.name, "due_date", add_days(nowdate(), 10))

		result = actions.create_dunnings([self.invoice.name])

		self.assertEqual(result["dunnings"], [])
		self.assertEqual(result["skipped"], [self.invoice.name])
