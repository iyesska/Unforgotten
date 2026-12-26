from __future__ import annotations

from unforgotten.core.graph import Entity, EntityType
from unforgotten.core.local_transforms import DomainFromUrlTransform


def test_domain_from_url_transform_profile_to_domain():
    t = DomainFromUrlTransform()
    profile = Entity.create(EntityType.PROFILE, "https://github.com/alice", label="GitHub/alice")
    assert t.supports(profile)
    out = t.run_local(profile)
    assert len(out.entities) == 1
    assert out.entities[0].type == EntityType.DOMAIN
    assert out.entities[0].value == "github.com"
    assert out.edges[0].type.value == "links_to"
    assert out.edges[0].target_id == out.entities[0].id


def test_domain_from_url_transform_ignores_bad_input():
    t = DomainFromUrlTransform()
    user = Entity.create(EntityType.USERNAME, "alice")
    assert not t.supports(user)
