# Copyright (c) 2026, ALYF GmbH and contributors
# For license information, please see license.txt

import pytest

from erpnext_germany.bookkeeping.skonto import (
	NET,
	TAX,
	Allocation,
	SkontoShare,
	TaxLine,
	allocate,
	split_skonto,
)

VAT_19 = "VAT 19 - EX"
VAT_7 = "VAT 7 - EX"


# --- splitting a Skonto ------------------------------------------------------


def test_a_skonto_on_a_19_percent_invoice_reduces_base_and_tax():
	shares = split_skonto(23.80, 1190.0, 1000.0, [TaxLine(VAT_19, 1000.0, 190.0)])
	assert shares == [SkontoShare(TAX, VAT_19, 3.80), SkontoShare(NET, VAT_19, 20.0)]


def test_a_tax_free_invoice_has_only_a_net_share():
	assert split_skonto(10.0, 500.0, 500.0, []) == [SkontoShare(NET, None, 10.0)]


def test_each_rate_gets_its_own_share():
	shares = split_skonto(
		31.40,
		1570.0,
		1400.0,
		[TaxLine(VAT_19, 500.0, 95.0), TaxLine(VAT_7, 900.0, 63.0), TaxLine("x", 0, 12.0)],
	)
	by_key = {(share.kind, share.tax_account): share.amount for share in shares}
	assert by_key[(NET, VAT_19)] == 10.0  # 2 % of 500
	assert by_key[(TAX, VAT_19)] == 1.90
	assert by_key[(NET, VAT_7)] == 18.0  # 2 % of 900
	assert by_key[(TAX, VAT_7)] == 1.26
	assert by_key[(TAX, "x")] == 0.24  # a fixed charge, reduced in proportion
	assert round(sum(by_key.values()), 2) == 31.40


def test_a_mixed_invoice_puts_the_untaxed_part_on_its_own_share():
	shares = split_skonto(16.0, 800.0, 780.0, [TaxLine(VAT_19, 100.0, 19.0)])
	by_key = {(share.kind, share.tax_account): share.amount for share in shares}
	assert by_key == {(TAX, VAT_19): 0.38, (NET, VAT_19): 2.0, (NET, None): 13.62}


def test_the_shares_add_up_to_the_cent():
	shares = split_skonto(10.0, 333.33, 280.11, [TaxLine(VAT_19, 280.11, 53.22)])
	assert round(sum(share.amount for share in shares), 2) == 10.0


def test_taxes_above_the_net_total_are_refused():
	with pytest.raises(ValueError):
		split_skonto(10.0, 1190.0, 500.0, [TaxLine(VAT_19, 1000.0, 190.0)])


def test_a_deducted_line_reduces_only_its_own_amount():
	# Reverse charge: the tax is added and deducted again, the total is the net.
	shares = split_skonto(
		20.0, 1000.0, 1000.0, [TaxLine("RC input", 1000.0, 190.0), TaxLine("RC output", 0.0, -190.0)]
	)
	by_key = {(share.kind, share.tax_account): share.amount for share in shares}
	assert by_key == {(TAX, "RC input"): 3.80, (NET, "RC input"): 20.0, (TAX, "RC output"): -3.80}


def test_an_invoice_without_total_is_refused():
	with pytest.raises(ValueError):
		split_skonto(1.0, 0.0, 0.0, [])


# --- spreading a payment -----------------------------------------------------


def test_a_payment_settles_the_oldest_item_first():
	assert allocate(150.0, [100.0, 100.0], with_skonto=False) == Allocation([100.0, 50.0], [0.0, 0.0], 0.0)


def test_what_is_left_over_stays_on_the_payment():
	assert allocate(250.0, [100.0, 100.0], with_skonto=False) == Allocation([100.0, 100.0], [0.0, 0.0], 50.0)


def test_with_skonto_every_item_is_settled_in_full():
	result = allocate(196.0, [100.0, 100.0], with_skonto=True)
	assert result.allocated == [100.0, 100.0]
	assert result.skonto == [2.0, 2.0]
	assert result.unallocated == 0.0


def test_the_skonto_adds_up_to_the_difference():
	result = allocate(99.0, [33.33, 33.33, 33.34], with_skonto=True)
	assert round(sum(result.skonto), 2) == 1.0


def test_a_skonto_needs_a_payment_below_what_is_open():
	with pytest.raises(ValueError):
		allocate(200.0, [100.0, 100.0], with_skonto=True)


def test_a_payment_needs_an_amount():
	with pytest.raises(ValueError):
		allocate(0.0, [100.0], with_skonto=False)


def test_a_credit_cannot_be_settled_like_an_invoice():
	with pytest.raises(ValueError):
		allocate(100.0, [100.0, -20.0], with_skonto=False)
