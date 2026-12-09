"""Credentials kept in the current user's system vault, outside configuration and presets."""
from __future__ import annotations

import sys

_GOOGLE_AI_SERVICE = "MilkyDanmaku/GoogleAI"
_GOOGLE_AI_ACCOUNT = "gemini-api-key"


class CredentialStoreError(Exception):
    """A vault operation failed. Do not expose backend exceptions containing credentials."""


def system_vault():
    # Pick native backends explicitly. Optional plaintext keyrings are unsuitable.
    if sys.platform == "win32":
        from keyring.backends.Windows import WinVaultKeyring

        vault = WinVaultKeyring()
        vault.persist = "local machine"
        return vault
    if sys.platform == "darwin":
        from keyring.backends.macOS import Keyring
    else:
        from keyring.backends.SecretService import Keyring
    return Keyring()


def load_google_ai_key() -> str:
    try:
        return system_vault().get_password(_GOOGLE_AI_SERVICE, _GOOGLE_AI_ACCOUNT) or ""
    except Exception:
        raise CredentialStoreError("storage") from None


def save_google_ai_key(key: str) -> None:
    """Replace the existing value in one write. An empty value removes it."""
    try:
        vault = system_vault()
        if key:
            vault.set_password(_GOOGLE_AI_SERVICE, _GOOGLE_AI_ACCOUNT, key)
        elif vault.get_password(_GOOGLE_AI_SERVICE, _GOOGLE_AI_ACCOUNT) is not None:
            vault.delete_password(_GOOGLE_AI_SERVICE, _GOOGLE_AI_ACCOUNT)
    except Exception:
        raise CredentialStoreError("storage") from None
