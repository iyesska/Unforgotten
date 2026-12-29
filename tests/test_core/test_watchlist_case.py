from __future__ import annotations

import pytest

from unforgotten.core.graph import Confidence, Entity, EntityType, entity_id
from unforgotten.core.watchlist import record_watch_result, record_watch_results
from unforgotten.storage.graph import GraphStore


def _watch_result(username: str = "alice") -> dict:
    return {
        "watch_id": 7,
        "username": username,
        "investigation_id": "inv-2",
        "first_run": False,
        "found": 3,
        "previous_found": 2,
        "added": [
            {
                "provider_id": "gitlab",
                "provider_name": "GitLab",
                "profile_url": "https://gitlab.com/alice",
                "confidence": "high",
                "category": "development",
            }
        ],
        "removed": [
            {
                "provider_id": "reddit",
                "provider_name": "Reddit",
                "profile_url": "https://reddit.com/u/alice",
                "confidence": "medium",
                "category": "social",
            }
        ],
        "changed": [
            {
                "provider_id": "github",
                "provider_name": "GitHub",
                "old": {
                    "provider_name": "GitHub",
                    "profile_url": "https://github.com/alice",
                    "confidence": "high",
                    "category": "development",
                },
                "new": {
                    "provider_name": "GitHub",
                    "profile_url": "https://github.com/alice-dev",
                    "confidence": "medium",
                    "category": "development",
                },
            }
        ],
        "unchanged": 0,
        "has_changes": True,
        "error": None,
    }


def _setup(tmp_path):
    graph = GraphStore(tmp_path / "graph.db")
    case = graph.create_case("Watch Case")
    return graph, case


def test_record_watch_results_adds_username_and_evidence(tmp_path):
    graph, case = _setup(tmp_path)
    failed = {
        "watch_id": 9,
        "username": "bob",
        "added": [],
        "removed": [],
        "changed": [],
        "error": "scan exploded",
    }
    summary = record_watch_results(graph, case.id, [_watch_result(), failed])
    assert summary["case_id"] == case.id
    assert summary["case_label"] == "Watch Case"
    assert summary["usernames"] == ["alice"]
    assert summary["evidence_added"] == 3
    assert len(summary["evidence_ids"]) == 3
    run = summary["runs"][0]
    assert run["username"] == "alice"
    assert run["entity_id"] == entity_id(EntityType.USERNAME, "alice")
    assert (run["added"], run["removed"], run["changed"]) == (1, 1, 1)

    members = graph.case_members(case.id)
    assert [member.id for member in members] == [run["entity_id"]]
    assert members[0].type == EntityType.USERNAME

    evidence = {item.kind: item for item in graph.list_evidence(subject_id=run["entity_id"])}
    assert set(evidence) == {"watch_found", "watch_lost", "watch_changed"}
    found = evidence["watch_found"]
    assert found.summary == "Watch: alice found on GitLab (gitlab)"
    assert found.source == "watchlist"
    assert found.confidence == Confidence.HIGH
    assert found.raw_ref == "https://gitlab.com/alice"
    assert found.data["watch_id"] == 7
    assert found.data["change"] == "added"
    assert found.data["provider"]["profile_url"] == "https://gitlab.com/alice"
    lost = evidence["watch_lost"]
    assert lost.summary == "Watch: alice no longer found on Reddit (reddit)"
    assert lost.confidence == Confidence.HIGH
    assert lost.data["change"] == "removed"
    changed = evidence["watch_changed"]
    assert changed.summary == (
        "Watch: alice profile changed on GitHub (github): profile_url, confidence"
    )
    assert changed.confidence == Confidence.MEDIUM
    assert changed.raw_ref == "https://github.com/alice-dev"
    assert changed.data["fields"] == ["profile_url", "confidence"]
    assert changed.data["old"]["confidence"] == "high"
    assert changed.data["new"]["confidence"] == "medium"


def test_record_watch_result_keeps_existing_username_entity(tmp_path):
    graph, case = _setup(tmp_path)
    existing = graph.upsert_entity(
        Entity.create(
            EntityType.USERNAME, "alice", label="Alice A", properties={"owner": "analyst"}
        )
    )
    recorded = record_watch_result(graph, case.id, _watch_result())
    assert recorded["entity_id"] == existing.id
    kept = graph.get_entity(existing.id)
    assert kept.label == "Alice A"
    assert kept.properties == {"owner": "analyst"}

    quiet = record_watch_result(graph, case.id, {"watch_id": 8, "username": "carol", "error": None})
    assert quiet["evidence_ids"] == []
    assert (quiet["added"], quiet["removed"], quiet["changed"]) == (0, 0, 0)
    assert len(graph.list_evidence(subject_id=quiet["entity_id"])) == 0
    assert {member.value for member in graph.case_members(case.id)} == {"alice", "carol"}


def test_record_watch_results_validation(tmp_path):
    graph, case = _setup(tmp_path)
    with pytest.raises(ValueError, match="not found"):
        record_watch_results(graph, "case:missing", [])
    with pytest.raises(ValueError, match="not found"):
        record_watch_result(graph, "case:missing", _watch_result())
    with pytest.raises(ValueError, match="no username"):
        record_watch_result(graph, case.id, {"watch_id": 1, "username": "  "})
    assert graph.case_members(case.id) == []
