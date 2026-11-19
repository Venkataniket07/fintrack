import pytest

from tests.fixtures import make
from tests.fixtures import statements as s


@pytest.fixture(scope="session")
def fx():
    """Synthetic statement files written once per run: name -> bytes."""
    return make.files()


def expected(rows):
    """(iso date, debit, credit, balance) in rupees, the parts every layout must agree on."""
    return [(r.d.isoformat(), r.dr / 100, r.cr / 100, r.bal / 100) for r in rows]


def got(df):
    return [(r.txn_date, r.debit, r.credit, r.balance) for r in df.itertuples()]


@pytest.fixture
def hdfc_rows():
    return s.hdfc_rows()


@pytest.fixture
def indian_rows():
    return s.indian_rows()


@pytest.fixture
def sbi_rows():
    return s.sbi_rows()


@pytest.fixture
def union_rows():
    return s.union_rows()


@pytest.fixture
def bob_rows():
    return s.bob_rows()


@pytest.fixture
def axis_rows():
    return s.axis_rows()


@pytest.fixture(autouse=True)
def _read_in_this_process(monkeypatch: pytest.MonkeyPatch) -> None:
    """A statement is read in a child process in production (app/isolated.py), which costs about two seconds
    to start. Most tests read in the test's own process so they can patch the reader; the ones about the
    child (tests/core/test_isolated.py, tests/api/test_parse_isolation.py) turn it back on."""
    from app import config

    monkeypatch.setattr(config, "PARSE_ISOLATED", False)


@pytest.fixture(autouse=True)
def _setup_without_the_printed_code(monkeypatch: pytest.MonkeyPatch) -> None:
    """Most tests set the password directly; tests/api/test_setup_code.py turns the requirement back on."""
    from app import config

    monkeypatch.setattr(config, "SETUP_CODE_REQUIRED", False)


@pytest.fixture(autouse=True)
def _no_network_password_check(monkeypatch: pytest.MonkeyPatch) -> None:
    """A new password is also looked up online in production (app/breach_online.py). No test goes to the network:
    tests/core/test_breach_online.py and tests/api/test_breach_check.py turn it on with the fetch replaced."""
    from app import breach_online, config

    monkeypatch.setattr(config, "BREACH_CHECK", "off")
    monkeypatch.setattr(breach_online, "_down_until", 0.0)


@pytest.fixture(autouse=True)
def _keep_off_the_real_data(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The defaults in app/config.py are the real database, stored originals and logs. A test that builds a client or
    calls connect() without patching them would open and migrate the real file. Tests that want their own paths patch
    them again; tests/test_isolation.py fails if this stops working."""
    from app import config

    monkeypatch.setattr(config, "DB_URL", f"sqlite:///{(tmp_path / 'guard.db').as_posix()}")
    monkeypatch.setattr(config, "UPLOADS_DIR", tmp_path / "guard-uploads")
    monkeypatch.setattr(config, "LOG_DIR", tmp_path / "guard-logs")


@pytest.fixture(autouse=True)
def _stage_downloads_in_the_test_folder(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A download is built under config.STAGING_DIR, which the app empties at startup: never the real one."""
    from app import config

    monkeypatch.setattr(config, "STAGING_DIR", tmp_path / "staging")
