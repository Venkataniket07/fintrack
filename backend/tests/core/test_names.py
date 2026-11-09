"""Name matching for people, shops and banks: how close two names are. All names are invented."""

import pytest

from app.names import fit, how, normalise


@pytest.mark.parametrize("raw, want", [
    ("Ravi Kumar", "ravi kumar"),
    ("  RAVI   KUMAR ", "ravi kumar"),
    ("R. Kumar", "r kumar"),
    ("R.K. Sharma", "r k sharma"),
    ("Mr Ravi Kumar", "ravi kumar"),
    ("MR. RAVI KUMAR", "ravi kumar"),
    ("Smt. Asha Rao", "asha rao"),
    ("Shri Dev Nair", "dev nair"),
    ("Dr Meena Iyer", "meena iyer"),
    ("Ravi Kumar Mr", "ravi kumar"),
    ("Ravi-Kumar", "ravi kumar"),
    ("", ""),
    ("Mr", ""),
])
def test_normalise(raw: str, want: str) -> None:
    assert normalise(raw) == want


def test_a_title_inside_a_name_is_kept() -> None:
    assert normalise("Ravi Dr Kumar") == "ravi dr kumar"


@pytest.mark.parametrize("a, b", [
    ("Ravi Kumar", "ravi kumar"),
    ("Ravi Kumar", "Mr. Ravi  Kumar"),
    ("R. Kumar", "R Kumar"),
    ("Smt Asha Rao", "ASHA RAO"),
])
def test_level_1_is_the_same_name_after_normalising(a: str, b: str) -> None:
    assert fit(a, b) == 1
    assert fit(b, a) == 1


@pytest.mark.parametrize("a, b", [
    ("Kumar Ravi", "Ravi Kumar"),
    ("Rao Asha Devi", "Asha Devi Rao"),
    ("R Kumar", "Ravi Kumar"),
    ("Kumar R", "Ravi Kumar"),
    ("R K Sharma", "Ravi Kumar Sharma"),
    ("Ravi K", "Ravi Kumar"),
    ("A Rao", "Asha Rao"),
    ("Ravi Kumer", "Ravi Kumar"),
    ("Ravi Kumarr", "Ravi Kumar"),
    ("Ravi Kumr", "Ravi Kumar"),
    ("Ravi Kumra", "Ravi Kumar"),
])
def test_level_2_is_another_order_fitting_initials_or_one_typo(a: str, b: str) -> None:
    assert fit(a, b) == 2
    assert fit(b, a) == 2


@pytest.mark.parametrize("a, b", [
    ("Ravi Kumar", "Ravi Sharma"),
    ("Ravi Kumar", "Ravi"),
    ("Asha Rao", "Asha Devi Nair"),
    ("Ravi Kumar", "Ravi Kumar Sharma"),
])
def test_level_3_is_only_the_first_name_shared(a: str, b: str) -> None:
    assert fit(a, b) == 3
    assert fit(b, a) == 3


def test_a_shared_initial_is_not_a_shared_first_name() -> None:
    assert fit("R Kumar", "R Sharma") is None


@pytest.mark.parametrize("a, b", [
    ("Ravi Kumar", "Asha Rao"),
    ("Ravi Kumar", "Rahul Kumar"),
    ("R Kumar", "Asha Kumar"),
    ("S Kumar", "Ravi Kumar"),
    ("Ravi Kumar", "Kumar Sharma"),
    ("R K", "Ravi Kumar"),
    ("", "Ravi Kumar"),
    ("", ""),
    ("Mr", "Mrs"),
])
def test_names_that_do_not_fit_have_no_level(a: str, b: str) -> None:
    assert fit(a, b) is None


def test_one_typo_needs_six_letters() -> None:
    assert fit("Ravina", "Ravine") == 2  # 6 letters
    assert fit("Ravin", "Ravan") is None  # 5 letters
    assert fit("Amit Rao", "Amit Roa") == 2  # spaces do not count


def test_two_typos_are_not_a_fit() -> None:
    assert fit("Ravi Kumar", "Rovi Kumer") is None


def test_one_typo_in_a_short_name_is_not_a_fit() -> None:
    assert fit("Ravi", "Ravo") is None
    assert fit("Asha", "Asa") is None


def test_an_initial_must_match_the_letter_of_the_word_it_stands_for() -> None:
    assert fit("R Kumar", "Ravi Kumar") == 2
    assert fit("S Kumar", "Ravi Kumar") is None


def test_an_initial_stands_for_one_word_only() -> None:
    assert fit("R R Kumar", "Ravi Kumar") is None
    assert fit("R R Kumar", "Ravi Raj Kumar") == 2


def test_the_same_name_is_level_1_even_when_it_is_only_initials() -> None:
    assert fit("R K", "R K") == 1


def test_a_lone_initial_does_not_fit_a_name() -> None:
    assert fit("R", "Ravi Kumar") is None


@pytest.mark.parametrize("a, b, want", [
    ("Ravi Kumar", "ravi  kumar", "same"),
    ("Ravi Kumar", "Kumar Ravi", "reordered"),
    ("Ravi Kumar", "R Kumar", "initials"),
    ("Ravina Shah", "Ravina Shha", "typo"),
    ("Ravi Kumar", "Ravi Sharma", "first"),
    ("Ravi Kumar", "Meena Iyer", None),
    ("", "Ravi Kumar", None),
])
def test_how_two_names_fit_says_which_rule_made_them_close(a: str, b: str, want: str | None) -> None:
    assert how(a, b) == want
