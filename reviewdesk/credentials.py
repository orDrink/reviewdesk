"""Resolve model keys without storing them in the ReviewDesk database."""

import os
from pathlib import Path
from urllib.parse import urlsplit

import yaml


DEEPSEEK_ENV = "DEEPSEEK_API_KEY"
MAX_CREDENTIAL_BYTES = 256 * 1024


def official_deepseek(provider: str, base_url: str) -> bool:
    endpoint = urlsplit(base_url)
    return (provider == "deepseek" and endpoint.scheme == "https" and endpoint.hostname == "api.deepseek.com"
            and endpoint.port in {None, 443} and endpoint.path in {"", "/v1"})


def _key(value) -> str:
    return value.strip() if isinstance(value, str) else ""


def _environment_key(name: str) -> str:
    value = _key(os.environ.get(name))
    if value or os.name != "nt":
        return value

    import winreg

    locations = (
        (winreg.HKEY_CURRENT_USER, "Environment"),
        (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
    )
    for root, path in locations:
        try:
            with winreg.OpenKey(root, path) as registry:
                value = _key(winreg.QueryValueEx(registry, name)[0])
        except OSError:
            continue
        if value:
            return value
    return ""


def _harness_key() -> str:
    home = Path(os.environ.get("DSH_HOME") or Path.home() / ".dsh").expanduser()
    try:
        with (home / ".credentials.yaml").open("rb") as stream:
            raw = stream.read(MAX_CREDENTIAL_BYTES + 1)
        if len(raw) > MAX_CREDENTIAL_BYTES:
            return ""
        document = yaml.safe_load(raw)
    except (OSError, ValueError, RecursionError, yaml.YAMLError):
        return ""
    if not isinstance(document, dict) or document.get("version") != 1:
        return ""
    refs = document.get("refs")
    return _key(refs.get(DEEPSEEK_ENV)) if isinstance(refs, dict) else ""


def resolve_api_key(config: dict) -> tuple[str, str]:
    direct = _key(config.get("api_key"))
    if direct:
        return direct, "direct"
    name = config.get("api_key_env") or ""
    if name:
        value = _environment_key(name)
        if value:
            return value, "environment"

    if name in {"", DEEPSEEK_ENV} and official_deepseek(config["provider"], config["base_url"]):
        value = _harness_key()
        if value:
            return value, "harness"
    return "", "missing"
