// Copyright (c) 2026, ALYF GmbH and contributors
// For license information, please see license.txt
/* eslint-disable */

frappe.query_reports["Umsatzsteuer-Voranmeldung"] = {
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
			fieldname: "ustva_schema",
			label: __("UStVA Schema"),
			fieldtype: "Link",
			options: "UStVA Schema",
			reqd: 1,
			get_query: () => ({ filters: { disabled: 0 } }),
		},
		{
			// A return is filed for the month before, so that is what opens.
			fieldname: "from_date",
			label: __("From Date"),
			fieldtype: "Date",
			default: frappe.datetime.month_start(
				frappe.datetime.add_months(frappe.datetime.get_today(), -1)
			),
			reqd: 1,
		},
		{
			fieldname: "to_date",
			label: __("To Date"),
			fieldtype: "Date",
			default: frappe.datetime.month_end(
				frappe.datetime.add_months(frappe.datetime.get_today(), -1)
			),
			reqd: 1,
		},
		{
			fieldname: "show_accounts",
			label: __("Show Accounts"),
			fieldtype: "Check",
			default: 1,
		},
	],

	// The accounts sit under the Kennzahl they belong to and open from there.
	initial_depth: 0,

	onload(report) {
		erpnext_germany.evaluation.set_default_schema(report, "ustva_schema", "UStVA Schema");
	},

	formatter(value, row, column, data, default_formatter) {
		if (column.fieldname === "label" && data && data.account) {
			return erpnext_germany.account_sheet.row_link(data, data.label);
		}

		const formatted = default_formatter(value, row, column, data);
		if (data && data.is_result) {
			return `<span style="font-weight: 600">${formatted}</span>`;
		}

		return formatted;
	},
};
