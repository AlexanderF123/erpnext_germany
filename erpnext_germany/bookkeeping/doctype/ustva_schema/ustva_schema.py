# Copyright (c) 2026, ALYF GmbH and contributors
# For license information, please see license.txt

"""The arrangement of an Umsatzsteuer-Voranmeldung.

A form is checked here rather than when it is read: a return that adds up
wrongly is filed with the tax office, and nobody recalculates it by hand to
find out.
"""

import frappe
from frappe import _
from frappe.model.document import Document

from erpnext_germany.bookkeeping.bwa import AccountRange, parse_ranges
from erpnext_germany.bookkeeping.ustva import BASE, PAYABLE_CODE, ROW_TYPES, Row


class UStVASchema(Document):
	def validate(self):
		self.validate_codes()
		self.validate_rows()
		self.validate_excluded_accounts()
		self.validate_single_default()

	def validate_codes(self):
		"""A Kennzahl is what the return is read by, so it appears once.

		Kennzahl 83 is the result and is worked out, never configured: a form
		that fed accounts into it would declare a payment nobody computed.
		"""
		seen = set()
		for row in self.rows:
			code = (row.code or "").strip()
			if not code:
				frappe.throw(_("Row {0} has no Kennzahl.").format(row.idx))

			if code == PAYABLE_CODE:
				frappe.throw(
					_("Kennzahl {0} is the result of the return and is worked out from the others.").format(
						PAYABLE_CODE
					)
				)

			if code in seen:
				frappe.throw(_("Kennzahl {0} appears twice.").format(code))

			row.code = code
			seen.add(code)

	def validate_rows(self):
		for row in self.rows:
			if row.row_type not in ROW_TYPES:
				frappe.throw(_("Kennzahl {0} has an unknown type {1}.").format(row.code, row.row_type))

			if row.row_type != BASE and row.rate:
				frappe.throw(_("Kennzahl {0} is a tax amount and cannot carry a rate.").format(row.code))

			if (row.rate or 0) < 0:
				frappe.throw(_("Kennzahl {0} has a negative rate.").format(row.code))

			if not (row.accounts or "").strip():
				frappe.throw(_("Kennzahl {0} covers no accounts.").format(row.code))

			try:
				parse_ranges(row.accounts)
			except ValueError as error:
				frappe.throw(_("Kennzahl {0}: {1}").format(row.code, str(error)))

	def validate_excluded_accounts(self):
		try:
			parse_ranges(self.excluded_accounts)
		except ValueError as error:
			frappe.throw(_("Excluded Accounts: {0}").format(str(error)))

	def validate_single_default(self):
		"""Exactly one arrangement can be the one the report opens with."""
		if not self.is_default:
			return

		for other in frappe.get_all(
			"UStVA Schema", filters={"is_default": 1, "name": ("!=", self.name)}, pluck="name"
		):
			# Through the document, so the change is versioned like any other.
			schema = frappe.get_doc("UStVA Schema", other)
			schema.is_default = 0
			schema.save()

	def as_rows(self) -> list[Row]:
		"""The form in the shape the arithmetic works on."""
		return [
			Row(
				code=row.code,
				label=row.label,
				row_type=row.row_type,
				sign=-1 if row.sign == "-" else 1,
				rate=row.rate or 0.0,
				ranges=parse_ranges(row.accounts),
			)
			for row in self.rows
		]

	def excluded_ranges(self) -> tuple[AccountRange, ...]:
		return parse_ranges(self.excluded_accounts)
