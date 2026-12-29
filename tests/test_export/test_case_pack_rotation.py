from __future__ import annotations

import re
import zipfile

import pytest

from unforgotten.core.errors import ValidationError
from unforgotten.core.graph import Entity, EntityType
from unforgotten.export.case_pack import (
    prune_case_packs,
    write_rotated_case_pack,
)
from unforgotten.storage.graph import GraphStore


def _seed(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    case = store.create_case("Ops Case")
    store.upsert_entity(Entity.create(EntityType.USERNAME, "alice"))
    return store, case


def test_rotated_case_pack_writes_timestamped_packs_and_prunes(tmp_path):
    store, case = _seed(tmp_path)
    folder = tmp_path / "packs"
    unrelated = folder / "notes.txt"
    folder.mkdir()
    unrelated.write_text("keep me", encoding="utf-8")

    other = store.create_case("Other Case")
    other_pack, _manifest, _pruned = write_rotated_case_pack(
        store, other.id, directory=folder, keep=1
    )

    written = []
    pruned_counts = []
    for _ in range(4):
        path, manifest, pruned = write_rotated_case_pack(store, case.id, directory=folder, keep=2)
        assert manifest["case_id"] == case.id
        assert path.exists()
        with zipfile.ZipFile(path) as archive:
            assert {"case.json", "case.html", "case.md", "manifest.json"} <= set(archive.namelist())
        written.append(path)
        pruned_counts.append(len(pruned))

    assert len(set(written)) == 4
    assert pruned_counts == [0, 0, 1, 1]
    assert not written[0].exists()
    assert not written[1].exists()
    assert written[2].exists()
    assert written[3].exists()
    assert unrelated.read_text(encoding="utf-8") == "keep me"
    assert other_pack.exists()

    matching = sorted(p.name for p in folder.iterdir() if re.match(r"^ops-case-\d+\.zip$", p.name))
    assert matching == sorted([written[2].name, written[3].name])


def test_rotated_case_pack_handles_same_timestamp_collisions(tmp_path, monkeypatch):
    store, case = _seed(tmp_path)
    monkeypatch.setattr(
        "unforgotten.export.case_pack.utc_now_iso",
        lambda: "2026-12-29T12:34:56.123456+00:00",
    )
    folder = tmp_path / "packs"
    first, _, pruned_first = write_rotated_case_pack(store, case.id, directory=folder, keep=3)
    second, _, pruned_second = write_rotated_case_pack(store, case.id, directory=folder, keep=3)
    assert pruned_first == []
    assert pruned_second == []
    assert first.name == "ops-case-20261229123456123456.zip"
    assert second.name == "ops-case-20261229123456123456-1.zip"
    assert first.exists() and second.exists()


def test_rotated_case_pack_validation_and_prune_helpers(tmp_path):
    store, case = _seed(tmp_path)

    with pytest.raises(ValidationError, match="keep"):
        write_rotated_case_pack(store, case.id, directory=tmp_path, keep=0)
    with pytest.raises(ValidationError, match="keep"):
        write_rotated_case_pack(store, case.id, directory=tmp_path, keep=True)
    with pytest.raises(KeyError):
        write_rotated_case_pack(store, "case:missing", directory=tmp_path)

    assert prune_case_packs(tmp_path / "missing-dir", "ops-case", 2) == []
    with pytest.raises(ValidationError, match="keep"):
        prune_case_packs(tmp_path, "ops-case", -1)


def test_prune_case_packs_keeps_newest_and_ignores_other_slugs(tmp_path):
    folder = tmp_path / "packs"
    folder.mkdir()
    for name in [
        "ops-case-20260101000000.zip",
        "ops-case-20260102000000.zip",
        "ops-case-20260103000000-1.zip",
        "ops-case-20260103000000-2.zip",
        "ops-case-extra.zip",
        "ops-case-bar-20260104000000.zip",
        "other-20260105000000.zip",
    ]:
        (folder / name).write_bytes(b"x")
    deleted = prune_case_packs(folder, "ops-case", 2)
    assert sorted(p.name for p in deleted) == [
        "ops-case-20260101000000.zip",
        "ops-case-20260102000000.zip",
    ]
    remaining = sorted(p.name for p in folder.iterdir())
    assert remaining == [
        "ops-case-20260103000000-1.zip",
        "ops-case-20260103000000-2.zip",
        "ops-case-bar-20260104000000.zip",
        "ops-case-extra.zip",
        "other-20260105000000.zip",
    ]
