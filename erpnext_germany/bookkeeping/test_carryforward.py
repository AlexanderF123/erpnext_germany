# Copyright (c) 2026, ALYF GmbH and contributors
# For license information, please see license.txt

from erpnext_germany.bookkeeping.carryforward import (
	NO_CLOSING_VOUCHER,
	OK,
	OPENING_POSTED,
	PARTY_DIFFERENCE,
	RESULT_NOT_CLOSED,
	UNALLOCATED,
	AccountCarryForward,
	PartyBalance,
	result_status,
)

# --- balance sheet accounts --------------------------------------------------


def test_an_account_carries_its_closing_balance_into_the_new_year():
	account = AccountCarryForward(closing=1200.0, opening_postings=0.0)
	assert account.opening == 1200.0
	assert account.status == OK


def test_an_opening_entry_on_top_doubles_the_balance():
	account = AccountCarryForward(closing=1200.0, opening_postings=1200.0)
	assert account.opening == 2400.0
	assert account.status == OPENING_POSTED


def test_a_rounding_cent_of_opening_is_no_finding():
	assert AccountCarryForward(closing=500.0, opening_postings=0.001).status == OK


def test_a_negative_opening_entry_is_reported_too():
	assert AccountCarryForward(closing=-300.0, opening_postings=-300.0).status == OPENING_POSTED


# --- the result of the year --------------------------------------------------


def test_a_closed_year_is_ok():
	assert result_status(0.0, has_closing_voucher=True) == OK


def test_a_result_left_in_the_income_accounts_is_reported():
	assert result_status(-15000.0, has_closing_voucher=False) == RESULT_NOT_CLOSED


def test_a_result_left_over_despite_a_voucher_is_reported():
	# Something was booked into the year after it was closed.
	assert result_status(250.0, has_closing_voucher=True) == RESULT_NOT_CLOSED


def test_a_year_without_result_still_needs_its_voucher():
	assert result_status(0.0, has_closing_voucher=False) == NO_CLOSING_VOUCHER


# --- debtors and creditors ---------------------------------------------------


def test_a_party_whose_ledger_matches_its_open_items_is_ok():
	assert PartyBalance(ledger=850.0, open_debits=850.0, open_credits=0.0).status == OK


def test_ledger_and_open_items_apart_is_a_difference():
	party = PartyBalance(ledger=0.0, open_debits=850.0, open_credits=0.0)
	assert party.difference == -850.0
	assert party.status == PARTY_DIFFERENCE


def test_an_unallocated_payment_next_to_an_open_invoice_is_reported():
	# Balance zero, but an invoice and the payment for it both still open.
	assert PartyBalance(ledger=0.0, open_debits=850.0, open_credits=-850.0).status == UNALLOCATED


def test_a_plain_advance_is_not_unallocated():
	assert PartyBalance(ledger=-200.0, open_debits=0.0, open_credits=-200.0).status == OK


def test_a_rounding_cent_is_no_difference():
	assert PartyBalance(ledger=850.004, open_debits=850.0, open_credits=0.0).status == OK
