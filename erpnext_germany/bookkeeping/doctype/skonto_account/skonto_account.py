# Copyright (c) 2026, ALYF GmbH and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class SkontoAccount(Document):
	"""Where the Skonto on the base of one tax account is booked, in one company."""

	# begin: auto-generated types
	# This code is auto-generated. Do not modify anything in this block.

	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		company: DF.Link
		cost_center: DF.Link | None
		parent: DF.Data
		parentfield: DF.Data
		parenttype: DF.Data
		party_type: DF.Literal["Customer", "Supplier"]
		skonto_account: DF.Link
		tax_account: DF.Link | None
	# end: auto-generated types

	pass
