import pytest

from app.domains.agents.runtime.catalogue import CATALOGUE, cheapest_model_id, get_entry, models_for_profile


def test_every_model_declares_a_known_profile():
    valid = {"frontier_eu_resident", "eu_sovereign"}
    for entry in CATALOGUE:
        assert entry.profile in valid, f"{entry.id} has profile {entry.profile!r}"


def test_model_ids_are_unique():
    ids = [e.id for e in CATALOGUE]
    assert len(ids) == len(set(ids))


def test_litellm_model_strings_are_prefixed():
    """LiteLLM routes on a 'provider/model' prefix. A bare name silently
    defaults to OpenAI, a sovereignty leak."""
    for e in CATALOGUE:
        assert "/" in e.litellm_model, f"{e.id} -> {e.litellm_model!r} has no provider prefix"


def test_frontier_profile_contains_openai_and_anthropic():
    ids = {e.id for e in models_for_profile("frontier_eu_resident")}
    assert "gpt-5.6-sol" in ids
    assert "claude-opus-4-8" in ids


def test_eu_sovereign_only_uses_european_providers():
    """LiteLLM routes on the provider prefix. Anything but a European provider
    here would send a sovereign tenant's prompts abroad."""
    entries = models_for_profile("eu_sovereign")
    assert entries, "eu_sovereign must offer at least one model"
    for e in entries:
        provider = e.litellm_model.split("/", 1)[0]
        assert provider in ("scaleway", "mistral"), f"{e.id} routes via {provider!r}"


def test_scaleway_routing_ids_have_no_vendor_segment():
    """LiteLLM's cost-map keys are 'scaleway/<vendor>/<id>' but the ROUTING id
    must be 'scaleway/<bare id>' -- the vendor form 404s at call time.
    Verified live: 'scaleway/mistralai/mistral-small-...' returns 404."""
    for e in CATALOGUE:
        if e.litellm_model.startswith("scaleway/"):
            assert e.litellm_model.count("/") == 1, (
                f"{e.id} -> {e.litellm_model} has a vendor segment and will 404"
            )


def test_frontier_is_labelled_us_jurisdiction():
    """The jurisdiction string is a legal claim shown to customers. Frontier is
    EU-resident but US-jurisdiction; labelling it sovereign would misrepresent it."""
    for e in models_for_profile("frontier_eu_resident"):
        assert "US jurisdiction" in e.jurisdiction


def test_eu_sovereign_is_labelled_eu_jurisdiction():
    for e in models_for_profile("eu_sovereign"):
        assert "EU jurisdiction" in e.jurisdiction


def test_scaleway_ids_are_lowercase_as_the_api_serves_them():
    """Verified against GET https://api.scaleway.ai/v1/models -- the id is
    'glm-5.2', not 'GLM-5.2'. A wrong-case id 404s at call time."""
    glm = get_entry("glm-5.2")
    assert glm is not None
    assert glm.litellm_model == "scaleway/glm-5.2"


def test_unknown_profile_returns_empty():
    assert models_for_profile("nonsense") == ()


def test_get_entry_is_exact_not_substring():
    assert get_entry("gpt-5.6-sol") is not None
    assert get_entry("gpt-5.6") is None


def test_context_windows_are_positive():
    for e in CATALOGUE:
        assert e.context_window > 0


def test_resolve_context_window_is_exact():
    from app.domains.agents.graph.context import resolve_context_window

    assert resolve_context_window("gpt-5.6-luna") == 1_050_000
    with pytest.raises(ValueError):
        resolve_context_window("gpt-5.6")
    with pytest.raises(ValueError):
        resolve_context_window("anything-local")


def test_default_model_is_in_the_catalogue():
    from app.domains.agents.runtime.catalogue import DEFAULT_MODEL

    assert get_entry(DEFAULT_MODEL) is not None, (
        f"DEFAULT_MODEL {DEFAULT_MODEL!r} is not a catalogue id; every agent "
        f"without an explicit model would fail"
    )


def test_default_model_belongs_to_the_default_sovereignty_profile():
    """The default profile is eu_sovereign, so the default model must be too.
    A frontier default would silently send a never-configured tenant's prompts
    to a US provider."""
    from app.domains.agents.runtime.catalogue import DEFAULT_MODEL

    assert get_entry(DEFAULT_MODEL).profile == "eu_sovereign"


def test_validate_model_allowed_accepts_a_model_in_profile():
    from app.domains.agents.runtime.catalogue import EU_SOVEREIGN, validate_model_allowed

    validate_model_allowed("glm-5.2", EU_SOVEREIGN)  # must not raise


def test_validate_model_allowed_rejects_a_model_outside_profile():
    """The whole point of this check: a frontier model must never validate
    as allowed under the eu_sovereign profile, regardless of who's asking."""
    from app.domains.agents.runtime.catalogue import EU_SOVEREIGN, SovereigntyViolation, validate_model_allowed

    with pytest.raises(SovereigntyViolation):
        validate_model_allowed("gpt-5.6-sol", EU_SOVEREIGN)


def test_validate_model_allowed_rejects_an_unknown_model_id():
    """An id that isn't in the catalogue at all must fail closed, not pass
    through as if it were fine."""
    from app.domains.agents.runtime.catalogue import EU_SOVEREIGN, SovereigntyViolation, validate_model_allowed

    with pytest.raises(SovereigntyViolation):
        validate_model_allowed("not-a-real-model", EU_SOVEREIGN)


def test_agent_templates_do_not_pin_model_ids():
    """Templates must not hardcode models. Three places pinned an id at once
    (templates, the DB column default, DeepResearchConfig) and they drifted
    apart every time the catalogue changed -- one of them ended up naming a
    model that had been retired, another one barred from research."""
    import json
    import pathlib

    root = pathlib.Path(__file__).resolve().parents[1] / "app/data/agent_templates"
    offenders = []

    def walk(obj, where):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k.endswith("_model") and isinstance(v, str) and v:
                    offenders.append(f"{where}:{k}={v}")
                else:
                    walk(v, where)
        elif isinstance(obj, list):
            for item in obj:
                walk(item, where)

    for f in root.glob("*.json"):
        walk(json.loads(f.read_text()), f.name)

    assert not offenders, (
        "templates pin model ids: " + ", ".join(offenders) +
        " - omit them so app/agents/catalogue.py stays the single source"
    )


def test_cheapest_model_id_picks_the_lowest_blended_cost(monkeypatch):
    """deepseek-v4-flash-0731 is cheapest on both input and output within
    eu_sovereign, so the ranking shouldn't depend on the input/output mix.
    Credentials aren't configured in this sandbox, so every model is made
    available here to isolate the cost-ranking logic from that."""
    import app.domains.agents.runtime.catalogue as catalogue_module

    monkeypatch.setattr(catalogue_module, "is_available", lambda entry: True)
    assert cheapest_model_id("eu_sovereign") == "deepseek-v4-flash-0731"


def test_cheapest_model_id_only_considers_available_models(monkeypatch):
    """Excluding the cheapest model (deepseek-v4-flash-0731) must fall
    through to the next-cheapest (mistral-small-2603), not skip further."""
    import app.domains.agents.runtime.catalogue as catalogue_module

    monkeypatch.setattr(
        catalogue_module,
        "is_available",
        lambda entry: entry.id != "deepseek-v4-flash-0731",
    )
    assert cheapest_model_id("eu_sovereign") == "mistral-small-2603"


def test_cheapest_model_id_falls_back_to_default_when_profile_is_unusable(monkeypatch):
    import app.domains.agents.runtime.catalogue as catalogue_module

    monkeypatch.setattr(catalogue_module, "is_available", lambda entry: False)
    assert cheapest_model_id("eu_sovereign") == catalogue_module.DEFAULT_MODEL


def test_models_for_profile_frontier_excludes_sovereign_by_default():
    ids = {e.id for e in models_for_profile("frontier_eu_resident")}
    assert "glm-5.2" not in ids


def test_models_for_profile_frontier_includes_sovereign_when_opted_in():
    ids = {e.id for e in models_for_profile("frontier_eu_resident", include_sovereign=True)}
    assert "glm-5.2" in ids
    assert "gpt-5.6-sol" in ids, "opting in must not remove the tenant's own frontier models"


def test_models_for_profile_sovereign_ignores_the_flag():
    """The whole point of the asymmetry: this flag must never let a sovereign
    tenant see a frontier model, regardless of its value."""
    ids = {e.id for e in models_for_profile("eu_sovereign", include_sovereign=True)}
    assert "gpt-5.6-sol" not in ids
    assert ids == {e.id for e in models_for_profile("eu_sovereign", include_sovereign=False)}


def test_validate_model_allowed_accepts_sovereign_model_for_opted_in_frontier_tenant():
    from app.domains.agents.runtime.catalogue import FRONTIER, validate_model_allowed

    validate_model_allowed("glm-5.2", FRONTIER, include_sovereign=True)  # must not raise


def test_validate_model_allowed_rejects_sovereign_model_for_frontier_tenant_by_default():
    from app.domains.agents.runtime.catalogue import FRONTIER, SovereigntyViolation, validate_model_allowed

    with pytest.raises(SovereigntyViolation):
        validate_model_allowed("glm-5.2", FRONTIER)


def test_validate_model_allowed_ignores_flag_for_sovereign_profile():
    from app.domains.agents.runtime.catalogue import EU_SOVEREIGN, SovereigntyViolation, validate_model_allowed

    with pytest.raises(SovereigntyViolation):
        validate_model_allowed("gpt-5.6-sol", EU_SOVEREIGN, include_sovereign=True)


def test_models_for_profile_includes_sovereign_when_opted_in():
    from app.domains.agents.runtime.catalogue import models_for_profile

    ids_default = {e.id for e in models_for_profile("frontier_eu_resident")}
    ids_opted_in = {e.id for e in models_for_profile("frontier_eu_resident", include_sovereign=True)}
    assert ids_default <= ids_opted_in
    assert ids_default != ids_opted_in, "opting in must actually widen the frontier tenant's model set"
