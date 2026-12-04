# Copyright (c) 2026, ALYF GmbH and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class OpenItemSettings(Document):
	"""Accounts the OP-Liste books to when it writes a payment."""

	# begin: auto-generated types
	# This code is auto-generated. Do not modify anything in this block.

	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		from erpnext_germany.bookkeeping.doctype.skonto_account.skonto_account import SkontoAccount

		skonto_accounts: DF.Table[SkontoAccount]
	# end: auto-generated types

	def validate(self):
		seen = set()
		for row in self.skonto_accounts:
			key = (row.company, row.party_type, row.tax_account or "")
			if key in seen:
				frappe.throw(
					_("Row {0}: {1} already has a Skonto account for {2} and this tax account.").format(
						row.idx, row.company, _(row.party_type)
					)
				)
			seen.add(key)

			for fieldname in ("tax_account", "skonto_account"):
				account = row.get(fieldname)
				if account and frappe.db.get_value("Account", account, "company") != row.company:
					frappe.throw(
						_("Row {0}: account {1} does not belong to {2}.").format(
							row.idx, account, row.company
						)
					)
