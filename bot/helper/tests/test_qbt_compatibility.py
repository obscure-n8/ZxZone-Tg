import asyncio
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from bot.modules import advanced_leech
from bot.helper.services import qbt_manager


class QbtCompatibilityTest(unittest.TestCase):
    def test_start_does_not_pass_newer_legal_notice_flag(self):
        process = type("Process", (), {"returncode": None})()
        client = type(
            "Client",
            (),
            {
                "app_version": lambda self: "4.2.0",
                "app_set_preferences": lambda self, _preferences: None,
            },
        )()

        async def fake_to_thread(function, *args, **kwargs):
            return function(*args, **kwargs)

        with (
            patch.object(qbt_manager.shutil, "which", return_value="qbt-path"),
            patch.object(qbt_manager, "write_qbt_conf", new=AsyncMock(return_value="profile")),
            patch.object(
                qbt_manager.asyncio,
                "create_subprocess_exec",
                new=AsyncMock(return_value=process),
            ) as start_process,
            patch.object(qbt_manager.qbittorrentapi, "Client", return_value=client),
            patch.object(qbt_manager.asyncio, "to_thread", side_effect=fake_to_thread),
        ):
            asyncio.run(qbt_manager.QbtManager()._start())

        self.assertNotIn("--confirm-legal-notice", start_process.call_args.args)

    def test_non_json_add_response_falls_back_to_torrent_polling(self):
        class Client:
            def __init__(self):
                self.info_calls = 0

            def torrents_info(self):
                self.info_calls += 1
                return []

            def torrents_add(self, **_kwargs):
                raise ValueError("response was 'Ok.'")

        client = Client()

        async def fake_to_thread(function, *args, **kwargs):
            return function(*args, **kwargs)

        async def no_wait(_seconds):
            return None

        with tempfile.TemporaryDirectory() as folder:
            task = {
                "gid": "test",
                "folder": folder,
                "file_name": "test.torrent",
                "cancelled": False,
            }
            with (
                patch.object(advanced_leech.asyncio, "to_thread", side_effect=fake_to_thread),
                patch.object(advanced_leech.asyncio, "sleep", side_effect=no_wait),
            ):
                with self.assertRaisesRegex(
                    RuntimeError, "qBittorrent did not register the torrent"
                ):
                    asyncio.run(
                        advanced_leech._run_qbt_inner(task, client, "magnet:?xt=test")
                    )

        self.assertEqual(client.info_calls, 41)


if __name__ == "__main__":
    unittest.main()
