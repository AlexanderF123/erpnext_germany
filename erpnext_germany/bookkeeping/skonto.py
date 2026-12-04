# Copyright (c) 2026, ALYF GmbH and contributors
# For license information, please see license.txt

"""How a payment is spread over open items, and how a Skonto is booked.

Two rules the OP-Liste applies before it writes a Payment Entry, kept apart
from it so they can be tested without a bench.

**Allocation.** Without Skonto a payment settles the selected items oldest
first; what is left over stays on the payment as an advance. With Skonto every
selected item is settled in full and the difference is the Skonto, shared out
over the items in proportion to what was open on them.

**Booking a Skonto.** A Skonto reduces an invoice after the fact, so it
reduces everything the invoice booked in the same proportion: the revenue (or
expense) on a Skonto account, and the tax on the tax account the invoice used.
The share of each tax rate goes to its own Skonto account, because the UStVA
reports the reduced base per rate. Nothing here knows a chart of accounts;
which Skonto account belongs to which tax account is configured per company.

No Frappe import: the rules are tested without a bench.
"""

from typing import NamedTuple

CENT = 0.01
ROUNDING_TOLERANCE = 0.005

TAX = "tax"
NET = "net"


class TaxLine(NamedTuple):
	"""One line of an invoice's tax table, in company currency.

	``base`` is the part of the net total the line charged its tax on; zero
	for a line that is not a tax on the net (a fixed charge, a withholding
	deducted from the total), whose amount is then simply reduced in
	proportion on its own account. The base rather than the rate, because
	with item-wise tax templates the line itself carries no rate -- each item
	brings its own.
	"""

	account: str
	base: float
	amount: float


class SkontoShare(NamedTuple):
	"""A part of a Skonto and where it belongs.

	``kind`` is ``TAX`` for a correction of the invoice's tax line, booked on
	``tax_account`` itself, or ``NET`` for the reduced base, booked on the
	Skonto account configured for ``tax_account`` -- ``None`` for the part of
	the invoice that carried no tax.
	"""

	kind: str
	tax_account: str | None
	amount: float


def cents(amount: float) -> float:
	return round(amount + 0.0, 2)


def split_skonto(
	skonto: float, grand_total: float, net_total: float, taxes: list[TaxLine]
) -> list[SkontoShare]:
	"""Spread a Skonto over what the invoice booked, in proportion.

	The shares add up to ``skonto`` to the cent; the rounding difference goes
	to the largest share, where it is relatively smallest.
	"""
	if grand_total <= 0:
		raise ValueError("An invoice without a positive total has nothing to grant a Skonto on.")

	shares = []
	taxed_base = 0.0
	for line in taxes:
		if line.amount:
			shares.append(SkontoShare(TAX, line.account, cents(skonto * line.amount / grand_total)))

		if line.base:
			taxed_base += line.base
			shares.append(SkontoShare(NET, line.account, cents(skonto * line.base / grand_total)))

	untaxed_base = net_total - taxed_base
	if untaxed_base < -CENT:
		raise ValueError("The tax lines add up to more than the net total; the Skonto cannot be split.")

	if untaxed_base > ROUNDING_TOLERANCE:
		shares.append(SkontoShare(NET, None, cents(skonto * untaxed_base / grand_total)))

	return settle_rounding(merge(shares), skonto)


def merge(shares: list[SkontoShare]) -> list[SkontoShare]:
	"""One share per kind and account, in the order they first appeared."""
	merged = {}
	for share in shares:
		key = (share.kind, share.tax_account)
		merged[key] = cents(merged.get(key, 0.0) + share.amount)
	return [SkontoShare(kind, account, amount) for (kind, account), amount in merged.items()]


def settle_rounding(shares: list[SkontoShare], total: float) -> list[SkontoShare]:
	if not shares:
		return shares

	difference = cents(total - sum(share.amount for share in shares))
	if not difference:
		return shares

	largest = max(range(len(shares)), key=lambda index: abs(shares[index].amount))
	shares[largest] = shares[largest]._replace(amount=cents(shares[largest].amount + difference))
	return shares


class Allocation(NamedTuple):
	"""How one payment settles the selected items."""

	allocated: list[float]
	skonto: list[float]
	unallocated: float


def allocate(amount: float, outstanding: list[float], with_skonto: bool) -> Allocation:
	"""Spread ``amount`` over items with the given outstanding amounts.

	The items are expected oldest first; that is the order they are settled
	in without Skonto.
	"""
	if amount <= 0:
		raise ValueError("A payment needs a positive amount.")

	if any(value <= 0 for value in outstanding):
		raise ValueError("Only items with a positive outstanding amount can be settled.")

	total = cents(sum(outstanding))
	if with_skonto:
		if amount >= total:
			raise ValueError("With Skonto the payment has to be less than what is open.")

		skonto = [cents((total - amount) * value / total) for value in outstanding]
		skonto[-1] = cents(skonto[-1] + cents(total - amount) - cents(sum(skonto)))
		return Allocation(list(outstanding), skonto, 0.0)

	allocated = []
	remaining = amount
	for value in outstanding:
		part = cents(min(value, remaining))
		allocated.append(part)
		remaining = cents(remaining - part)

	return Allocation(allocated, [0.0] * len(outstanding), remaining)
