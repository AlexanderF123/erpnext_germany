# Copyright (c) 2026, ALYF GmbH and contributors
# For license information, please see license.txt

from erpnext_germany.bookkeeping.income_account_check import (
	DISABLED,
	FOREIGN_COMPANY,
	MISSING,
	NO_NUMBER,
	NOT_INCOME,
	NOT_ITEM_DEFAULT,
	UNKNOWN,
	AccountInfo,
	check_account,
	check_income_line,
	resolve_item_default,
)

COMPANY = "Example GmbH"
OTHER = "Other Example GmbH"
REVENUE = AccountInfo("8400 - Revenue - EX", COMPANY, "Income", False, "8400")
INTEREST = AccountInfo("2100 - Interest - EX", COMPANY, "Expense", False, "2100")


def line(account=REVENUE, amount=100.0, default=REVENUE.name, name=None):
	return check_income_line(name or (account and account.name), account, COMPANY, amount, default)


# --- any account -------------------------------------------------------------


def test_a_clean_line_has_no_findings():
	assert line() == []


def test_a_line_without_account_is_reported():
	assert check_account(None, None, COMPANY) == [MISSING]


def test_a_name_that_points_nowhere_is_told_apart_from_no_name():
	assert check_account("9999 - Gone - EX", None, COMPANY) == [UNKNOWN]


def test_an_account_of_another_company_is_reported():
	foreign = REVENUE._replace(company=OTHER)
	assert FOREIGN_COMPANY in line(foreign, default=foreign.name)


def test_a_disabled_account_is_reported():
	assert DISABLED in line(REVENUE._replace(disabled=True))


def test_an_account_without_number_is_reported():
	assert NO_NUMBER in line(REVENUE._replace(account_number=" "))
	assert NO_NUMBER in line(REVENUE._replace(account_number=None))


def test_all_findings_of_one_account_are_listed_together():
	broken = REVENUE._replace(company=OTHER, disabled=True, account_number="")
	assert check_account(broken.name, broken, COMPANY) == [FOREIGN_COMPANY, DISABLED, NO_NUMBER]


# --- revenue -----------------------------------------------------------------


def test_a_positive_amount_outside_income_is_reported():
	assert line(INTEREST, default=INTEREST.name) == [NOT_INCOME]


def test_a_negative_amount_on_an_expense_account_is_not_revenue():
	# Interest paid out to the customer: an expense, credited on the invoice.
	assert line(INTEREST, amount=-2.0, default=INTEREST.name) == []


def test_a_rounding_cent_is_not_revenue():
	assert line(INTEREST, amount=0.004, default=INTEREST.name) == []


def test_a_deviation_from_the_item_default_is_reported():
	assert line(default="8300 - Revenue 7 - EX") == [NOT_ITEM_DEFAULT]


def test_without_any_default_there_is_nothing_to_deviate_from():
	assert line(default=None) == []


def test_an_unknown_account_is_not_judged_further():
	assert check_income_line("9999 - Gone - EX", None, COMPANY, 100.0, "8400 - Revenue - EX") == [UNKNOWN]


# --- the item default, in ERPNext's order ------------------------------------


def test_the_item_comes_first():
	assert resolve_item_default("item", "group", "brand", "company") == "item"


def test_then_the_item_group():
	assert resolve_item_default(None, "group", "brand", "company") == "group"


def test_then_the_brand():
	assert resolve_item_default("", None, "brand", "company") == "brand"


def test_then_the_company():
	assert resolve_item_default(None, None, None, "company") == "company"


def test_nothing_set_anywhere():
	assert resolve_item_default(None, None, None, None) is None
