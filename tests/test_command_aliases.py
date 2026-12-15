import asyncio
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from bot.core.config_manager import ZxConfig
from bot.core.zx_client import ZxClient
from bot.modules import bot_settings, system_stats


class FakeBot:
    def __init__(self):
        self.message_filters = {}
        self.commands = None

    def on_message(self, filter_, **_kwargs):
        def register(handler):
            self.message_filters[handler.__name__] = filter_
            return handler
        return register

    def on_callback_query(self, _filter_):
        return lambda handler: handler

    async def set_bot_commands(self, commands):
        self.commands = commands


class CommandAliasTest(unittest.TestCase):
    def test_shortcuts_share_the_full_command_handlers(self):
        fake_bot = FakeBot()
        original_bot = ZxClient.bot
        ZxClient.bot = fake_bot
        try:
            with patch.object(ZxConfig, "CMD_SUFFIX", ""):
                system_stats.load_system_stats_handlers()
                bot_settings.load_bsetting_handlers()

            expected = {
                "status_cmd": {"status", "s"},
                "auth_cmd": {"auth", "unauth", "a", "ua"},
                "admin_cmd": {"addadmin", "rmadmin", "an", "rm"},
            }
            for handler, names in expected.items():
                self.assertEqual(fake_bot.message_filters[handler].commands, names)
        finally:
            ZxClient.bot = original_bot

    def test_shortcuts_are_not_added_to_botfather_menu(self):
        fake_bot = FakeBot()
        original_bot = ZxClient.bot
        ZxClient.bot = fake_bot
        try:
            with patch.dict(sys.modules, {"uvloop": SimpleNamespace(install=lambda: None)}):
                from bot import main

            with patch.object(ZxConfig, "CMD_SUFFIX", ""), patch.object(
                main, "clear_stale_menu_commands", new=AsyncMock()
            ):
                asyncio.run(main.register_menu_commands())
            command_names = {command.command for command in fake_bot.commands}
            self.assertTrue({"status", "auth", "unauth", "addadmin", "rmadmin"} <= command_names)
            self.assertFalse({"s", "a", "ua", "an", "rm"} & command_names)
        finally:
            ZxClient.bot = original_bot
