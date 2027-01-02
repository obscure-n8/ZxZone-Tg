import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from bot.core.config_manager import ZxConfig
from bot.core.db_manager import DbManager
from bot.core.zx_client import ZxClient
from bot.modules import basic, user_settings


class FakeBot:
    def __init__(self):
        self.handlers = {}

    def on_message(self, _filters, **_kwargs):
        def register(handler):
            self.handlers[handler.__name__] = handler
            return handler
        return register


class SettingsStartUiTest(unittest.TestCase):
    def test_usetting_summary_shows_only_user_dc_and_effective_split_size(self):
        user = SimpleNamespace(id=123, mention="TestUser")
        with (
            patch.object(DbManager, "get_user_data", return_value={"leech_dest": -10012345}),
            patch.object(user_settings, "split_size", return_value=2097152000),
        ):
            text, _markup = user_settings.build_usetting_ui(user)

        self.assertIn("User : TestUser", text)
        self.assertIn("DC : <code>-10012345</code>", text)
        self.assertIn("Split Size : <code>1.95 GB</code>", text)
        self.assertNotIn("Mirror Prefix", text)
        self.assertNotIn("Upload As", text)
        self.assertNotIn("Thumbnail", text)

    def test_usetting_summary_formats_premium_split_size(self):
        user = SimpleNamespace(id=123, mention="TestUser")
        with (
            patch.object(DbManager, "get_user_data", return_value={}),
            patch.object(user_settings, "split_size", return_value=4194304000),
        ):
            text, _markup = user_settings.build_usetting_ui(user)

        self.assertIn("DC : <code>Default</code>", text)
        self.assertIn("Split Size : <code>3.91 GB</code>", text)

    def test_start_greeting_is_bold_and_has_repo_and_team_buttons(self):
        fake_bot = FakeBot()
        original_bot = ZxClient.bot
        ZxClient.bot = fake_bot
        replies = []

        async def reply_text(text, **kwargs):
            replies.append((text, kwargs))

        message = SimpleNamespace(
            from_user=SimpleNamespace(mention="TestUser"),
            reply_text=reply_text,
        )
        try:
            with patch.object(ZxConfig, "CMD_SUFFIX", ""):
                basic.load_basic_handlers()
            asyncio.run(fake_bot.handlers["start_cmd"](None, message))
        finally:
            ZxClient.bot = original_bot

        text, kwargs = replies[0]
        self.assertIn("<b>User : TestUser</b>", text)
        self.assertIn("<b>Hello! I am ZxZone", text)
        self.assertIn("<b>Type /help to unlock the full command list.</b>", text)
        buttons = kwargs["reply_markup"].inline_keyboard[0]
        self.assertEqual([(button.text, button.url) for button in buttons], [
            ("Repo", "https://github.com/obscure-n8/ZxZone-Tg"),
            ("Team", "https://t.me/teamzxzoneupdatesofficial"),
        ])


if __name__ == "__main__":
    unittest.main()
