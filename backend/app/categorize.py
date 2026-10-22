import re

DEFAULT_RULES = [
    ("Cash Withdrawal", ["atm", "nwd", "cash wdl", "cash withdrawal", "atw"]),
    ("Fees & Charges", ["charges", "chg", "sms alert", "amc", "penalty", "service fee", "gst", "min bal", "debit card fee"]),
    ("Investments", ["zerodha", "groww", "upstox", "mutual fund", "sip", "kuvera", "indian clearing", "nsdl", "ppf", "nps", "bse star", "coindcx", "coinswitch"]),
    ("Insurance", ["lic", "insurance", "hdfc life", "sbi life", "icici pru", "star health", "policybazaar", "acko"]),
    ("Loan / EMI", ["emi", "loan", "bajaj finance", "home loan", "nach"]),
    ("Credit Card Payment", ["credit card", "cred", "billdesk cc", "cc payment", "creditcard"]),
    ("Rent", ["rent", "nobroker", "nestaway"]),
    ("Food & Dining", ["swiggy", "zomato", "restaurant", "cafe", "dominos", "mcdonald", "kfc", "starbucks", "pizza", "dunzo", "biryani", "hotel"]),
    ("Groceries", ["bigbasket", "blinkit", "zepto", "dmart", "grofers", "instamart", "reliance fresh", "more retail", "jiomart", "grocery", "supermarket", "kirana"]),
    ("Transport", ["uber", "ola", "rapido", "irctc", "redbus", "metro", "fastag", "petrol", "hpcl", "bpcl", "iocl", "indian oil", "shell", "fuel"]),
    ("Travel", ["makemytrip", "goibibo", "cleartrip", "indigo", "air india", "vistara", "yatra", "oyo", "airlines"]),
    ("Bills & Utilities", ["electricity", "bescom", "tneb", "msedcl", "tsspdcl", "tgspdcl", "airtel", "jio", "vodafone", "bsnl", "broadband", "recharge", "fibernet", "tata play", "dth", "gas bill", "piped gas", "mahanagar gas", "indane", "water bill", "bbps", "postpaid"]),
    ("Entertainment", ["netflix", "spotify", "hotstar", "prime video", "bookmyshow", "youtube", "sonyliv", "zee5", "google play", "apple"]),
    ("Health", ["pharmacy", "apollo", "medplus", "1mg", "pharmeasy", "hospital", "clinic", "diagnostic", "netmeds", "medical", "lab"]),
    ("Education", ["school", "college", "university", "udemy", "coursera", "byju", "tuition", "unacademy"]),
    ("Shopping", ["amazon", "flipkart", "myntra", "ajio", "meesho", "nykaa", "croma", "reliance digital", "decathlon", "pos", "ecom"]),
]

INCOME_RULES = [
    ("Salary", ["salary", "sal cr", "payroll", "sal credit"]),
    ("Interest", ["int.pd", "int pd", "interest", "int.credit", "int cr"]),
    ("Refund", ["refund", "reversal", "cashback", "rev "]),
    ("Dividend", ["dividend", "div "]),
]


def load_rules(con):
    return [(r["keyword"], r["category"]) for r in con.execute("SELECT keyword, category FROM category_rules")]


def _match(text, kw):
    return re.search(rf"(?<![a-z0-9]){re.escape(kw.lower().strip())}(?![a-z0-9])", text) is not None


def _first(text, rules):
    for cat, kws in rules:
        if any(_match(text, k) for k in kws):
            return cat
    return None


def categorize(desc, merchant, debit, credit, user_rules=()):
    text = f"{desc} {merchant or ''}".lower()
    for kw, cat in user_rules:
        if _match(text, kw):
            return cat
    if credit > 0 and debit == 0:
        return _first(text, INCOME_RULES) or ("Refund" if _first(text, DEFAULT_RULES) else "Other Income")
    return _first(text, DEFAULT_RULES) or "Uncategorized"


_SKIP = re.compile(
    r"\d+|DR|CR|P2M|P2A|P2P|PAYMENT|PAID|UPI|IMPS|NEFT|RTGS|MOB|INB|IB|MMT|[A-Z]{4}0[A-Z0-9]{6}|XXXX\d*", re.I
)


def extract_merchant(desc):
    d = " ".join(str(desc).upper().split())
    parts = [p.strip() for p in re.split(r"[-/]", d) if p.strip()]
    cands = [p for p in parts[1:] if not _SKIP.fullmatch(p) and "@" not in p and len(p) > 2 and not re.search(r"\d{4,}", p)]
    if re.match(r"^(UPI|NEFT|IMPS|RTGS|ACH|NACH|ECS|SI|EMI|BIL|INF|MMT)\b", d) and cands:
        return cands[0].title()
    m = re.match(r"^(?:POS|ECOM|EMI)\s+\S*\d\S*\s+(.+)$", d)
    if m:
        words = re.sub(r"[^A-Z ]", " ", m.group(1)).split()[:3]
        if words:
            return " ".join(words).title()
    if re.match(r"^(ATM|NWD|CASH)", d):
        return "ATM Cash"
    words = re.sub(r"[^A-Z ]", " ", d).split()
    stop = {"TO", "BY", "FROM", "TRANSFER", "TRF", "THROUGH", "PAYMENT", "PAID"}
    words = [w for w in words if w not in stop and len(w) > 1][:3]
    return " ".join(words).title() or "Unknown"
