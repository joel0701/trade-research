"""Bringing an older .env up to date with .env.example's sections and order, keeping every value."""
from pathlib import Path

from app import env_sync
from app.env_sync import missing_sections, rebuild, sections, values

EXAMPLE = Path(env_sync.ROOT / ".env.example").read_text()

# An older .env: a few keys set, one duplicated, a note of the user's own, a setting the example
# doesn't have, and Kimi appended at the bottom by the previous version of this tool.
OLD = """# my keys
ANTHROPIC_API_KEY=sk-old
GOOGLE_API_KEY=g-real
SEC_USER_AGENT=TradeResearch me@example.com
MY_CUSTOM_FEED_KEY=abc
ANTHROPIC_API_KEY=sk-real
# OLLAMA_BASE_URL=http://localhost:11434/v1
IBKR_PORT=4001

# ── Added from .env.example on 2026-12-03 ──

# ── Moonshot (Kimi) ── https://platform.moonshot.ai/console/api-keys
MOONSHOT_API_KEY=kimi-key
"""


def test_example_groups_models_then_data_sources_then_app():
    heads = [l for l in EXAMPLE.splitlines() if l.startswith("# ═")]
    assert len(heads) == 3 and "AI models" in heads[0] and "Data sources" in heads[1] and "App" in heads[2]
    models, data, app = (EXAMPLE.index(h) for h in heads)
    for name in ("ANTHROPIC_API_KEY", "MOONSHOT_API_KEY", "OLLAMA_BASE_URL", "LOCAL_LLM_API_KEY"):
        assert models < EXAMPLE.index(name) < data, name
    for name in ("SEC_USER_AGENT", "MASSIVE_API_KEY", "IBKR_PORT", "BIGDATA_API_KEY"):
        assert data < EXAMPLE.index(name) < app, name


def test_every_vendor_has_a_section_in_the_example():
    from app.llm.providers import PROVIDERS

    names = {n for s in sections(EXAMPLE) for n in env_sync.VAR.findall(s)}
    for p in PROVIDERS.values():
        if p.key_env:
            assert p.key_env in names, p.slug
        if p.base_url_env:
            assert p.base_url_env in names, p.slug


def test_rebuild_keeps_values_and_uses_example_order():
    new, extras = rebuild(OLD, EXAMPLE)
    assert env_sync.changed_settings(OLD, new) == []  # the app reads exactly the same settings
    assert all(values(new)[k] == v for k, v in values(OLD).items())
    assert values(new)["ANTHROPIC_API_KEY"] == "sk-real"  # the duplicate that was in effect
    # Kimi now sits with the other model keys, above the data sources.
    assert new.index("MOONSHOT_API_KEY=kimi-key") < new.index("Data sources") < new.index("SEC_USER_AGENT=TradeResearch")
    assert new.index("GOOGLE_API_KEY=g-real") < new.index("MOONSHOT_API_KEY=kimi-key")
    assert "IBKR_PORT=4001" in new and new.count("OLLAMA_BASE_URL") == 1
    assert "Added from .env.example" not in new
    # Every example setting is present; the user's own lines are kept at the end.
    assert missing_sections(new, EXAMPLE) == []
    assert new.index(env_sync.EXTRAS_HEADING) > new.index("App ═")
    assert "MY_CUSTOM_FEED_KEY=abc" in extras and "# my keys" in extras
    assert any("not used" in e and "sk-old" in e for e in extras)
    assert rebuild(new, EXAMPLE)[0] == new  # running again changes nothing


def test_apply_writes_backup_and_dry_run_changes_nothing(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(env_sync, "ROOT", tmp_path)
    (tmp_path / ".env.example").write_text(EXAMPLE)
    (tmp_path / ".env").write_text(OLD)
    assert env_sync.main([]) == 0
    assert (tmp_path / ".env").read_text() == OLD
    assert env_sync.main(["--apply"]) == 0
    assert env_sync.changed_settings(OLD, (tmp_path / ".env").read_text()) == []
    assert [p.read_text() for p in tmp_path.glob(".env.bak-*")] == [OLD]
    env_sync.main(["--apply"])
    assert "Nothing to change" in capsys.readouterr().out


def test_refuses_to_write_if_values_would_change(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(env_sync, "ROOT", tmp_path)
    monkeypatch.setattr(env_sync, "rebuild", lambda env, example: ("ANTHROPIC_API_KEY=other\n", []))
    (tmp_path / ".env.example").write_text(EXAMPLE)
    (tmp_path / ".env").write_text(OLD)
    assert env_sync.main(["--apply"]) == 1
    assert (tmp_path / ".env").read_text() == OLD and "Stopped" in capsys.readouterr().out
