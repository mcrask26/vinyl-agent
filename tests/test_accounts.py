"""Friend edition accounts: separate collections, backups to GitHub, and the shared Claude budget."""

import json

import pytest

from core import accounts, cloud_store, config, storage


@pytest.fixture
def friend(tmp_path, monkeypatch):
    monkeypatch.setenv("VINYL_EDITION", "friend")
    monkeypatch.setenv("VINYL_DATA_DIR", str(tmp_path / "data"))
    who = {"acct": ""}
    monkeypatch.setattr(config, "current_account", lambda: who["acct"])
    monkeypatch.setattr(storage, "current_account", lambda: who["acct"])
    return who


def test_each_account_has_its_own_collection(friend):
    friend["acct"] = accounts.account_id("a@example.com")
    storage.add_record("The Beatles", "Abbey Road")
    friend["acct"] = accounts.account_id("b@example.com")
    assert storage.list_records() == []
    storage.add_record("Pearl Jam", "Vs.")
    assert [r["album"] for r in storage.list_records()] == ["Vs."]
    friend["acct"] = accounts.account_id("a@example.com")
    assert [r["album"] for r in storage.list_records()] == ["Abbey Road"]


def test_account_id_ignores_case_and_hides_the_email():
    assert accounts.account_id("A@Example.com ") == accounts.account_id("a@example.com")
    assert "example" not in accounts.account_id("a@example.com")


def test_changes_are_backed_up_and_reads_are_not(friend, monkeypatch):
    uploads = []
    monkeypatch.setattr(cloud_store, "schedule_upload", lambda name, path: uploads.append(name))
    friend["acct"] = acct = accounts.account_id("a@example.com")
    storage.list_records()
    assert uploads == []
    storage.add_record("The Beatles", "Abbey Road")
    assert uploads == [f"users/{acct}.db"]


def test_no_backup_outside_the_friend_edition(monkeypatch):
    uploads = []
    monkeypatch.setattr(cloud_store, "schedule_upload", lambda name, path: uploads.append(name))
    storage.add_record("The Beatles", "Abbey Road")
    assert uploads == []


class FakeResponse:
    def __init__(self, status, body=None, content=b""):
        self.status_code, self._body, self.content = status, body, content
        self.ok = status < 400
        self.text = json.dumps(body) if body else ""

    def json(self):
        return self._body

    def raise_for_status(self):
        if not self.ok:
            raise RuntimeError(self.status_code)


def test_download_and_upload(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_REPO", "me/data")
    monkeypatch.setenv("DATA_REPO_TOKEN", "t")
    cloud_store._sha.clear()
    sent = []

    def fake_get(url, headers, timeout):
        if headers["Accept"].endswith("raw"):
            return FakeResponse(200, content=b"saved bytes")
        return FakeResponse(200, {"sha": "v1"})

    def fake_put(url, headers, json, timeout):
        sent.append(json)
        return FakeResponse(200, {"content": {"sha": "v2"}})

    monkeypatch.setattr(cloud_store.requests, "get", fake_get)
    monkeypatch.setattr(cloud_store.requests, "put", fake_put)
    dest = tmp_path / "users" / "x.db"
    assert cloud_store.download("users/x.db", dest)
    assert dest.read_bytes() == b"saved bytes"
    cloud_store.upload_now("users/x.db", dest)
    assert sent[0]["sha"] == "v1"  # replaces the saved copy instead of failing
    assert cloud_store._sha["users/x.db"] == "v2"


def test_new_account_has_nothing_to_download(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_REPO", "me/data")
    monkeypatch.setenv("DATA_REPO_TOKEN", "t")
    monkeypatch.setattr(cloud_store.requests, "get", lambda *a, **k: FakeResponse(404))
    assert not cloud_store.download("users/new.db", tmp_path / "new.db")
    assert not (tmp_path / "new.db").exists()


def test_shared_budget_adds_up_across_accounts(friend, monkeypatch):
    monkeypatch.setattr(cloud_store, "schedule_upload", lambda name, path: None)
    monkeypatch.setattr(accounts, "_usage_loaded", False)
    accounts.add_shared_cost(1.25)
    accounts.add_shared_cost(2.0)
    assert accounts.shared_cost() == pytest.approx(3.25)


def test_unknown_spending_counts_as_over_budget(friend, monkeypatch):
    monkeypatch.setenv("DATA_REPO", "me/data")
    monkeypatch.setenv("DATA_REPO_TOKEN", "t")
    monkeypatch.setattr(accounts, "_usage_loaded", False)

    def broken(*a, **k):
        raise RuntimeError("GitHub is down")

    monkeypatch.setattr(cloud_store.requests, "get", broken)
    assert accounts.shared_cost() == float("inf")
