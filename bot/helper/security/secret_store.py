"""Local-key encryption for user-hosting credentials stored in MongoDB."""
import os
from cryptography.fernet import Fernet, InvalidToken

from bot.helper.files.user_files import USER_FILES_DIR


_KEY_PATH = os.path.join(USER_FILES_DIR, ".clink-credentials.key")


def _fernet():
    os.makedirs(USER_FILES_DIR, exist_ok=True)
    try:
        descriptor = os.open(_KEY_PATH, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        pass
    else:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(Fernet.generate_key())
    with open(_KEY_PATH, "rb") as stream:
        key = stream.read().strip()
    try:
        return Fernet(key)
    except (ValueError, TypeError) as exc:
        raise RuntimeError(f"Invalid converter credential encryption key: {exc}") from exc


def encrypt_secret(value: str) -> str:
    return _fernet().encrypt(value.encode("utf-8")).decode("ascii")


def decrypt_secret(value: str) -> str:
    if not value:
        return ""
    try:
        return _fernet().decrypt(value.encode("ascii")).decode("utf-8")
    except (InvalidToken, UnicodeError, ValueError) as exc:
        raise RuntimeError("Could not decrypt saved converter credential.") from exc
