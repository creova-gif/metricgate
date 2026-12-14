"""Graceful Open-Core Enterprise License Guard (OSS core runs cleanly without ee/)."""
import os


def has_enterprise_license() -> bool:
    key = os.getenv("SORVEX_LICENSE_KEY", "").strip()
    return key.startswith("svx_ent_") and len(key) >= 24
