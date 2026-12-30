import os
import tempfile
import unittest
from unittest.mock import patch

from bot.core.db_manager import DbManager
from bot.helper.status import package_stats
from bot.modules import direct_leech


class UserSettingsAndStatsTest(unittest.TestCase):
    def test_user_settings_are_merged_and_persist_without_mongodb(self):
        with tempfile.TemporaryDirectory() as directory:
            db_path = os.path.join(directory, "user_files", "settings.sqlite3")
            with patch.object(DbManager, "db", None), patch(
                "bot.core.db_manager.USER_SETTINGS_DB_PATH", db_path
            ):
                DbManager.update_user_data(123, {"gdrive_id": "folder-id"})
                DbManager.update_user_data(123, {"mirror_prefix": "archive"})

                self.assertEqual(
                    DbManager.get_user_data(123),
                    {"gdrive_id": "folder-id", "mirror_prefix": "archive"},
                )
                self.assertEqual(DbManager.get_user_data(456), {})

                DbManager.reset_user_data(123)
                self.assertEqual(DbManager.get_user_data(123), {})

    def test_package_stats_shows_wzgram_name(self):
        with patch.object(
            package_stats, "get_package_versions", return_value={"Wzgram": "1.2.3"}
        ):
            text = package_stats.package_stats_text()

        self.assertIn("<b>Wzgram:</b>", text)
        self.assertNotIn("ZxZonegram", text)

    def test_rclone_config_counts_as_drive_auth_for_mirror(self):
        with tempfile.TemporaryDirectory() as directory:
            user_files = os.path.join(directory, "user_files")
            os.makedirs(os.path.join(user_files, "123"))
            with open(os.path.join(user_files, "123", "rclone.conf"), "w") as config:
                config.write("[drive]\ntype = drive\n")
            absent = os.path.join(directory, "absent")
            with (
                patch.object(direct_leech, "USER_FILES_DIR", user_files),
                patch.object(direct_leech, "user_token_path", return_value=absent),
                patch.object(direct_leech, "GLOBAL_TOKEN", absent),
                patch.object(direct_leech, "ROOT_TOKEN", absent),
                patch.object(direct_leech, "GLOBAL_ACCOUNTS_DIR", absent),
            ):
                self.assertTrue(direct_leech._mirror_configured(123))


if __name__ == "__main__":
    unittest.main()
