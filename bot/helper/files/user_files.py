"""Absolute locations of uploaded files.

wzgram resolves relative download paths against bot/ (the folder of main.py), not
the working directory, so every path handed to it must be absolute.
"""
import os
import shutil

USER_FILES_DIR = os.path.abspath("user_files")
THUMB_DIR = os.path.abspath("thumbnails")
GLOBAL_TOKEN = os.path.join(USER_FILES_DIR, "global", "Token.pickle")  # set via /bsetting
ROOT_TOKEN = os.path.abspath("token.pickle")
GLOBAL_ACCOUNTS_DIR = os.path.abspath("accounts")
GLOBAL_ACCOUNTS_ZIP = os.path.abspath("accounts.zip")

_BOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def user_token_path(uid: int) -> str:
    return os.path.join(USER_FILES_DIR, str(uid), "Token.pickle")


def _rescue_misplaced_uploads():
    """Move files that older versions saved under bot/ to where they are looked up."""
    for folder, target in (("user_files", USER_FILES_DIR), ("thumbnails", THUMB_DIR)):
        legacy = os.path.join(_BOT_DIR, folder)
        for root, _dirs, files in os.walk(legacy):
            for name in files:
                source = os.path.join(root, name)
                destination = os.path.join(target, os.path.relpath(source, legacy))
                if not os.path.exists(destination):
                    os.makedirs(os.path.dirname(destination), exist_ok=True)
                    shutil.move(source, destination)


os.makedirs(USER_FILES_DIR, exist_ok=True)
os.makedirs(THUMB_DIR, exist_ok=True)
_rescue_misplaced_uploads()
