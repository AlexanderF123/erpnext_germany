# Copyright (c) 2026, ALYF GmbH and contributors
# For license information, please see license.txt

"""The Umsatzsteuer-Voranmeldung, independent of where the figures come from.

The return is a list of Kennzahlen. Most of them are a Bemessungsgrundlage --
the net turnover at one rate -- from which the form itself works out the tax;
the rest are tax amounts that are entered as booked, above all the deductible
input tax. What is left after the one is set against the other is Kennzahl 83,
the advance payment or the refund.

Which accounts feed which Kennzahl depends on the chart of accounts, so, as
with the BWA, the arrangement is data (a UStVA Schema) and this module is what
reads it. Account ranges are those of ``account_ranges``, as on a BWA.

The figures follow the rules of the form rather than the ledger:

* A Bemessungsgrundlage is declared in whole euros, the cents dropped. The tax
  on it is computed from that whole-euro figure, as the tax office's own
  program does, so the tax printed here is the tax the office will compute.
* A tax amount is declared to the cent, as booked.

Kept free of Frappe on purpose, so the arithmetic can be checked without a
site behind it -- this is a tax return, and the arithmetic is what the tax
office will hold the company to.
"""

from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal
from typing import NamedTuple

from erpnext_germany.bookkeeping.account_ranges import AccountRange, row_amount

# What a Kennzahl holds.
BASE = "Tax Base"
TAX = "Tax Amount"
ROW_TYPES = (BASE, TAX)

# The Kennzahl of the result: the advance payment, or a refund when negative.
PAYABLE_CODE = "83"

CENT = Decimal("0.01")
EURO = Decimal("1")


class Row(NamedTuple):
	"""One Kennzahl of the return, as it was configured.

	``sign`` says which way is up, exactly as on a BWA line: ``+`` reads credit
	minus debit (turnover, output tax), ``-`` reads debit minus credit (input
	tax, the base of an intra-community acquisition). ``rate`` is only read on
	a base: it is the rate the form computes the tax at, and nought for a
	turnover that is declared without tax, such as a tax-free delivery.
	"""

	code: str
	label: str
	row_type: str
	sign: int
	rate: float = 0.0
	ranges: tuple[AccountRange, ...] = ()


class Line(NamedTuple):
	"""What one Kennzahl declares.

	``base`` is None on a tax amount and ``tax`` is None on a base without a
	rate, because those columns are empty on the form, not nought.
	"""

	base: int | None
	tax: float | None


def base_in_euros(amount: float) -> int:
	"""A Bemessungsgrundlage as the form takes it: whole euros, cents dropped.

	Dropped towards nought, so a credit note that turns a base negative loses
	its cents the same way a sale does.
	"""
	return int(Decimal(str(amount)).quantize(EURO, rounding=ROUND_DOWN))


def tax_on(base: int, rate: float) -> float:
	"""The tax the form computes on a whole-euro base, rounded to the cent."""
	return float((Decimal(base) * Decimal(str(rate)) / 100).quantize(CENT, rounding=ROUND_HALF_UP))


def in_cents(amount: float) -> float:
	return float(Decimal(str(amount)).quantize(CENT, rounding=ROUND_HALF_UP))


def line_of(row: Row, debit: float, credit: float) -> Line:
	"""What one Kennzahl declares, from the debit and credit of its accounts."""
	amount = row_amount(row.sign, debit, credit)

	if row.row_type == BASE:
		base = base_in_euros(amount)
		return Line(base=base, tax=tax_on(base, row.rate) if row.rate else None)

	if row.row_type == TAX:
		return Line(base=None, tax=in_cents(amount))

	raise ValueError(f"Unknown row type {row.row_type!r} for Kennzahl {row.code}")


def payable(rows: list[Row], lines: dict[str, Line]) -> float:
	"""Kennzahl 83: the tax owed for the period, or the refund when negative.

	The tax the form computes on a base is always owed. A tax amount counts in
	the direction its line reads: output tax (``+``) is owed, input tax
	(``-``) is deducted. That is the same as reading every tax line as credit
	minus debit, which is what a tax account's balance means.
	"""
	total = Decimal(0)
	for row in rows:
		tax = lines[row.code].tax
		if tax is None:
			continue

		total += Decimal(str(tax)) * (1 if row.row_type == BASE else row.sign)

	return float(total.quantize(CENT, rounding=ROUND_HALF_UP))
