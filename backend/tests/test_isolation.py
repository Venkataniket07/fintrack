"""No test may reach the real database, stored originals or log folder, even one that forgets to patch them."""

from pathlib import Path

from app import config
from app.repo.db import connect, db_path


def _inside(path: Path, folder: Path) -> bool:
    return path.resolve().is_relative_to(folder.resolve())


def test_every_test_starts_with_paths_inside_its_own_folder(tmp_path: Path):
    assert _inside(Path(db_path(config.DB_URL)), tmp_path)
    assert _inside(config.UPLOADS_DIR, tmp_path)
    assert _inside(config.LOG_DIR, tmp_path)
    assert _inside(config.STAGING_DIR, tmp_path)


def test_a_bare_connect_builds_a_database_in_the_test_folder(tmp_path: Path):
    assert _inside(Path(db_path(config.DB_URL)), tmp_path)  # checked first: connect() below would otherwise open the real file
    connect().close()
    assert Path(db_path(config.DB_URL)).is_file()
    assert Path(db_path(config.DB_URL)) != config.DEFAULT_DB
