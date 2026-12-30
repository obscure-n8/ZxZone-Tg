import os
import tempfile
import unittest
from unittest.mock import patch

from bot.core.db_manager import DbManager
from bot.helper.status import package_stats
from bot.helper.uploaders import gdrive_uploader
from bot.modules import direct_leech
from bot.modules import user_settings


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

    def test_gdrive_folder_setting_only_appears_in_mirror_settings(self):
        with patch.object(
            DbManager, "get_user_data", return_value={"gdrive_id": "folder-id"}
        ):
            mirror_text, mirror_markup = user_settings._mirror_ui(123)
            leech_text, leech_markup = user_settings._leech_ui(123)

        self.assertIn("GDrive ID", mirror_text)
        self.assertIn("Drive access still needs", mirror_text)
        self.assertIn(
            "GDrive ID",
            [button.text for row in mirror_markup.inline_keyboard for button in row],
        )
        self.assertNotIn("gdrive_id", leech_text.lower())
        self.assertNotIn(
            "us_gdrive_id_123",
            [button.callback_data for row in leech_markup.inline_keyboard for button in row],
        )

    def test_folder_id_without_drive_credentials_is_reported_as_missing_auth(self):
        with (
            patch.object(gdrive_uploader, "GLOBAL_ACCOUNTS_DIR", "absent-accounts"),
            patch.object(gdrive_uploader, "pick_token", return_value=None),
        ):
            with self.assertRaises(gdrive_uploader.DriveCredentialsMissing) as error:
                gdrive_uploader._build_service(123, {"gdrive_id": "folder-id"})

        self.assertIn("only selects the destination", str(error.exception))


if __name__ == "__main__":
    unittest.main()
