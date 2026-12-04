# Copyright (c) 2026, ALYF GmbH and Contributors
# See license.txt

import frappe
from frappe.tests.utils import FrappeTestCase

NAME = "UStVA Schema Test"


def schema(rows: list[dict], **kwargs):
	doc = frappe.new_doc("UStVA Schema")
	doc.schema_name = kwargs.pop("schema_name", NAME)
	doc.update(kwargs)
	for row in rows:
		doc.append("rows", row)

	return doc


def base_row(code: str = "81", rate: float = 19, accounts: str = "440000-440099", sign: str = "+"):
	return {
		"code": code,
		"label": "Line",
		"row_type": "Tax Base",
		"sign": sign,
		"rate": rate,
		"accounts": accounts,
	}


def tax_row(code: str = "66", accounts: str = "140600", sign: str = "-", **kwargs):
	return {
		"code": code,
		"label": "Line",
		"row_type": "Tax Amount",
		"sign": sign,
		"accounts": accounts,
		**kwargs,
	}


class TestUStVASchema(FrappeTestCase):
	def tearDown(self):
		for name in frappe.get_all("UStVA Schema", filters={"schema_name": ("like", "UStVA Schema Test%")}):
			frappe.delete_doc("UStVA Schema", name.name, force=True)

	def test_a_simple_form_is_accepted_and_reads_as_rows(self):
		doc = schema([base_row(), tax_row()], excluded_accounts="710000-719999")
		doc.insert()
		rows = doc.as_rows()

		self.assertEqual([row.code for row in rows], ["81", "66"])
		self.assertEqual(rows[0].rate, 19)
		self.assertEqual(rows[1].sign, -1)
		self.assertEqual(len(doc.excluded_ranges()), 1)

	def test_a_kennzahl_appears_once(self):
		with self.assertRaises(frappe.ValidationError):
			schema([base_row("81"), base_row("81", accounts="440100")]).insert()

	def test_the_result_kennzahl_cannot_be_configured(self):
		with self.assertRaises(frappe.ValidationError):
			schema([tax_row("83")]).insert()

	def test_a_tax_amount_cannot_carry_a_rate(self):
		with self.assertRaises(frappe.ValidationError):
			schema([tax_row(rate=19)]).insert()

	def test_a_kennzahl_without_accounts_is_refused(self):
		with self.assertRaises(frappe.ValidationError):
			schema([base_row(accounts=" ")]).insert()

	def test_a_broken_range_is_refused(self):
		with self.assertRaises(frappe.ValidationError):
			schema([base_row(accounts="440099-440000")]).insert()

	def test_a_broken_excluded_range_is_refused(self):
		with self.assertRaises(frappe.ValidationError):
			schema([base_row()], excluded_accounts="abc").insert()

	def test_two_kennzahlen_cannot_cover_the_same_account(self):
		with self.assertRaises(frappe.ValidationError):
			schema([base_row("81", accounts="440000-440099"), base_row("86", accounts="440050")]).insert()

	def test_adjacent_ranges_of_two_kennzahlen_are_accepted(self):
		schema([base_row("81", accounts="440000-440099"), base_row("86", accounts="440100")]).insert()

	def test_a_kennzahl_is_stored_without_surrounding_spaces(self):
		doc = schema([base_row(" 81 ")])
		doc.insert()

		self.assertEqual(doc.rows[0].code, "81")

	def test_only_one_form_is_the_default(self):
		first = schema([base_row()], is_default=1)
		first.insert()
		schema([base_row()], schema_name=NAME + " 2", is_default=1).insert()

		first.reload()
		self.assertFalse(first.is_default)
