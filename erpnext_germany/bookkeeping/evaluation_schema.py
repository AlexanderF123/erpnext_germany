# Copyright (c) 2026, ALYF GmbH and contributors
# For license information, please see license.txt

"""What every arrangement of an evaluation (BWA Schema, UStVA Schema) shares."""

import frappe
from frappe.model.document import Document


def ensure_single_default(schema: Document):
	"""Exactly one arrangement can be the one the report opens with.

	Marking one as the default takes the mark from the others, through the
	document, so the change is versioned like any other.
	"""
	if not schema.is_default:
		return

	for other in frappe.get_all(
		schema.doctype, filters={"is_default": 1, "name": ("!=", schema.name)}, pluck="name"
	):
		previous = frappe.get_doc(schema.doctype, other)
		previous.is_default = 0
		previous.save()
