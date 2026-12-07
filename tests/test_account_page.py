import os
from pathlib import Path
import re
import unittest
from unittest.mock import patch
from uuid import uuid4

import mariadb

ME, OTHER = 1, 2


@unittest.skipUnless(
    os.getenv("REVIEW_TEST_DB_HOST"),
    "Set REVIEW_TEST_DB_HOST to an isolated MariaDB server to run these tests.",
)
class AccountPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        settings = {
            "DB_HOST": os.environ["REVIEW_TEST_DB_HOST"],
            "DB_PORT": os.getenv("REVIEW_TEST_DB_PORT", "3306"),
            "DB_USER": os.getenv("REVIEW_TEST_DB_USER", "root"),
            "DB_PASSWORD": os.getenv("REVIEW_TEST_DB_PASSWORD", ""),
            "DB_NAME": f"ryp_account_test_{uuid4().hex}",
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

        cur.execute("INSERT INTO department VALUES (1, 'CMPS', 'Computer Science')")
        cur.execute("INSERT INTO professor VALUES (1, 1, 'Ada', 'Lovelace', NULL),"
                    " (2, 1, 'Alan', 'Turing', NULL)")
        cur.execute("INSERT INTO course VALUES (1, 1, 'CMPS', '3420', 'Database Systems')")
        cur.execute("INSERT INTO term VALUES (1, 'Fall', 2026)")
        cur.execute("INSERT INTO teaching VALUES (1, 1, 1, 1, 'In-Person'),"
                    " (2, 2, 1, 1, 'In-Person')")
        cur.execute(
            "INSERT INTO users (user_id, email, username, password_hash, class_year)"
            " VALUES (1, 'me@example.com', 'me', 'x', 'Senior'),"
            "        (2, 'other@example.com', 'other', 'x', NULL)"
        )
        cur.executemany(
            "INSERT INTO content (content_id, user_id, content_type, body, status)"
            " VALUES (?, ?, ?, ?, ?)",
            [(1, ME, "review", "My visible review", "visible"),
             (2, ME, "review", "My hidden review", "hidden"),
             (3, OTHER, "review", "Their review", "visible"),
             (4, OTHER, "review", "Their hidden review", "hidden"),
             (10, ME, "comment", "My comment", "visible"),
             (11, ME, "comment", "My comment on a hidden review", "visible"),
             (12, OTHER, "comment", "Their comment", "visible")],
        )
        cur.executemany(
            "INSERT INTO review (review_id, teaching_id, rating, difficulty, would_retake)"
            " VALUES (?, ?, 4, 3, 1)",
            [(1, 1), (2, 2), (3, 2), (4, 1)],
        )
        cur.executemany("INSERT INTO comment VALUES (?, ?, NULL)",
                        [(10, 3), (11, 4), (12, 1)])
        cur.execute(
            "INSERT INTO submission (user_id, submission_type, submitted_prof_name,"
            " status, reject_reason, reviewed_at) VALUES"
            " (1, 'professor', 'Grace Hopper', 'rejected', 'Not at CSUB', NOW()),"
            " (2, 'professor', 'Someone Else', 'pending', NULL, NULL)"
        )
        cur.close()

        environment = patch.dict(os.environ, settings)
        environment.start()
        cls.addClassCleanup(environment.stop)
        from flask_app.app import app
        cls.app = app
        config = patch.dict(app.config, TESTING=True, SECRET_KEY="account-test-key")
        config.start()
        cls.addClassCleanup(config.stop)

    @classmethod
    def drop_database(cls):
        cur = cls.server.cursor()
        cur.execute(f"DROP DATABASE `{cls.database}`")
        cur.close()

    def setUp(self):
        self.client = self.app.test_client()

    def login(self, user_id):
        with self.client.session_transaction() as s:
            s["user_id"] = user_id
            s["user_type"] = "user"
            s["username"] = "me" if user_id == ME else "other"

    def page(self):
        response = self.client.get("/account")
        self.assertEqual(response.status_code, 200)
        return response.get_data(as_text=True)

    def test_logged_out_goes_to_login(self):
        response = self.client.get("/account")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login?next=/account", response.location)

    def test_shows_only_my_content(self):
        self.login(ME)
        html = self.page()
        for text in ("me@example.com", "Senior", "My visible review", "My hidden review",
                     "My comment", "Grace Hopper", "Not at CSUB"):
            self.assertIn(text, html)
        for text in ("Their review", "Their hidden review", "Their comment",
                     "Someone Else", "other@example.com"):
            self.assertNotIn(text, html)

    def test_links_to_visible_reviews_only(self):
        self.login(ME)
        html = self.page()
        self.assertIn('href="/review/1"', html)
        self.assertIn('href="/review/3"', html)
        self.assertNotIn('href="/review/2"', html)
        self.assertNotIn('href="/review/4"', html)
        self.assertIn("hidden by a moderator", html)

    def test_empty_account(self):
        cur = self.server.cursor()
        cur.execute("INSERT INTO users (user_id, email, username, password_hash)"
                    " VALUES (3, 'new@example.com', 'new', 'x')")
        cur.close()
        self.login(3)
        html = self.page()
        self.assertIn("You haven't written any reviews yet.", html)
        self.assertIn("You haven't commented on any reviews yet.", html)
        self.assertIn("No requests.", html)

    def test_browse_link_needs_php_url(self):
        self.assertNotIn("Browse professors", self.client.get("/login").get_data(as_text=True))
        with patch.dict(os.environ, PHP_URL="https://example.com/ryp/"):
            html = self.client.get("/login").get_data(as_text=True)
        self.assertIn('<a href="https://example.com/ryp/">Browse professors</a>', html)


if __name__ == "__main__":
    unittest.main()
