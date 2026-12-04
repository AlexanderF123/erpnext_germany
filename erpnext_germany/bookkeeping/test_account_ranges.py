# Copyright (c) 2026, ALYF GmbH and contributors
# For license information, please see license.txt

from erpnext_germany.bookkeeping.account_ranges import AccountRange, first_overlap, parse_ranges


def test_ranges_that_share_an_end_overlap():
	assert AccountRange(100, 199).overlaps(AccountRange(199, 299))


def test_adjacent_ranges_do_not_overlap():
	assert not AccountRange(100, 199).overlaps(AccountRange(200, 299))


def test_a_range_inside_another_overlaps():
	assert AccountRange(100, 199).overlaps(AccountRange(150, 150))


def test_lines_without_shared_accounts_have_no_overlap():
	lines = {"81": parse_ranges("100-199"), "86": parse_ranges("200-299\n400"), "66": parse_ranges("")}

	assert first_overlap(lines) is None


def test_the_overlap_names_both_lines_and_both_ranges():
	lines = {"81": parse_ranges("100-199"), "86": parse_ranges("400\n150")}

	assert first_overlap(lines) == ("81", "86", AccountRange(100, 199), AccountRange(150, 150))


def test_ranges_within_one_line_may_overlap():
	# Written twice by mistake, the account is still counted once.
	assert first_overlap({"81": parse_ranges("100-199\n150")}) is None
