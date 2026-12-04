# Copyright (c) 2026, ALYF GmbH and Contributors
# See license.txt

import frappe
from frappe.tests.utils import FrappeTestCase

from erpnext_germany.bookkeeping.doctype.posting_batch.test_posting_batch import (
	TEST_COMPANY,
	fiscal_year_for,
	posting_accounts,
)
from erpnext_germany.bookkeeping.report.umsatzsteuer_voranmeldung import (
	umsatzsteuer_voranmeldung as report,
)

test_dependencies = ["Company"]

SCHEMA = "UStVA Test"
REVENUE_NUMBER = "91100"
INPUT_TAX_NUMBER = "91300"
LOOSE_REVENUE_NUMBER = "91900"
EXCLUDED_REVENUE_NUMBER = "91950"
IN_PERIOD = "2026-06-15"
PERIOD = {"from_date": "2026-06-01", "to_date": "2026-06-30"}


def group_account(root_type: str) -> str:
	return frappe.get_all(
		"Account",
		filters={"company": TEST_COMPANY, "is_group": 1, "root_type": root_type},
		pluck="name",
		order_by="lft asc",
		limit=1,
	)[0]


def ensure_account(number: str, label: str, root_type: str, account_type: str = "") -> str:
	"""An account with a known number, created once and reused.

	Posting commits, so an account these tests book to has to outlive the
	rollback -- otherwise the ledger would keep entries whose account is gone.
	"""
	existing = frappe.get_all(
		"Account", filters={"company": TEST_COMPANY, "account_number": number}, pluck="name"
	)
	if existing:
		return existing[0]

	return (
		frappe.get_doc(
			{
				"doctype": "Account",
				"company": TEST_COMPANY,
				"account_name": label,
				"account_number": number,
				"parent_account": group_account(root_type),
				"root_type": root_type,
				"account_type": account_type,
				"is_group": 0,
			}
		)
		.insert()
		.name
	)


def ensure_schema(rows: list[dict] | None = None) -> str:
	"""A small form of our own, so the tests do not depend on a chart."""
	if frappe.db.exists("UStVA Schema", SCHEMA):
		doc = frappe.get_doc("UStVA Schema", SCHEMA)
		doc.rows = []
	else:
		doc = frappe.new_doc("UStVA Schema")
		doc.schema_name = SCHEMA

	doc.chart_of_accounts = "Test"
	doc.excluded_accounts = EXCLUDED_REVENUE_NUMBER
	for row in rows or [
		{
			"code": "81",
			"label": "Umsaetze 19 %",
			"row_type": "Tax Base",
			"sign": "+",
			"rate": 19,
			"accounts": "91100-91199",
		},
		{
			"code": "66",
			"label": "Vorsteuer",
			"row_type": "Tax Amount",
			"sign": "-",
			"accounts": "91300-91399",
		},
	]:
		doc.append("rows", row)

	doc.save()
	return doc.name


class TestUmsatzsteuerVoranmeldung(FrappeTestCase):
	def setUp(self):
		# Idempotent and per test: posting commits, so what a test books
		# outlives the rollback while the accounts would not.
		self.revenue = ensure_account(REVENUE_NUMBER, "UStVA Test Erloese 19", "Income")
		self.input_tax = ensure_account(INPUT_TAX_NUMBER, "UStVA Test Vorsteuer", "Asset", "Tax")
		self.loose = ensure_account(LOOSE_REVENUE_NUMBER, "UStVA Test Ohne Kennzahl", "Income")
		self.excluded = ensure_account(EXCLUDED_REVENUE_NUMBER, "UStVA Test Nicht steuerbar", "Income")
		self.bank = posting_accounts("Asset", 1)[0]
		ensure_schema()

	# --- helpers ----------------------------------------------------------

	def book(self, account: str, amount: float, direction: str, on: str = IN_PERIOD):
		batch = frappe.get_doc(
			{
				"doctype": "Posting Batch",
				"company": TEST_COMPANY,
				"fiscal_year": fiscal_year_for(on),
				"from_date": on,
				"to_date": on,
				"entries": [
					{
						"posting_date": on,
						"amount": amount,
						"direction": direction,
						"account": account,
						"against_account": self.bank,
					}
				],
			}
		).insert()
		batch.post()

	def run_report(self, **overrides) -> list[dict]:
		filters = {"company": TEST_COMPANY, "ustva_schema": SCHEMA, "show_accounts": 1, **PERIOD}
		filters.update(overrides)
		_columns, data = report.execute(filters)
		return data

	def kennzahl(self, code: str, data: list[dict] | None = None) -> dict:
		return next(row for row in (data or self.run_report()) if row.get("code") == code)

	# --- the figures ------------------------------------------------------

	def test_revenue_is_declared_in_whole_euros_with_the_tax_of_the_form(self):
		before = self.kennzahl("81")["base"] or 0
		self.book(self.revenue, 1000.99, "Credit")

		line = self.kennzahl("81")
		self.assertEqual(line["base"], before + 1000)
		self.assertEqual(line["tax"], round((before + 1000) * 0.19, 2))

	def test_the_advance_payment_sets_input_tax_against_output_tax(self):
		data = self.run_report()
		before = self.kennzahl("83", data)["tax"]
		output_before = self.kennzahl("81", data)["tax"] or 0

		self.book(self.revenue, 1000.0, "Credit")
		self.book(self.input_tax, 50.0, "Debit")

		data = self.run_report()
		output_after = self.kennzahl("81", data)["tax"]
		self.assertAlmostEqual(
			self.kennzahl("83", data)["tax"], before + (output_after - output_before) - 50.0, places=2
		)

	def test_an_account_under_no_kennzahl_is_listed_below_the_return(self):
		self.book(self.loose, 123.0, "Credit")

		labels = [row["label"] for row in self.run_report()]
		self.assertIn("Not covered by the return", labels)
		self.assertTrue(any(LOOSE_REVENUE_NUMBER in label for label in labels))

	def test_an_excluded_account_is_not_listed(self):
		self.book(self.excluded, 77.0, "Credit")

		labels = [row["label"] for row in self.run_report()]
		self.assertFalse(any(EXCLUDED_REVENUE_NUMBER in label for label in labels))

	def test_an_account_under_two_kennzahlen_is_refused(self):
		ensure_schema(
			[
				{
					"code": "81",
					"label": "A",
					"row_type": "Tax Base",
					"sign": "+",
					"rate": 19,
					"accounts": "91100-91199",
				},
				{
					"code": "86",
					"label": "B",
					"row_type": "Tax Base",
					"sign": "+",
					"rate": 7,
					"accounts": "91100",
				},
			]
		)

		with self.assertRaises(frappe.ValidationError):
			self.run_report()

	def test_a_period_that_ends_before_it_starts_is_refused(self):
		with self.assertRaises(frappe.ValidationError):
			self.run_report(from_date="2026-06-30", to_date="2026-06-01")
