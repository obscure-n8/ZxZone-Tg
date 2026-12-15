import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from bot.core.config_manager import ZxConfig
from bot.core.zx_client import ZxClient
from bot.helper.security import security
from bot.helper.security.security import is_authorized
from bot.modules.bot_settings import load_bsetting_handlers


class FakeBot:
    def __init__(self):
        self.handlers = {}

    def on_message(self, _filters, **_kwargs):
        def register(handler):
            self.handlers[handler.__name__] = handler
            return handler
        return register

    def on_callback_query(self, _filters):
        return lambda handler: handler


class GroupAuthorizationTest(unittest.TestCase):
    def test_auth_command_grants_group_members_but_not_private_users(self):
        owner_id = 111222333
        group_id = -1005778474399
        stored = {"auth_chats": []}
        fake_bot = FakeBot()
        original_bot = ZxClient.bot
        ZxClient.bot = fake_bot

        async def record_reply(replies, text):
            replies.append(text)

        async def run_auth():
            replies = []
            message = SimpleNamespace(
                from_user=SimpleNamespace(id=owner_id),
                chat=SimpleNamespace(id=group_id, type="supergroup"),
                command=["auth"],
                reply_to_message=None,
                reply_text=lambda text: record_reply(replies, text),
            )
            await fake_bot.handlers["auth_cmd"](None, message)
            self.assertIn(str(group_id), replies[0])

        try:
            with (
                patch.object(ZxConfig, "OWNER_ID", owner_id),
                patch.object(ZxConfig, "SUDO_USERS", ""),
                patch.object(ZxConfig, "ADMIN_USERS", ""),
                patch.object(ZxConfig, "ALLOWED_GROUPS", ""),
                patch.object(ZxConfig, "AUTHORIZED_CHATS", ""),
                patch.object(ZxConfig, "AUTHORIZED_USERS", ""),
                patch(
                    "bot.helper.security.security.DbManager.get_bot_config",
                    side_effect=lambda: dict(stored),
                ),
                patch(
                    "bot.helper.security.security.DbManager.update_bot_config",
                    side_effect=lambda key, value: stored.update({key: value}),
                ),
                patch(
                    "bot.helper.security.security.DbManager.get_user_data",
                    return_value={},
                ),
            ):
                security._AUTHORIZED_CHAT_IDS.clear()
                load_bsetting_handlers()
                asyncio.run(run_auth())

                self.assertEqual(stored["auth_chats"], [group_id])
                member_group_message = SimpleNamespace(
                    from_user=SimpleNamespace(id=999888777),
                    chat=SimpleNamespace(id=group_id, type="supergroup"),
                )
                member_private_message = SimpleNamespace(
                    from_user=SimpleNamespace(id=999888777),
                    chat=SimpleNamespace(id=999888777, type="private"),
                )
                self.assertTrue(is_authorized(member_group_message))
                self.assertFalse(is_authorized(member_private_message))
        finally:
            security._AUTHORIZED_CHAT_IDS.clear()
            ZxClient.bot = original_bot

    def test_auth_is_available_in_memory_without_database(self):
        group_id = -1005778474399
        message = SimpleNamespace(
            from_user=SimpleNamespace(id=999888777),
            chat=SimpleNamespace(id=group_id, type="supergroup"),
        )
        security._AUTHORIZED_CHAT_IDS.clear()
        try:
            with patch.object(security.DbManager, "db", None):
                security.update_authorized_chat(group_id, True)
                self.assertTrue(is_authorized(message))
        finally:
            security._AUTHORIZED_CHAT_IDS.clear()
