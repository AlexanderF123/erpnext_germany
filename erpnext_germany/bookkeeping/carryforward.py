# Copyright (c) 2026, ALYF GmbH and contributors
# For license information, please see license.txt

"""What has to hold when a fiscal year is closed and the next one opens.

ERPNext carries a balance sheet account forward by itself: its balance is the
sum of everything ever booked to it, so the opening of the new year *is* the
closing of the old one. There is no carry-forward posting to make, and making
one -- an opening journal entry per account or per open item, as German
desktop bookkeeping does it -- would count every balance twice.

What does have to be done, and checked, is narrower:

- The result of the year has to be closed into equity by a Period Closing
  Voucher. Until then the income and expense accounts still hold it.
- Nothing may be booked as an opening entry in the new year on top of what is
  carried forward anyway. ERPNext's own reports count such an entry into the
  opening balance of the new year; it doubles the balance it repeats.
- The balance of a debtor or creditor in the ledger has to equal what is open
  on their invoices. If the two disagree, the open item list a dunning run
  reads from tells a different story than the balance sheet.
- A payment that was never allocated to the invoice it settles carries both
  forward as open: the invoice as owed, the payment as a credit. The balance
  is right, the open item list is not, and the tenant is dunned for money
  they paid.

No Frappe import: the rules are tested without a bench.
"""

from typing import NamedTuple

# Amounts below this count as zero.
ROUNDING_TOLERANCE = 0.005

# Root types whose balance is carried into the next year.
BALANCE_SHEET = ("Asset", "Liability", "Equity")
# Root types whose balance is closed into equity at the end of the year.
PROFIT_AND_LOSS = ("Income", "Expense")

OK = "ok"
OPENING_POSTED = "opening_posted"
RESULT_NOT_CLOSED = "result_not_closed"
NO_CLOSING_VOUCHER = "no_closing_voucher"
PARTY_DIFFERENCE = "party_difference"
UNALLOCATED = "unallocated"
NO_PARTY = "no_party"


def is_zero(amount: float) -> bool:
	return abs(amount) < ROUNDING_TOLERANCE


class AccountCarryForward(NamedTuple):
	"""One balance sheet account across the turn of the year."""

	closing: float
	opening_postings: float

	@property
	def opening(self) -> float:
		"""The opening balance ERPNext's own reports will show for the new year."""
		return self.closing + self.opening_postings

	@property
	def status(self) -> str:
		return OK if is_zero(self.opening_postings) else OPENING_POSTED


def result_status(remaining_result: float, has_closing_voucher: bool) -> str:
	"""Whether the result of the year has been closed into equity.

	``remaining_result`` is what the income and expense accounts still hold at
	the end of the year, closing voucher included. A year that made exactly
	nothing still needs its voucher -- otherwise the next close does not know
	where to start -- so a missing voucher is reported on its own.
	"""
	if not is_zero(remaining_result):
		return RESULT_NOT_CLOSED

	if not has_closing_voucher:
		return NO_CLOSING_VOUCHER

	return OK


class PartyBalance(NamedTuple):
	"""A debtor or creditor on one account: ledger against open items.

	``open_debits`` is the sum of their open items that are owed (positive),
	``open_credits`` the sum of those that are credits not yet set against
	anything (negative) -- both in the direction of the account, as the
	Payment Ledger keeps them.
	"""

	ledger: float
	open_debits: float
	open_credits: float

	@property
	def open_items(self) -> float:
		return self.open_debits + self.open_credits

	@property
	def difference(self) -> float:
		return self.ledger - self.open_items

	@property
	def status(self) -> str:
		if not is_zero(self.difference):
			return PARTY_DIFFERENCE

		if not is_zero(self.open_debits) and not is_zero(self.open_credits):
			return UNALLOCATED

		return OK
