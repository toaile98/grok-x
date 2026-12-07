"""Safety defaults for feature flags must stay off unless env overrides."""

import os

from backend.config import Settings, get_settings


def test_safety_flags_default_false(monkeypatch) -> None:
    for key in (
        "AUTO_PUBLISH_ENABLED",
        "KILL_SWITCH",
        "AFFILIATE_ENABLED",
        "XAI_API_KEY",
        "DATABASE_URL",
        "REDIS_URL",
        "MONETIZATION_ELIGIBILITY_STATUS",
        "X_MONETIZATION_ELIGIBILITY",
        "AFFILIATE_NETWORK_API_KEY",
        "DIGITAL_STOREFRONT_API_KEY",
    ):
        monkeypatch.delenv(key, raising=False)

    get_settings.cache_clear()
    settings = Settings(_env_file=None)

    assert settings.auto_publish_enabled is False
    assert settings.kill_switch is False
    assert settings.affiliate_enabled is False
    assert settings.publishing_allowed() is False
    assert settings.draft_schedule_enabled is True
    assert settings.draft_schedule_interval_seconds == 900
    assert settings.monetization_eligibility_status == "unverified"
    assert settings.monetization_eligibility_region == "VN"
    assert settings.x_monetization_eligibility == "unverified"
    assert settings.affiliate_network_configured() is False
    assert settings.digital_storefront_configured() is False


def test_kill_switch_blocks_publishing(monkeypatch) -> None:
    monkeypatch.setenv("AUTO_PUBLISH_ENABLED", "true")
    monkeypatch.setenv("KILL_SWITCH", "true")
    get_settings.cache_clear()
    settings = Settings(_env_file=None)

    assert settings.auto_publish_enabled is True
    assert settings.kill_switch is True
    assert settings.publishing_allowed() is False


def test_auto_publish_alone_allows_flag(monkeypatch) -> None:
    monkeypatch.setenv("AUTO_PUBLISH_ENABLED", "true")
    monkeypatch.setenv("KILL_SWITCH", "false")
    get_settings.cache_clear()
    settings = Settings(_env_file=None)

    assert settings.publishing_allowed() is True
    # Restore safe defaults for other tests
    get_settings.cache_clear()
    for key in ("AUTO_PUBLISH_ENABLED", "KILL_SWITCH"):
        os.environ.pop(key, None)
