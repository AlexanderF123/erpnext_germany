// Copyright (c) 2026, ALYF GmbH and contributors
// For license information, please see license.txt
/* eslint-disable */

frappe.query_reports["Erloeskonto Pruefung"] = {
	filters: [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			default: frappe.defaults.get_user_default("Company"),
			reqd: 1,
		},
		{
			fieldname: "from_date",
			label: __("From Date"),
			fieldtype: "Date",
			default: frappe.datetime.year_start(),
			reqd: 1,
		},
		{
			fieldname: "to_date",
			label: __("To Date"),
			fieldtype: "Date",
			default: frappe.datetime.year_end(),
			reqd: 1,
		},
		{
			fieldname: "only_findings",
			label: __("Only Lines With Findings"),
			fieldtype: "Check",
			default: 0,
		},
	],

	// One invoice and its lines fold together; the indent comes with the data.
	tree: true,

	formatter(value, row, column, data, default_formatter) {
		const formatted = default_formatter(value, row, column, data);

		if (column.fieldname === "findings" && data && data.finding_count) {
			return `<span class="indicator orange">${formatted}</span>`;
		}

		if (data && data.is_invoice) {
			return `<span style="font-weight: 600">${formatted}</span>`;
		}

		return formatted;
	},
};
