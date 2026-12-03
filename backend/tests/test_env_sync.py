"""Adding .env.example sections missing from an older .env, without touching existing lines."""
from pathlib import Path

from app import env_sync
from app.env_sync import missing_sections, sections

EXAMPLE = Path(env_sync.ROOT / ".env.example").read_text()


def test_every_vendor_has_a_section_in_the_example():
    from app.llm.providers import PROVIDERS

    names = {n for s in sections(EXAMPLE) for n in env_sync.VAR.findall(s)}
    for p in PROVIDERS.values():
        if p.key_env:
            assert p.key_env in names, p.slug
        if p.base_url_env:
            assert p.base_url_env in names, p.slug


def test_old_env_gets_only_missing_sections(tmp_path, monkeypatch, capsys):
    old = "# mine\nANTHROPIC_API_KEY=sk-real\nGOOGLE_API_KEY=g-real\n# OPENAI_API_KEY=\nSEC_USER_AGENT=me x@y.z\n"
    todo = missing_sections(old, EXAMPLE)
    added = {n for s in todo for n in env_sync.VAR.findall(s)}
    assert "MOONSHOT_API_KEY" in added and "DEEPSEEK_API_KEY" in added
    assert not added & {"ANTHROPIC_API_KEY", "GOOGLE_API_KEY", "OPENAI_API_KEY", "SEC_USER_AGENT"}
    moonshot = next(s for s in todo if "MOONSHOT_API_KEY" in s)
    assert moonshot.startswith("# ── Moonshot (Kimi)")  # the heading comes with it

    monkeypatch.setattr(env_sync, "ROOT", tmp_path)
    (tmp_path / ".env.example").write_text(EXAMPLE)
    (tmp_path / ".env").write_text(old)
    assert env_sync.main([]) == 0
    assert (tmp_path / ".env").read_text() == old  # a dry run changes nothing
    assert env_sync.main(["--apply"]) == 0
    new = (tmp_path / ".env").read_text()
    assert new.startswith(old) and "MOONSHOT_API_KEY=" in new
    assert len(list(tmp_path.glob(".env.bak-*"))) == 1
    assert missing_sections(new, EXAMPLE) == []
    env_sync.main(["--apply"])
    assert "Nothing to add" in capsys.readouterr().out
