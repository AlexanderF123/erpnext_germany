# Copyright (c) 2026, ALYF GmbH and contributors
# For license information, please see license.txt

"""The shape of a BWA, independent of where the figures come from.

A BWA is not a balance sheet and not a profit and loss statement. It is the
one sheet a German accountant and a bank look at every month, and its form is
older than any software: revenue, minus what it cost to earn, down to a
provisional result, each line traceable to the accounts behind it.

What makes it worth its own module is that the form is not fixed. Every chart
of accounts groups its accounts differently, and a company that reports by
property or by branch wants its own arrangement. So the arrangement is data,
and this module is what reads it: which accounts a line covers, whether the
line adds or subtracts, and how the result lines are made from the lines
above them.

Kept free of Frappe on purpose, so the arithmetic can be checked without a
site behind it -- and it is the arithmetic that a tax advisor will hold us to.
"""

from typing import NamedTuple

from erpnext_germany.bookkeeping.account_ranges import AccountRange

# What a line is made of.
ACCOUNTS = "Accounts"
SUBTOTAL = "Subtotal"
RATIO = "Ratio"
ROW_TYPES = (ACCOUNTS, SUBTOTAL, RATIO)

ADDS = "+"
SUBTRACTS = "-"
SIGNS = (ADDS, SUBTRACTS)


class Row(NamedTuple):
	"""One line of the form, as it was configured.

	``sign`` says which way is up for this line. On an account line it decides
	whether the figure is read as revenue or as cost; on a result line it
	decides whether the running total is printed as it stands or the other way
	round -- which is how a BWA can print a cost total as a positive figure
	and still subtract it from the result below.
	"""

	number: int
	label: str
	row_type: str
	sign: int
	ranges: tuple[AccountRange, ...] = ()
	from_row: int = 0
	to_row: int = 0
	reference_row: int = 0


def evaluate(rows: list[Row], amounts: dict[int, float]) -> dict[int, float | None]:
	"""Work the form out, top to bottom.

	Result lines add up the account lines above them rather than the result
	lines, so that a running total never counts the same figure twice: in a
	BWA every result line is a further step down the same column, not a sum
	of the steps before it.

	A ratio has no value where its reference is nil. That is left as None
	instead of nought, because a percentage of nothing is not nothing.
	"""
	check_references(rows)
	values: dict[int, float | None] = {}

	for row in rows:
		if row.row_type == ACCOUNTS:
			values[row.number] = amounts.get(row.number, 0.0)
		elif row.row_type == SUBTOTAL:
			values[row.number] = row.sign * span_total(rows, values, row)
		elif row.row_type == RATIO:
			values[row.number] = ratio(
				row.sign * span_total(rows, values, row), values.get(row.reference_row)
			)
		else:
			raise ValueError(f"Unknown row type {row.row_type!r} in row {row.number}")

	return values


def check_references(rows: list[Row]):
	"""Refuse a form that points at a line which is not there.

	Checked before anything is worked out: a BWA that quietly treats a
	missing line as nought is worse than one that says it is broken.
	"""
	numbers = {row.number for row in rows}
	for row in rows:
		if row.row_type == RATIO and row.reference_row not in numbers:
			raise ValueError(f"Row {row.number} refers to row {row.reference_row}, which does not exist")


def span_total(rows: list[Row], values: dict[int, float | None], row: Row) -> float:
	total = 0.0
	for other in rows:
		if other.row_type != ACCOUNTS or not (row.from_row <= other.number <= row.to_row):
			continue

		total += other.sign * (values.get(other.number) or 0.0)

	return total


def ratio(amount: float, reference: float | None) -> float | None:
	if not reference:
		return None

	return 100.0 * amount / reference


def deviation(current: float | None, previous: float | None) -> float | None:
	"""How far this month is from the same month last year, in percent.

	Undefined where last year was nil: everything is infinitely more than
	nothing, which is not a figure anyone can act on.
	"""
	if not previous:
		return None

	return 100.0 * ((current or 0.0) - previous) / abs(previous)
