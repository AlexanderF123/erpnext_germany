// Copyright (c) 2026, ALYF GmbH and contributors
// For license information, please see license.txt

// What the evaluations that are drawn up from a schema share.

frappe.provide("erpnext_germany.evaluation");

Object.assign(erpnext_germany.evaluation, {
	/** Open on the arrangement marked as the default, so the report is usable
	 * without a decision the first time it is opened. */
	set_default_schema(report, fieldname, doctype) {
		if (frappe.query_report.get_filter_value(fieldname)) {
			return;
		}

		frappe.db
			.get_value(doctype, { is_default: 1, disabled: 0 }, "name")
			.then(({ message }) => {
				if (message && message.name) {
					report.set_filter_value(fieldname, message.name);
				}
			});
	},
});
