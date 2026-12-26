from __future__ import annotations

from unforgotten.core.transform_registry import TransformRegistry


def test_transform_registry_lists_provider_transforms():
    reg = TransformRegistry()
    specs = reg.specs()
    assert len(specs) >= 100
    github = next(s for s in specs if s.provider_id == "github")
    assert github.id == "provider:github"
    assert github.input_types == ("username",)
    assert "profile" in github.output_types


def test_transform_registry_get_by_id_and_provider_id():
    reg = TransformRegistry()
    t1 = reg.get("provider:github")
    t2 = reg.get("github")
    assert t1.provider.metadata.id == "github"
    assert t2.provider.metadata.id == "github"


def test_transform_registry_includes_local_builtin_transform():
    reg = TransformRegistry()
    specs = reg.specs()
    builtin = next(s for s in specs if s.id == "builtin:domain-from-url")
    assert builtin.provider_id == "builtin"
    t = reg.get("builtin:domain-from-url")
    assert t.id == "builtin:domain-from-url"
