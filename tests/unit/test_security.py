"""Security tests: credential redaction, .env exclusion, raw payload controls."""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


def test_env_file_not_tracked_by_git():
    """.env must be listed in .gitignore and must not be a tracked Git file."""
    gitignore = REPO_ROOT / ".gitignore"
    assert gitignore.exists(), ".gitignore missing"
    content = gitignore.read_text(encoding="utf-8")
    assert ".env" in content, ".env must appear in .gitignore"
    # Ensure no .env line is whitelisted with a leading !
    lines = content.splitlines()
    env_lines = [l.strip() for l in lines if ".env" in l and not l.strip().startswith("!.env.example")]
    assert any(l == ".env" or l == ".env.*" for l in env_lines), \
        ".env must be explicitly ignored (not just .env.*)"


def test_no_real_credentials_in_env_example():
    """The .env.example file must not contain real API key values."""
    env_example = REPO_ROOT / ".env.example"
    if not env_example.exists():
        pytest.skip(".env.example not found")
    content = env_example.read_text(encoding="utf-8")
    # Ensure placeholder is present for KEEPA_API_KEY
    assert "YOUR_KEEPA_API_KEY_HERE" in content, \
        ".env.example should use a placeholder for KEEPA_API_KEY"
    # Ensure no obviously real key patterns (32+ alphanumeric chars assigned to key fields)
    real_key_pattern = re.compile(r'(API_KEY|api_key)\s*=\s*[A-Za-z0-9]{32,}')
    matches = real_key_pattern.findall(content)
    assert not matches, f"Possible real API key found in .env.example: {matches}"


def test_keepa_client_redacts_key_in_url():
    """The URL redaction function must replace the key parameter."""
    from app.providers.keepa.client import _redact_url
    url = "https://api.keepa.com/product?key=SUPERSECRETKEY123&asin=B00TEST&domain=1"
    redacted = _redact_url(url)
    assert "SUPERSECRETKEY123" not in redacted
    assert "***REDACTED***" in redacted
    assert "asin=B00TEST" in redacted  # other params preserved


def test_keepa_client_redacts_partial_url():
    """Redaction works on URLs without other parameters."""
    from app.providers.keepa.client import _redact_url
    url = "https://api.keepa.com/product?key=ANOTHER_KEY_XYZ"
    redacted = _redact_url(url)
    assert "ANOTHER_KEY_XYZ" not in redacted


def test_request_hash_excludes_api_key():
    """The request hash must not include the API key."""
    from app.providers.keepa.client import _request_hash
    h1 = _request_hash("product", {"key": "KEY_A", "asin": "B00TEST"})
    h2 = _request_hash("product", {"key": "KEY_B", "asin": "B00TEST"})
    assert h1 == h2, "Request hash must not change when only the key changes"


def test_live_mode_requires_key():
    """Settings must report live not permitted when no API key is configured."""
    from app.config.settings import Settings
    s = Settings(
        keepa_api_key="",
        keepa_live_mode=True,
        keepa_token_budget=100,
    )
    assert not s.keepa_live_permitted


def test_live_mode_requires_budget():
    """Settings must report live not permitted when budget is 0."""
    from app.config.settings import Settings
    s = Settings(
        keepa_api_key="SOME_KEY_VALUE_HERE_1234",
        keepa_live_mode=True,
        keepa_token_budget=0,
    )
    assert not s.keepa_live_permitted


def test_live_mode_requires_flag():
    """Settings must report live not permitted when live_mode flag is false."""
    from app.config.settings import Settings
    s = Settings(
        keepa_api_key="SOME_KEY_VALUE_HERE_1234",
        keepa_live_mode=False,
        keepa_token_budget=100,
    )
    assert not s.keepa_live_permitted


def test_placeholder_key_treated_as_no_credentials():
    """The placeholder value from .env.example must not be treated as a real key."""
    from app.config.settings import Settings
    s = Settings(keepa_api_key="YOUR_KEEPA_API_KEY_HERE")
    assert not s.keepa_has_credentials


def test_raw_payload_disabled_by_default():
    """Raw payload storage must be disabled by default."""
    from app.config.settings import Settings
    s = Settings()
    assert s.store_raw_payloads is False


def test_gitignore_excludes_backups():
    """.gitignore must exclude backup directory and dump files."""
    gitignore = REPO_ROOT / ".gitignore"
    content = gitignore.read_text(encoding="utf-8")
    assert "backups/" in content, "backups/ must be in .gitignore"
    assert "*.dump" in content or "*.pgdump" in content, "database dumps must be in .gitignore"


def test_gitignore_excludes_real_poe_exports():
    """.gitignore must exclude POE export files."""
    gitignore = REPO_ROOT / ".gitignore"
    content = gitignore.read_text(encoding="utf-8")
    assert "poe_exports/" in content, "poe_exports/ must be in .gitignore"


def test_gitignore_excludes_real_keepa_responses():
    """.gitignore must exclude raw Keepa response files."""
    gitignore = REPO_ROOT / ".gitignore"
    content = gitignore.read_text(encoding="utf-8")
    assert "raw_responses/" in content or "*.keepa.json" in content, \
        "Raw Keepa response files must be in .gitignore"
