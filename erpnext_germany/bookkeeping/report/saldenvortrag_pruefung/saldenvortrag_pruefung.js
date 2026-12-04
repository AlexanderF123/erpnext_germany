// Copyright (c) 2026, ALYF GmbH and contributors
// For license information, please see license.txt
/* eslint-disable */

frappe.query_reports["Saldenvortrag Pruefung"] = {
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
			fieldname: "fiscal_year",
			label: __("Fiscal Year"),
			fieldtype: "Link",
			options: "Fiscal Year",
			default: erpnext.utils.get_fiscal_year(),
			reqd: 1,
		},
		{
			fieldname: "only_findings",
			label: __("Only Lines With Findings"),
			fieldtype: "Check",
			default: 0,
		},
	],

	// One section and its lines fold together; the indent comes with the data.
	tree: true,

	formatter(value, row, column, data, default_formatter) {
		const formatted = default_formatter(value, row, column, data);

		if (column.fieldname === "status" && data) {
			const color = data.finding_count ? "orange" : "green";
			return `<span class="indicator ${color}">${formatted}</span>`;
		}

		if (data && data.is_section) {
			return `<span style="font-weight: 600">${formatted}</span>`;
		}

		return formatted;
	},
};
