# Copyright (c) 2026, ALYF GmbH and contributors
# For license information, please see license.txt

"""Account ranges: how an evaluation says which accounts a line covers.

Shared by every evaluation that is configured as data -- the BWA, the
Umsatzsteuer-Voranmeldung -- so that a range is written, read and checked the
same way wherever it appears. A range is written the way a chart of accounts
is talked about (``4100-4199``), so whoever maintains a form can check it
against the SKR by reading.

Kept free of Frappe on purpose, like the evaluations that use it.
"""

from itertools import combinations
from typing import NamedTuple

RANGE_SEPARATOR = "-"


class AccountRange(NamedTuple):
	"""A span of account numbers, both ends included."""

	start: int
	end: int

	def covers(self, account_number: str | int | None) -> bool:
		number = as_number(account_number)
		return number is not None and self.start <= number <= self.end

	def overlaps(self, other: "AccountRange") -> bool:
		return self.start <= other.end and other.start <= self.end


def as_number(account_number: str | int | None) -> int | None:
	"""An account number as the integer a range is compared against.

	Accounts without a numeric number -- ERPNext allows those -- belong to no
	range, rather than to the first one that happens to start at zero.
	"""
	if account_number is None or account_number == "":
		return None

	text = str(account_number).strip()
	return int(text) if text.isdigit() else None


def parse_ranges(text: str | None) -> tuple[AccountRange, ...]:
	"""Read the account ranges of a line.

	One range per line, either a span like ``4100-4199`` or a single account
	like ``4210``. Lines starting with ``#`` are notes.
	"""
	ranges = []
	for line in (text or "").splitlines():
		entry = line.strip()
		if not entry or entry.startswith("#"):
			continue

		ranges.append(parse_range(entry))

	return tuple(ranges)


def parse_range(entry: str) -> AccountRange:
	start, separator, end = entry.partition(RANGE_SEPARATOR)
	first = as_number(start)
	last = as_number(end) if separator else first

	if first is None or last is None:
		raise ValueError(f"{entry!r} is not an account number or a range of account numbers")

	if last < first:
		raise ValueError(f"{entry!r} ends before it starts")

	return AccountRange(first, last)


def covered_by(account_number: str | int | None, ranges: tuple[AccountRange, ...]) -> bool:
	return any(one.covers(account_number) for one in ranges)


def first_overlap(
	ranges_by_key: dict[str, tuple[AccountRange, ...]],
) -> tuple[str, str, AccountRange, AccountRange] | None:
	"""Two keys whose ranges share an account number, or None.

	Checked on the numbers rather than on the accounts that exist today, so a
	form that would count an account twice is refused before the account is
	created, not on the day it is first booked to.
	"""
	for (key, ranges), (other_key, other_ranges) in combinations(ranges_by_key.items(), 2):
		for one in ranges:
			for other in other_ranges:
				if one.overlaps(other):
					return key, other_key, one, other

	return None


def row_amount(sign: int, debit: float, credit: float) -> float:
	"""What a line prints, positive in its own direction.

	``+`` reads credit minus debit (revenue, output tax), ``-`` reads debit
	minus credit (cost, input tax). So the direction follows from what the line
	means on its form, not from the root type of the accounts underneath it --
	which also means a form can put an account wherever its author needs it.
	"""
	return (credit - debit) if sign > 0 else (debit - credit)
