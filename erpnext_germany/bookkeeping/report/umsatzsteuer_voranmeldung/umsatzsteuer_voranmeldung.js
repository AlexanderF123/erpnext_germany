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
		set_default_schema(report);
	},

	formatter(value, row, column, data, default_formatter) {
		if (column.fieldname === "label" && data && data.account) {
			return get_ledger_link(data, data.label);
		}

		const formatted = default_formatter(value, row, column, data);
		if (data && data.is_result) {
			return `<span style="font-weight: 600">${formatted}</span>`;
		}

		return formatted;
	},
};

function set_default_schema(report) {
	/* Open on the arrangement marked as the default, so the report is usable
	without a decision the first time it is opened. */
	if (frappe.query_report.get_filter_value("ustva_schema")) {
		return;
	}

	frappe.db
		.get_value("UStVA Schema", { is_default: 1, disabled: 0 }, "name")
		.then(({ message }) => {
			if (message && message.name) {
				report.set_filter_value("ustva_schema", message.name);
			}
		});
}

function get_ledger_link(data, label) {
	/* Link an account to its Kontoblatt for the period of the return. */
	const filters = frappe.query_report.get_filter_values();

	return erpnext_germany.account_sheet.link(
		{
			// The account's own company: under a group the chosen company is
			// the group, and the Kontoblatt is kept per company.
			company: data.company || filters.company,
			account: data.account,
			from_date: data.period_from_date,
			to_date: data.period_to_date,
		},
		label
	);
}
