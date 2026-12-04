// Copyright (c) 2026, ALYF GmbH and contributors
// For license information, please see license.txt
/* eslint-disable */

frappe.query_reports["Offene Posten"] = {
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
			fieldname: "party_type",
			label: __("Party Type"),
			fieldtype: "Select",
			options: [
				{ value: "Customer", label: __("Customer") },
				{ value: "Supplier", label: __("Supplier") },
			],
			default: "Customer",
			reqd: 1,
			on_change() {
				frappe.query_report.set_filter_value("party", "");
			},
		},
		{
			fieldname: "party",
			label: __("Party"),
			fieldtype: "Dynamic Link",
			get_options() {
				return frappe.query_report.get_filter_value("party_type");
			},
		},
		{
			fieldname: "report_date",
			label: __("As On Date"),
			fieldtype: "Date",
			default: frappe.datetime.get_today(),
			reqd: 1,
		},
		{
			fieldname: "only_overdue",
			label: __("Only Overdue Items"),
			fieldtype: "Check",
			default: 0,
		},
	],

	// One party and its items fold together; the indent comes with the data.
	tree: true,

	get_datatable_options(options) {
		return Object.assign(options, { checkboxColumn: true });
	},

	formatter(value, row, column, data, default_formatter) {
		const formatted = default_formatter(value, row, column, data);

		if (column.fieldname === "days_overdue" && data && !data.is_party && value > 0) {
			return `<span class="indicator orange">${formatted}</span>`;
		}

		if (data && data.is_party) {
			return `<span style="font-weight: 600">${formatted}</span>`;
		}

		return formatted;
	},

	onload(report) {
		report.page.add_inner_button(__("Create Payment"), () => create_payment(report));
		report.page.add_inner_button(__("Create Dunning"), () => create_dunning(report));
	},
};

function selected_items(report) {
	/* The checked rows that are open items, not the party lines above them. */
	const indexes = report.datatable.rowmanager.getCheckedRows();
	return indexes.map((index) => report.data[index]).filter((row) => row && !row.is_party);
}

function create_payment(report) {
	const items = selected_items(report);
	if (!items.length) {
		frappe.msgprint(__("Select the invoices to settle."));
		return;
	}

	const companies = [...new Set(items.map((item) => item.company))];
	if (companies.length > 1) {
		frappe.msgprint(__("All selected invoices need the same {0}.", [__("company")]));
		return;
	}

	// The payment is written at exchange rate 1, so only an account in the
	// company's own currency can take it.
	const company_currency = erpnext.get_currency(companies[0]);
	const open_total = items.reduce((total, item) => total + (item.outstanding || 0), 0);
	const dialog = new frappe.ui.Dialog({
		title: __("Create Payment"),
		fields: [
			{
				fieldname: "bank_account",
				label: __("Bank or Cash Account"),
				fieldtype: "Link",
				options: "Account",
				reqd: 1,
				get_query: () => ({
					filters: {
						company: companies[0],
						account_type: ["in", ["Bank", "Cash"]],
						is_group: 0,
						account_currency: company_currency,
					},
				}),
			},
			{
				fieldname: "posting_date",
				label: __("Posting Date"),
				fieldtype: "Date",
				default: frappe.datetime.get_today(),
				reqd: 1,
			},
			{
				fieldname: "amount",
				label: __("Amount"),
				fieldtype: "Currency",
				default: open_total,
				reqd: 1,
				description: __("Selected open total: {0}", [format_currency(open_total)]),
			},
			{
				fieldname: "reference_no",
				label: __("Reference No"),
				fieldtype: "Data",
				reqd: 1,
			},
			{
				fieldname: "with_skonto",
				label: __("Settle in full with Skonto"),
				fieldtype: "Check",
				description: __(
					"The difference between the open total and the amount is booked as Skonto on the accounts set in Open Item Settings."
				),
			},
		],
		primary_action_label: __("Create Draft"),
		primary_action(values) {
			frappe.call({
				method: "erpnext_germany.bookkeeping.open_item_actions.create_payment",
				args: {
					party_type: frappe.query_report.get_filter_value("party_type"),
					vouchers: items.map((item) => item.voucher_no),
					...values,
				},
				freeze: true,
				callback(response) {
					dialog.hide();
					if (response.message) {
						frappe.set_route("Form", "Payment Entry", response.message);
					}
				},
			});
		},
	});
	dialog.show();
}

function create_dunning(report) {
	if (frappe.query_report.get_filter_value("party_type") !== "Customer") {
		frappe.msgprint(__("Dunnings are written to customers only."));
		return;
	}

	const invoices = selected_items(report)
		.filter((item) => item.voucher_type === "Sales Invoice")
		.map((item) => item.voucher_no);
	if (!invoices.length) {
		frappe.msgprint(__("Select the invoices to dun."));
		return;
	}

	frappe.call({
		method: "erpnext_germany.bookkeeping.open_item_actions.create_dunnings",
		args: { invoices },
		freeze: true,
		callback(response) {
			const result = response.message || {};
			const links = (result.dunnings || []).map((name) =>
				frappe.utils.get_form_link("Dunning", name, true)
			);
			let message = links.length
				? __("Draft dunnings created: {0}", [links.join(", ")])
				: __("No dunning created.");
			if ((result.skipped || []).length) {
				message += "<br>" + __("Not overdue, left out: {0}", [result.skipped.join(", ")]);
			}
			frappe.msgprint(message);
		},
	});
}
