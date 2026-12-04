# Copyright (c) 2026, ALYF GmbH and contributors
# For license information, please see license.txt

import pytest

from erpnext_germany.bookkeeping.account_ranges import AccountRange
from erpnext_germany.bookkeeping.ustva import (
	BASE,
	TAX,
	Line,
	Row,
	base_in_euros,
	line_of,
	payable,
	tax_on,
)

REVENUE_19 = Row("81", "Umsätze 19 %", BASE, 1, 19.0, (AccountRange(440000, 440099),))
REVENUE_7 = Row("86", "Umsätze 7 %", BASE, 1, 7.0, (AccountRange(430000, 430099),))
TAX_FREE = Row("48", "Steuerfreie Umsätze ohne Vorsteuerabzug", BASE, 1)
INPUT_TAX = Row("66", "Vorsteuer", TAX, -1)
ACQUISITION = Row("89", "Innergemeinschaftliche Erwerbe 19 %", BASE, -1, 19.0)
ACQUISITION_INPUT_TAX = Row("61", "Vorsteuer aus innergemeinschaftlichem Erwerb", TAX, -1)


# --- the form's own rounding -------------------------------------------------


def test_a_base_is_declared_in_whole_euros():
	assert base_in_euros(1234.99) == 1234


def test_a_negative_base_loses_its_cents_towards_nought():
	assert base_in_euros(-1234.99) == -1234


def test_a_base_survives_binary_fractions():
	# 0.1 + 0.2 is not 0.3 in binary; the base must not lose a euro over it.
	assert base_in_euros(100.1 + 0.2 + 899.7) == 1000


def test_the_tax_is_computed_from_the_whole_euro_base():
	assert tax_on(1234, 19.0) == 234.46


def test_the_tax_is_rounded_half_up_to_the_cent():
	# 50 euros at 0.01 % is exactly half a cent, which goes up.
	assert tax_on(50, 0.01) == 0.01
	# 3 euros at 7 % is 0.21 exactly and stays.
	assert tax_on(3, 7.0) == 0.21


# --- one Kennzahl ------------------------------------------------------------


def test_revenue_reads_credit_minus_debit_and_carries_its_tax():
	line = line_of(REVENUE_19, debit=100.0, credit=1334.99)

	assert line == Line(base=1234, tax=234.46)


def test_a_base_without_a_rate_has_no_tax_column():
	line = line_of(TAX_FREE, debit=0.0, credit=500.50)

	assert line == Line(base=500, tax=None)


def test_input_tax_reads_debit_minus_credit_to_the_cent():
	line = line_of(INPUT_TAX, debit=190.456, credit=0.0)

	assert line == Line(base=None, tax=190.46)


def test_an_acquisition_base_reads_the_debit_of_the_purchase():
	line = line_of(ACQUISITION, debit=1000.0, credit=0.0)

	assert line == Line(base=1000, tax=190.0)


def test_an_unknown_row_type_is_refused():
	with pytest.raises(ValueError):
		line_of(Row("99", "?", "Ratio", 1), debit=0.0, credit=0.0)


# --- Kennzahl 83 -------------------------------------------------------------


def evaluate(rows, movements):
	return {row.code: line_of(row, *movements.get(row.code, (0.0, 0.0))) for row in rows}


def test_the_advance_payment_is_output_tax_less_input_tax():
	rows = [REVENUE_19, REVENUE_7, INPUT_TAX]
	lines = evaluate(rows, {"81": (0.0, 10000.0), "86": (0.0, 1000.0), "66": (500.0, 0.0)})

	# 1900.00 + 70.00 - 500.00
	assert payable(rows, lines) == 1470.0


def test_more_input_tax_than_output_tax_is_a_refund():
	rows = [REVENUE_19, INPUT_TAX]
	lines = evaluate(rows, {"81": (0.0, 1000.0), "66": (500.0, 0.0)})

	assert payable(rows, lines) == -310.0


def test_an_acquisition_with_full_deduction_owes_nothing():
	rows = [ACQUISITION, ACQUISITION_INPUT_TAX]
	lines = evaluate(rows, {"89": (1000.0, 0.0), "61": (190.0, 0.0)})

	assert payable(rows, lines) == 0.0


def test_a_tax_free_turnover_does_not_change_the_payment():
	rows = [REVENUE_19, TAX_FREE]
	lines = evaluate(rows, {"81": (0.0, 100.0), "48": (0.0, 99999.0)})

	assert payable(rows, lines) == 19.0


def test_output_tax_entered_as_booked_is_owed():
	other_rate = Row("36", "Steuer zu anderen Steuersätzen", TAX, 1)
	lines = evaluate([other_rate], {"36": (0.0, 12.34)})

	assert payable([other_rate], lines) == 12.34


def test_a_reversal_of_input_tax_increases_the_payment():
	rows = [INPUT_TAX]
	lines = evaluate(rows, {"66": (0.0, 50.0)})

	assert lines["66"].tax == -50.0
	assert payable(rows, lines) == 50.0
