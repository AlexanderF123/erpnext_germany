# Copyright (c) 2026, ALYF GmbH and contributors
# For license information, please see license.txt

"""What the OP-Liste can do with the items selected in it.

Both actions write drafts only. A Payment Entry is posted when somebody
submits it; a Dunning is sent when somebody submits and sends it. The list
prepares the document with the arithmetic done -- allocation, Skonto split,
dunning level -- and opens it; the decision stays with a person.
"""

import json
from collections import OrderedDict

import frappe
from erpnext.accounts.doctype.sales_invoice.sales_invoice import create_dunning as map_dunning
from frappe import _
from frappe.utils import cint, flt, getdate, nowdate

from erpnext_germany.bookkeeping.party import OPEN_ITEM_TYPES
from erpnext_germany.bookkeeping.skonto import NET, TAX, TaxLine, allocate, split_skonto

PARTY_ACCOUNT_FIELD = {"Sales Invoice": "debit_to", "Purchase Invoice": "credit_to"}
TAX_TABLE = {"Sales Invoice": "Sales Taxes and Charges", "Purchase Invoice": "Purchase Taxes and Charges"}
PAYMENT_TYPE = {"Customer": "Receive", "Supplier": "Pay"}
# A deduction is a debit on its account. A Skonto granted to a customer is
# one (less revenue, less tax owed); a Skonto received from a supplier is the
# opposite (less expense, less input tax).
DEDUCTION_SIGN = {"Customer": 1, "Supplier": -1}


def rule_messages() -> dict[str, str]:
	"""The messages of the pure rules in ``skonto``, translated for the user."""
	return {
		"A payment needs a positive amount.": _("A payment needs a positive amount."),
		"Only items with a positive outstanding amount can be settled.": _(
			"Only items with a positive outstanding amount can be settled."
		),
		"With Skonto the payment has to be less than what is open.": _(
			"With Skonto the payment has to be less than what is open."
		),
		"An invoice without a positive total has nothing to grant a Skonto on.": _(
			"An invoice without a positive total has nothing to grant a Skonto on."
		),
		"The tax lines add up to more than the net total; the Skonto cannot be split.": _(
			"The tax lines add up to more than the net total; the Skonto cannot be split."
		),
	}


def parse_list(value) -> list:
	return json.loads(value) if isinstance(value, str) else list(value or [])


def rule_error(error: ValueError):
	frappe.throw(rule_messages().get(str(error), str(error)))


@frappe.whitelist()
def create_payment(
	party_type: str,
	vouchers: str | list[str],
	bank_account: str,
	posting_date: str,
	amount: float,
	reference_no: str,
	with_skonto: int = 0,
) -> str:
	"""Prepare a draft Payment Entry settling the selected invoices of one party."""
	frappe.has_permission("Payment Entry", "create", throw=True)
	if party_type not in PAYMENT_TYPE:
		frappe.throw(_("Choose Customer or Supplier."))

	invoice_doctype = OPEN_ITEM_TYPES[party_type]
	invoices = get_invoices(invoice_doctype, parse_list(vouchers))
	company, party, party_account = check_invoices(invoices, invoice_doctype, party_type)
	check_bank_account(bank_account, company)

	try:
		allocation = allocate(
			flt(amount), [flt(invoice.outstanding_amount) for invoice in invoices], cint(with_skonto)
		)
	except ValueError as error:
		rule_error(error)

	payment = frappe.new_doc("Payment Entry")
	payment.update(
		{
			"payment_type": PAYMENT_TYPE[party_type],
			"company": company,
			"posting_date": getdate(posting_date),
			"party_type": party_type,
			"party": party,
			"paid_from": party_account if party_type == "Customer" else bank_account,
			"paid_to": bank_account if party_type == "Customer" else party_account,
			"paid_amount": flt(amount),
			"received_amount": flt(amount),
			"source_exchange_rate": 1,
			"target_exchange_rate": 1,
			"reference_no": reference_no,
			"reference_date": getdate(posting_date),
		}
	)
	for invoice, allocated in zip(invoices, allocation.allocated, strict=True):
		if allocated:
			payment.append(
				"references",
				{
					"reference_doctype": invoice_doctype,
					"reference_name": invoice.name,
					"allocated_amount": allocated,
				},
			)

	if cint(with_skonto):
		for deduction in skonto_deductions(invoices, allocation.skonto, invoice_doctype, party_type, company):
			payment.append("deductions", deduction)

	payment.insert()
	return payment.name


def get_invoices(invoice_doctype: str, names: list[str]) -> list[frappe._dict]:
	if not names:
		frappe.throw(_("Select the invoices to settle."))

	invoices = frappe.get_all(
		invoice_doctype,
		filters={"name": ("in", names), "docstatus": 1},
		fields=[
			"name",
			"company",
			"currency",
			"is_return",
			"outstanding_amount",
			"base_grand_total",
			"base_net_total",
			"due_date",
			"posting_date",
			f"{PARTY_ACCOUNT_FIELD[invoice_doctype]} as party_account",
			f"{'customer' if invoice_doctype == 'Sales Invoice' else 'supplier'} as party",
		],
		order_by="due_date asc, posting_date asc, name asc",
	)
	missing = sorted(set(names) - {invoice.name for invoice in invoices})
	if missing:
		frappe.throw(
			_(
				"Only submitted invoices can be settled here: {0}. "
				"Use Payment Reconciliation for payments, credit notes and journal entries."
			).format(", ".join(missing))
		)
	return invoices


def check_invoices(
	invoices: list[frappe._dict], invoice_doctype: str, party_type: str
) -> tuple[str, str, str]:
	"""One company, one party, one party account, company currency, no returns."""
	for fieldname, label in (
		("company", _("company")),
		("party", _(party_type)),
		("party_account", _("account")),
	):
		if len({invoice[fieldname] for invoice in invoices}) > 1:
			frappe.throw(_("All selected invoices need the same {0}.").format(label))

	first = invoices[0]
	company_currency = frappe.get_cached_value("Company", first.company, "default_currency")
	for invoice in invoices:
		if invoice.currency != company_currency:
			frappe.throw(
				_("{0} is in {1}; only invoices in {2} can be settled here.").format(
					invoice.name, invoice.currency, company_currency
				)
			)
		if invoice.is_return:
			frappe.throw(_("{0} is a return; use Payment Reconciliation to set it off.").format(invoice.name))

	return first.company, first.party, first.party_account


def check_bank_account(account: str, company: str):
	bank = frappe.db.get_value(
		"Account", account, ["company", "account_type", "is_group", "account_currency"], as_dict=True
	)
	if not bank or bank.company != company or bank.is_group or bank.account_type not in ("Bank", "Cash"):
		frappe.throw(_("{0} is not a bank or cash account of {1}.").format(account, company))

	# The entry is written at exchange rate 1; a foreign currency account would
	# receive the company currency amount as if it were its own.
	company_currency = frappe.get_cached_value("Company", company, "default_currency")
	if bank.account_currency != company_currency:
		frappe.throw(
			_("{0} is kept in {1}; only accounts in {2} can be used here.").format(
				account, bank.account_currency, company_currency
			)
		)


def skonto_deductions(
	invoices: list[frappe._dict], skonto: list[float], invoice_doctype: str, party_type: str, company: str
) -> list[dict]:
	"""The deduction rows of a Payment Entry that book the Skonto."""
	accounts = skonto_accounts(company, party_type)
	default_cost_center = frappe.get_cached_value("Company", company, "cost_center")
	sign = DEDUCTION_SIGN[party_type]

	rows = OrderedDict()
	for invoice, amount in zip(invoices, skonto, strict=True):
		if not amount:
			continue

		try:
			shares = split_skonto(
				amount,
				flt(invoice.base_grand_total),
				flt(invoice.base_net_total),
				tax_lines(invoice_doctype, invoice.name),
			)
		except ValueError as error:
			rule_error(error)

		for share in shares:
			if not share.amount:
				# Nothing to book, so no Skonto account is needed for it.
				continue
			if share.kind == TAX:
				account, cost_center = share.tax_account, default_cost_center
			elif share.kind == NET:
				rule = accounts.get(share.tax_account or "")
				if not rule:
					frappe.throw(
						_(
							"No Skonto account set for {0}, {1} and tax account {2}. "
							"Add it in Open Item Settings."
						).format(company, _(party_type), share.tax_account or _("(none)"))
					)
				account, cost_center = rule.skonto_account, rule.cost_center or default_cost_center

			key = (account, cost_center)
			rows[key] = flt(rows.get(key, 0.0) + share.amount * sign, 2)

	return [
		{"account": account, "cost_center": cost_center, "amount": amount, "description": _("Skonto")}
		for (account, cost_center), amount in rows.items()
		if amount
	]


def skonto_accounts(company: str, party_type: str) -> dict[str, frappe._dict]:
	"""The configured Skonto accounts by tax account ("" for untaxed)."""
	rows = frappe.get_all(
		"Skonto Account",
		filters={
			"parent": "Open Item Settings",
			"parenttype": "Open Item Settings",
			"company": company,
			"party_type": party_type,
		},
		fields=["tax_account", "skonto_account", "cost_center"],
	)
	return {row.tax_account or "": row for row in rows}


def tax_lines(invoice_doctype: str, invoice: str) -> list[TaxLine]:
	"""The tax table of an invoice, as far as it reached the ledger."""
	is_purchase = invoice_doctype == "Purchase Invoice"
	fields = [
		"account_head",
		"rate",
		"charge_type",
		"item_wise_tax_detail",
		"base_tax_amount_after_discount_amount",
	]
	if is_purchase:
		fields += ["add_deduct_tax", "category"]

	lines = []
	for row in frappe.get_all(
		TAX_TABLE[invoice_doctype],
		filters={"parent": invoice, "parenttype": invoice_doctype},
		fields=fields,
		order_by="idx asc",
	):
		if is_purchase and row.category == "Valuation":
			# Part of the stock value, not of the invoice total.
			continue

		amount = flt(row.base_tax_amount_after_discount_amount)
		if is_purchase and row.add_deduct_tax == "Deduct":
			# Taken off the total (reverse charge, withholding): its own amount
			# is reduced, but it taxes no part of the net a second time.
			lines.append(TaxLine(row.account_head, 0.0, -amount))
			continue

		base = taxed_base(row, amount) if row.charge_type == "On Net Total" else 0.0
		lines.append(TaxLine(row.account_head, base, amount))
	return lines


def taxed_base(row: frappe._dict, amount: float) -> float:
	"""The part of the net total a tax line charged ``amount`` on.

	Read from the rates of the items: with item-wise tax templates the line
	itself has rate 0 and each item brings its own. Scaled to ``amount``, so
	that a discount on the total, which the item details do not show, reduces
	the base like the tax.
	"""
	item_base = item_tax = 0.0
	for detail in json.loads(row.item_wise_tax_detail or "{}").values():
		rate, tax = (detail[0], detail[1]) if isinstance(detail, list) else (detail, 0.0)
		if flt(rate) and flt(tax):
			item_base += flt(tax) * 100 / flt(rate)
			item_tax += flt(tax)

	if item_tax:
		return item_base * amount / item_tax
	return amount * 100 / flt(row.rate) if flt(row.rate) else 0.0


@frappe.whitelist()
def create_dunnings(invoices: str | list[str]) -> dict:
	"""Prepare one draft Dunning per customer, company and currency.

	Built with ERPNext's own mapper, so dunning type, level, fee and interest
	follow the standard. Invoices that are not overdue, or that the mapper
	finds nothing to dun on, are left out and named.
	"""
	frappe.has_permission("Dunning", "create", throw=True)
	names = parse_list(invoices)
	if not names:
		frappe.throw(_("Select the invoices to dun."))

	rows = frappe.get_all(
		"Sales Invoice",
		filters={"name": ("in", names), "docstatus": 1},
		fields=["name", "customer", "company", "currency", "due_date", "outstanding_amount"],
		order_by="posting_date asc, name asc",
	)
	today = getdate(nowdate())
	groups = OrderedDict()
	skipped = sorted(set(names) - {row.name for row in rows})
	for row in rows:
		if flt(row.outstanding_amount) <= 0 or not row.due_date or getdate(row.due_date) >= today:
			skipped.append(row.name)
			continue
		if not can_be_dunned(row.name):
			skipped.append(row.name)
			continue
		# One Dunning has one currency; its amounts are added up in it.
		groups.setdefault((row.customer, row.company, row.currency), []).append(row.name)

	created = []
	for invoice_names in groups.values():
		dunning = None
		for name in invoice_names:
			dunning = map_dunning(name, target_doc=dunning)
		dunning.insert()
		created.append(dunning.name)

	return {"dunnings": created, "skipped": skipped}


def can_be_dunned(invoice: str) -> bool:
	"""Whether ERPNext's mapper finds an overdue payment term on the invoice.

	Tried on a document of its own, so that an invoice it refuses neither
	stops the others nor leaves half a mapping in a shared Dunning.
	"""
	try:
		return bool(map_dunning(invoice).get("overdue_payments"))
	except frappe.ValidationError:
		return False
