import os
from pathlib import Path
import re
import unittest
from unittest.mock import patch
from uuid import uuid4

import mariadb

ADMIN, STUDENT = 1, 2


@unittest.skipUnless(
    os.getenv("REVIEW_TEST_DB_HOST"),
    "Set REVIEW_TEST_DB_HOST to an isolated MariaDB server to run these tests.",
)
class AdminDashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        settings = {
            "DB_HOST": os.environ["REVIEW_TEST_DB_HOST"],
            "DB_PORT": os.getenv("REVIEW_TEST_DB_PORT", "3306"),
            "DB_USER": os.getenv("REVIEW_TEST_DB_USER", "root"),
            "DB_PASSWORD": os.getenv("REVIEW_TEST_DB_PASSWORD", ""),
            "DB_NAME": f"ryp_admin_test_{uuid4().hex}",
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

        for name in ("tables.sql", "views.sql"):
            schema = (Path(__file__).resolve().parents[1] / "sql" / name).read_text()
            schema = re.sub(r"--[^\n]*", "", schema)
            for statement in schema.split(";"):
                if statement.strip():
                    cur.execute(statement)

        cur.executemany(
            "INSERT INTO users (user_id, email, username, password_hash, user_type, user_status)"
            " VALUES (?, ?, ?, 'x', ?, ?)",
            [(1, "admin@example.com", "admin", "admin", "active"),
             (2, "s2@example.com", "s2", "user", "active"),
             (3, "s3@example.com", "s3", "user", "suspended"),
             (4, "s4@example.com", "s4", "user", "banned"),
             (5, "s5@example.com", "s5", "user", "banned")],
        )
        cur.execute(
            "INSERT INTO submission (user_id, submission_type, submitted_prof_name,"
            " status, reject_reason, reviewed_at) VALUES"
            " (2, 'professor', 'Grace Hopper', 'pending', NULL, NULL),"
            " (2, 'professor', 'Alan Turing', 'pending', NULL, NULL),"
            " (2, 'professor', 'Ada Lovelace', 'pending', NULL, NULL),"
            " (2, 'professor', 'Nobody', 'rejected', 'Not at CSUB', NOW())"
        )
        cur.execute("INSERT INTO content (content_id, user_id, content_type, body)"
                    " VALUES (1, 2, 'comment', 'Hello')")
        cur.execute(
            "INSERT INTO report (reporter_id, content_id, reason, resolved_at) VALUES"
            " (2, 1, 'spam', NULL), (2, 1, 'other', NOW())"
        )
        cur.close()

        environment = patch.dict(os.environ, settings)
        environment.start()
        cls.addClassCleanup(environment.stop)
        from flask_app.app import app
        cls.app = app
        config = patch.dict(app.config, TESTING=True, SECRET_KEY="admin-test-key")
        config.start()
        cls.addClassCleanup(config.stop)

    @classmethod
    def drop_database(cls):
        cur = cls.server.cursor()
        cur.execute(f"DROP DATABASE `{cls.database}`")
        cur.close()

    def setUp(self):
        self.client = self.app.test_client()

    def login(self, user_id, user_type):
        with self.client.session_transaction() as s:
            s["user_id"] = user_id
            s["user_type"] = user_type
            s["username"] = "admin" if user_id == ADMIN else "s2"

    def test_only_admins_reach_the_page(self):
        response = self.client.get("/admin")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login?next=/admin", response.location)
        self.login(STUDENT, "user")
        self.assertEqual(self.client.get("/admin").status_code, 403)

    def test_counts_and_links(self):
        self.login(ADMIN, "admin")
        response = self.client.get("/admin")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        for text in ("3 pending", "1 open on 1 posts", "5 total", "1 suspended", "2 banned"):
            self.assertIn(text, html)
        for link in ("/admin/submissions", "/admin/reports", "/admin/users",
                     "/admin/users?status=suspended", "/admin/users?status=banned"):
            self.assertIn(f'href="{link}"', html)

    def test_nav_link_is_admin_only(self):
        self.login(STUDENT, "user")
        self.assertNotIn('href="/admin"', self.client.get("/account").get_data(as_text=True))
        self.login(ADMIN, "admin")
        self.assertIn('<a href="/admin">Admin</a>', self.client.get("/account").get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
