# Copyright (c) 2026, ALYF GmbH and Contributors
# See license.txt

import frappe
from frappe.tests.utils import FrappeTestCase

from erpnext_germany.bookkeeping import ledger
from erpnext_germany.bookkeeping.doctype.posting_batch.test_posting_batch import TEST_COMPANY

test_dependencies = ["Company"]


class TestLedgerGroups(FrappeTestCase):
	def test_a_company_on_its_own_is_not_a_group(self):
		"""None, so that a single company is read exactly as it always was."""
		self.assertFalse(frappe.get_cached_value("Company", TEST_COMPANY, "is_group"))
		self.assertIsNone(ledger.get_companies(TEST_COMPANY))

	def test_companies_in_one_currency_can_be_added_up(self):
		ledger.check_one_currency(TEST_COMPANY, (TEST_COMPANY,))

	def test_companies_in_different_currencies_are_refused(self):
		"""Adding up across currencies would print a figure that means nothing."""
		own = frappe.get_cached_value("Company", TEST_COMPANY, "default_currency")
		others = frappe.get_all("Company", filters={"default_currency": ("!=", own)}, pluck="name", limit=1)
		if not others:
			self.skipTest("Every company on this site keeps its books in the same currency")

		with self.assertRaises(frappe.ValidationError):
			ledger.check_one_currency(TEST_COMPANY, (TEST_COMPANY, others[0]))

	def test_a_group_scope_reads_every_company_named(self):
		scope = ledger.LedgerScope(company=TEST_COMPANY, companies=(TEST_COMPANY, "_Test Company 2"))

		self.assertEqual(scope.in_scope, (TEST_COMPANY, "_Test Company 2"))
		self.assertEqual(ledger.LedgerScope(company=TEST_COMPANY).in_scope, TEST_COMPANY)
