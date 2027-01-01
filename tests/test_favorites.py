import pytest
import favorites_manager as fm


@pytest.fixture
def manager(tmp_path, monkeypatch):
    path = tmp_path / "favorites.json"
    monkeypatch.setattr(fm, "FAVORITES_FILE", str(path))
    return fm.FavoritesManager()


def test_add_and_get(manager):
    ok, msg = manager.add("emt", "72", "PZA MAYOR")
    assert ok
    assert manager.get_all("emt")[0]["name"] == "PZA MAYOR"


def test_no_duplicates(manager):
    manager.add("emt", "72", "PZA MAYOR")
    ok, msg = manager.add("emt", "72", "PZA MAYOR")
    assert not ok


def test_remove(manager):
    manager.add("emt", "72", "PZA MAYOR")
    assert manager.remove("emt", "72")
    assert manager.get_all("emt") == []


def test_alias(manager):
    manager.add("emt", "72", "PZA MAYOR")
    manager.update_alias("emt", "72", "Casa")
    assert manager.get_all("emt")[0]["alias"] == "Casa"


def test_modes_isolated(manager):
    manager.add("metro", "276", "LAS TABLAS")
    manager.add("emt", "72", "PZA MAYOR")
    assert len(manager.get_all("metro")) == 1
    assert len(manager.get_all("emt")) == 1
