import os
from pathlib import Path
import re
import unittest
from unittest.mock import patch
from uuid import uuid4

import bcrypt
import mariadb

PASSWORD = "ManageTest123!"
ADMIN, OTHER_ADMIN = 1, 2


@unittest.skipUnless(
    os.getenv("REVIEW_TEST_DB_HOST"),
    "Set REVIEW_TEST_DB_HOST to an isolated MariaDB server to run these tests.",
)
class ManageUsersTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        settings = {
            "DB_HOST": os.environ["REVIEW_TEST_DB_HOST"],
            "DB_PORT": os.getenv("REVIEW_TEST_DB_PORT", "3306"),
            "DB_USER": os.getenv("REVIEW_TEST_DB_USER", "root"),
            "DB_PASSWORD": os.getenv("REVIEW_TEST_DB_PASSWORD", ""),
            "DB_NAME": f"ryp_users_test_{uuid4().hex}",
            "PHP_URL": "",
        }
        cls.server = mariadb.connect(
            host=settings["DB_HOST"], port=int(settings["DB_PORT"]),
            user=settings["DB_USER"], password=settings["DB_PASSWORD"],
            autocommit=True,
        )
        cls.addClassCleanup(cls.server.close)
        cls.database = settings["DB_NAME"]
        cur = cls.server.cursor()
        cur.execute(f"CREATE DATABASE `{cls.database}` CHARACTER SET utf8mb4")
        cls.addClassCleanup(cls.drop_database)
        cur.execute(f"USE `{cls.database}`")

        schema = (Path(__file__).resolve().parents[1] / "sql/tables.sql").read_text()
        schema = re.sub(r"--[^\n]*", "", schema)
        for statement in schema.split(";"):
            if statement.strip():
                cur.execute(statement)

        cls.hash = bcrypt.hashpw(PASSWORD.encode(), bcrypt.gensalt(rounds=4)).decode()
        cur.executemany(
            "INSERT INTO users (user_id, email, username, password_hash, user_type)"
            " VALUES (?, ?, ?, ?, ?)",
            [(ADMIN, "admin@example.com", "admin", cls.hash, "admin"),
             (OTHER_ADMIN, "admin2@example.com", "admin2", cls.hash, "admin")],
        )
        cur.close()

        environment = patch.dict(os.environ, settings)
        environment.start()
        cls.addClassCleanup(environment.stop)
        from flask_app.app import app
        cls.app = app
        config = patch.dict(app.config, TESTING=True, SECRET_KEY="users-test-key")
        config.start()
        cls.addClassCleanup(config.stop)

    @classmethod
    def drop_database(cls):
        cur = cls.server.cursor()
        cur.execute(f"DROP DATABASE `{cls.database}`")
        cur.close()

    def setUp(self):
        self.client = self.app.test_client()


    def add_user(self, status="active"):
        name = f"u{uuid4().hex[:8]}"
        cur = self.server.cursor()
        cur.execute(
            "INSERT INTO users (email, username, password_hash, user_status)"
            " VALUES (?, ?, ?, ?)",
            (f"{name}@example.com", name, self.hash, status),
        )
        user_id = cur.lastrowid
        cur.close()
        return user_id, name

    def status_of(self, user_id):
        cur = self.server.cursor()
        cur.execute("SELECT user_status FROM users WHERE user_id = ?", (user_id,))
        status = cur.fetchone()[0]
        cur.close()
        return status

    def login(self, client, username):
        return client.post("/login", data={"username": username, "password": PASSWORD})

    def logged_in(self, client):
        with client.session_transaction() as s:
            return "user_id" in s

    def set_status(self, user_id, status):
        self.client.get("/admin/users")
        with self.client.session_transaction() as session:
            token = session.get("user_status_csrf_token", "")
        return self.client.post(f"/admin/users/{user_id}/status", data={
            "user_status": status, "csrf_token": token,
        })

    def test_status_changes_require_valid_form_tokens(self):
        user_id, _ = self.add_user()
        self.login(self.client, "admin")
        target = f"/admin/users/{user_id}/status"
        # A direct POST before loading the form also needs to be refused.
        self.assertEqual(self.client.post(target, data={"user_status": "banned"}).status_code, 400)
        html = self.client.get("/admin/users").get_data(as_text=True)
        token = re.search(r'name="csrf_token" value="([^"]+)"', html)
        self.assertIsNotNone(token)
        for value in (None, "", "invalid", "\u00e9"):
            with self.subTest(token=value):
                data = {"user_status": "banned"}
                if value is not None:
                    data["csrf_token"] = value
                response = self.client.post(target, data=data)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(self.status_of(user_id), "active")
        response = self.client.post(target, data={
            "user_status": "banned", "csrf_token": token.group(1),
            "q": "student", "filter": "active",
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.status_of(user_id), "banned")
        self.assertIn("q=student", response.location)
        self.assertIn("status=active", response.location)


    def test_only_admins_reach_the_page(self):
        target, name = self.add_user()
        self.assertEqual(self.client.get("/admin/users").status_code, 302)
        self.login(self.client, name)
        self.assertEqual(self.client.get("/admin/users").status_code, 403)
        self.assertEqual(self.set_status(target, "banned").status_code, 403)
        self.assertEqual(self.status_of(target), "active")

    def test_list_and_filter(self):
        _, active = self.add_user()
        _, banned = self.add_user("banned")
        self.login(self.client, "admin")
        html = self.client.get("/admin/users").get_data(as_text=True)
        self.assertIn(active, html)
        self.assertIn(banned, html)
        html = self.client.get("/admin/users?status=banned").get_data(as_text=True)
        self.assertIn(banned, html)
        self.assertNotIn(active, html)
        html = self.client.get(f"/admin/users?q={active}").get_data(as_text=True)
        self.assertIn(active, html)
        self.assertNotIn(banned, html)


    def test_suspended_and_banned_cannot_log_in(self):
        self.login(self.client, "admin")
        for status in ("suspended", "banned"):
            with self.subTest(status=status):
                user_id, name = self.add_user()
                self.assertEqual(self.set_status(user_id, status).status_code, 302)
                self.assertEqual(self.status_of(user_id), status)
                other = self.app.test_client()
                html = self.login(other, name).get_data(as_text=True)
                self.assertIn(f"This account is {status}", html)
                self.assertFalse(self.logged_in(other))

    def test_reactivated_user_can_log_in(self):
        user_id, name = self.add_user("banned")
        self.login(self.client, "admin")
        self.set_status(user_id, "active")
        self.assertEqual(self.status_of(user_id), "active")
        other = self.app.test_client()
        self.assertEqual(self.login(other, name).status_code, 302)
        self.assertTrue(self.logged_in(other))

    def test_ban_signs_out_a_logged_in_user(self):
        user_id, name = self.add_user()
        other = self.app.test_client()
        self.login(other, name)
        self.assertEqual(other.get("/submit").status_code, 200)
        self.login(self.client, "admin")
        self.set_status(user_id, "banned")
        response = other.get("/submit")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.location)
        self.assertFalse(self.logged_in(other))


    def test_cannot_change_yourself_or_another_admin(self):
        self.login(self.client, "admin")
        for user_id in (ADMIN, OTHER_ADMIN):
            with self.subTest(user_id=user_id):
                self.set_status(user_id, "banned")
                self.assertEqual(self.status_of(user_id), "active")

    def test_invalid_status_and_unknown_user(self):
        user_id, _ = self.add_user()
        self.login(self.client, "admin")
        self.set_status(user_id, "deleted")
        self.assertEqual(self.status_of(user_id), "active")
        self.assertEqual(self.set_status(999999, "banned").status_code, 404)


if __name__ == "__main__":
    unittest.main()
