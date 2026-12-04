# Copyright (c) 2026, ALYF GmbH and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class UStVARow(Document):
	"""One Kennzahl of a UStVA form.

	Either a Bemessungsgrundlage, from which the form computes the tax, or a
	tax amount declared as booked. The form as a whole is checked on the
	schema, because whether a Kennzahl is valid depends on the others.
	"""

	pass
