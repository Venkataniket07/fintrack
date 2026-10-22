from app.categorize import categorize, extract_merchant


def test_whole_word_match():
    assert categorize("LIVING EXPENSES", "", 100, 0) == "Uncategorized"  # 'vi' must not match inside words
    assert categorize("PIPED GAS BILL", "", 100, 0) == "Bills & Utilities"
    assert categorize("UPI-SWIGGY-ORDER", "Swiggy", 100, 0) == "Food & Dining"


def test_user_rule_wins_and_is_whole_word():
    assert categorize("UPI-SWIGGY-ORDER", "Swiggy", 100, 0, [("swiggy", "Treats")]) == "Treats"
    assert categorize("UPI-SWIGGYX", "", 100, 0, [("swiggy", "Treats")]) == "Uncategorized"


def test_income_rules():
    assert categorize("NEFT CR-ACME-SALARY JUN", "", 0, 5000) == "Salary"
    assert categorize("INT.PD:01-04-2026", "", 0, 10) == "Interest"
    assert categorize("UPI-FRIEND-GIFT", "", 0, 500) == "Other Income"


def test_extract_merchant():
    assert extract_merchant("UPI-SWIGGY-SWIGGY@YBL-YESB0YBLUPI-428157026989-ORDER") == "Swiggy"
    assert extract_merchant("ACH D- BAJAJ FINANCE LTD-EMI 001") == "Bajaj Finance Ltd"
    assert extract_merchant("IMPS-428200000001-TEST USER ONE-INDB-XXXXXXX1234-SELF TRANSFER") == "Test User One"
    assert extract_merchant("ATM WDL TEST BRANCH 000321") == "ATM Cash"
    assert extract_merchant("ATW-000123-TEST BRANCH ATM CASH WITHDRAWAL") == "Atw Test Branch"  # pinned as-is; category rules still catch it
