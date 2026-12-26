"""Route config (`[llm.tasks.<name>]`, `[llm].cloud_aliases`): slice 1 of UTB-1099.

Later slices append their tests here.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from utubot.config import LLMConfig, LLMRoute, LLMTask
from utubot.llm import LLMClient


def test_route_resolves_its_alias_and_fallback(cfg):
    cfg.llm.tasks["heavy"] = LLMRoute(
        alias="local:big-model", fallback=["local:small-model"], priority="background"
    )
    base = LLMTask(model="worker", max_tokens=900, feature="summary")
    task = cfg.llm.route_task("heavy", base)
    assert task.model == "local:big-model"
    assert task.fallback == ["local:small-model"]
    assert task.route == "heavy"
    assert task.max_tokens == 900
    assert task.feature == "summary"


def test_unrouted_task_is_untouched(cfg):
    base = LLMTask(model="worker")
    assert cfg.llm.route_task("x", base) is base


def test_cloud_alias_refused_for_personal_route():
    with pytest.raises(ValidationError, match="llm.tasks.private"):
        LLMConfig(
            providers={"local": {}, "cloud": {}},
            cloud_aliases=["cloud:big-cloud-model"],
            tasks={
                "private": LLMRoute(alias="cloud:big-cloud-model", personal=True, cloud_ok=True)
            },
        )


def test_cloud_fallback_refused_without_cloud_ok():
    with pytest.raises(ValidationError, match="llm.tasks.local-only"):
        LLMConfig(
            providers={"local": {}, "cloud": {}},
            cloud_aliases=["cloud:big-cloud-model"],
            tasks={
                "local-only": LLMRoute(alias="local:big-model", fallback=["cloud:big-cloud-model"])
            },
        )


def test_cloud_alias_allowed_for_public_cloud_ok_route():
    cfg = LLMConfig(
        providers={"local": {}, "cloud": {}},
        cloud_aliases=["cloud:big-cloud-model"],
        tasks={"fast": LLMRoute(alias="cloud:big-cloud-model", cloud_ok=True)},
    )
    assert cfg.is_cloud("cloud", "big-cloud-model")


def test_unknown_provider_in_route_refused():
    with pytest.raises(ValidationError, match="unknown provider"):
        LLMConfig(providers={"local": {}}, tasks={"t": LLMRoute(alias="nowhere:model")})


def test_unknown_provider_in_cloud_aliases_refused():
    with pytest.raises(ValidationError, match="unknown provider"):
        LLMConfig(providers={"local": {}}, cloud_aliases=["nowhere:model"])


def test_route_timeout_defaults_to_none():
    assert LLMRoute(alias="x").timeout_s is None


def test_explicit_model_and_feature_override_beat_the_route_alias(cfg, monkeypatch):
    cfg.llm.tasks["summary"] = LLMRoute(alias="local:routed-model")
    task = cfg.llm.route_task("summary", LLMTask(model="worker", feature="summary"))
    client = LLMClient(cfg)
    assert client.effective_model(task, "mine", None) == "mine"
    monkeypatch.setattr(client.features, "override_for", lambda feature: "admin-alias")
    assert client.effective_model(task, None, "summary") == "admin-alias"
    assert client.effective_model(task, None, None) == "local:routed-model"


def test_config_example_loads(example_config):
    assert example_config.llm.cloud_aliases == []
    assert example_config.llm.tasks == {}
