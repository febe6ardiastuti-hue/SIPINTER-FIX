import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path

import database as db
from streamlit.testing.v1 import AppTest


ROOT = Path(__file__).resolve().parents[1]
APP_PATH = ROOT / "app.py"
SOURCE_DB_PATH = ROOT / "perpustakaan.db"
LIBRARY_TABLES = ("buku", "peminjam", "transaksi", "pengaturan")


class AuthenticationTests(unittest.TestCase):
    def setUp(self):
        self.original_db_path = db.DB_PATH
        self.temp_dir = tempfile.TemporaryDirectory()
        self.test_db_path = Path(self.temp_dir.name) / "perpustakaan.db"
        shutil.copy2(SOURCE_DB_PATH, self.test_db_path)
        db.DB_PATH = self.test_db_path
        conn = sqlite3.connect(self.test_db_path)
        try:
            conn.execute("DROP TABLE IF EXISTS pengguna")
        finally:
            conn.close()
        db.inisialisasi()

    def tearDown(self):
        db.DB_PATH = self.original_db_path
        self.temp_dir.cleanup()

    def test_password_hash_and_authentication(self):
        password = "Password Aman # 2026"
        user = db.buat_admin_awal("admin.testing", password)
        stored_hash = db.q(
            "SELECT password_hash FROM pengguna WHERE id=?", (user["id"],)
        )[0]["password_hash"]

        self.assertNotIn(password, stored_hash)
        self.assertTrue(stored_hash.startswith("pbkdf2_sha256$"))
        self.assertTrue(db.verify_password(password, stored_hash))
        self.assertFalse(db.verify_password("password salah", stored_hash))
        self.assertEqual(
            db.autentikasi_pengguna("ADMIN.TESTING", password),
            {"id": user["id"], "username": "admin.testing", "role": "admin"},
        )
        self.assertIsNone(db.autentikasi_pengguna("admin.testing", "password salah"))

    def test_initial_admin_can_only_be_created_once(self):
        db.buat_admin_awal("admin.testing", "Password Aman # 2026")
        with self.assertRaises(ValueError):
            db.buat_admin_awal("admin.kedua", "Password Aman # 2027")
        self.assertEqual(db.jumlah_pengguna(), 1)

    def test_legacy_database_migration_preserves_library_data(self):
        conn = sqlite3.connect(self.test_db_path)
        try:
            conn.execute("DROP TABLE pengguna")
            before = {
                table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                for table in LIBRARY_TABLES
            }
        finally:
            conn.close()

        db.inisialisasi()

        after = {
            table: db.q(f"SELECT COUNT(*) AS jumlah FROM {table}")[0]["jumlah"]
            for table in LIBRARY_TABLES
        }
        self.assertEqual(after, before)
        self.assertEqual(db.jumlah_pengguna(), 0)

    def test_login_logout_and_sessions_are_isolated(self):
        admin = AppTest.from_file(str(APP_PATH)).run()
        self.assertFalse(admin.exception)
        self.assertFalse(any(button.key == "nav_dash" for button in admin.button))
        self.assertTrue(any(item.label == "Username" for item in admin.text_input))

        admin.text_input(key="setup_username").set_value("admin.testing")
        admin.text_input(key="setup_password").set_value("Password Aman # 2026")
        admin.text_input(key="setup_password_confirmation").set_value(
            "Password Aman # 2026"
        )
        admin.form_submit_button[0].click().run()
        self.assertEqual(admin.session_state["pengguna_login"]["role"], "admin")

        admin.button(key="nav_Pengguna").click().run()
        admin.text_input(key="user_new_username").set_value("petugas.testing")
        admin.text_input(key="user_new_password").set_value("Password Petugas # 2026")
        admin.text_input(key="user_new_password_confirmation").set_value(
            "Password Petugas # 2026"
        )
        admin.form_submit_button[0].click().run()
        self.assertEqual(db.jumlah_pengguna(), 2)

        petugas = AppTest.from_file(str(APP_PATH)).run()
        self.assertFalse(petugas.exception)
        self.assertFalse(any(button.key == "nav_dash" for button in petugas.button))
        petugas.text_input(key="login_username").set_value("petugas.testing")
        petugas.text_input(key="login_password").set_value("password salah")
        petugas.form_submit_button[0].click().run()
        self.assertIsNone(petugas.session_state.get("pengguna_login"))
        self.assertFalse(any(button.key == "nav_dash" for button in petugas.button))
        self.assertTrue(any("Username atau password salah" in item.value for item in petugas.error))

        petugas.text_input(key="login_password").set_value("Password Petugas # 2026")
        petugas.form_submit_button[0].click().run()
        self.assertEqual(petugas.session_state["pengguna_login"]["role"], "petugas")
        self.assertTrue(any(button.key == "nav_dash" for button in petugas.button))
        self.assertFalse(any(button.key == "nav_Pengguna" for button in petugas.button))

        petugas.session_state["halaman"] = "Pengguna"
        petugas.run()
        self.assertEqual(petugas.session_state["halaman"], "Dashboard")
        self.assertFalse(any(title.value == "Pengelolaan Pengguna" for title in petugas.title))

        admin.button(key="logout_button").click().run()
        self.assertIsNone(admin.session_state.get("pengguna_login"))
        self.assertFalse(any(button.key == "nav_dash" for button in admin.button))
        self.assertEqual(petugas.session_state["pengguna_login"]["role"], "petugas")

        petugas.button(key="logout_button").click().run()
        self.assertIsNone(petugas.session_state.get("pengguna_login"))
        self.assertFalse(any(button.key == "nav_dash" for button in petugas.button))


if __name__ == "__main__":
    unittest.main()
