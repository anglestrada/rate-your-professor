"""Review-page integration tests using a temporary database on real MariaDB."""

from html.parser import HTMLParser
import os
from pathlib import Path
import re
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import bcrypt
import mariadb


class Links(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.links = {}
        self.href = None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.href = dict(attrs).get("href")

    def handle_data(self, data):
        if self.href and data.strip():
            self.links[data.strip()] = self.href

    def handle_endtag(self, tag):
        if tag == "a":
            self.href = None


@unittest.skipUnless(
    os.getenv("REVIEW_TEST_DB_HOST"),
    "Set REVIEW_TEST_DB_HOST to an isolated MariaDB server to run these tests.",
)
class ReviewPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        settings = {
            "DB_HOST": os.environ["REVIEW_TEST_DB_HOST"],
            "DB_PORT": os.getenv("REVIEW_TEST_DB_PORT", "3306"),
            "DB_USER": os.getenv("REVIEW_TEST_DB_USER", "root"),
            "DB_PASSWORD": os.getenv("REVIEW_TEST_DB_PASSWORD", ""),
            "DB_NAME": f"ryp_review_test_{uuid4().hex}",
            "PHP_URL": "",
        }
        cls.server = mariadb.connect(
            host=settings["DB_HOST"], port=int(settings["DB_PORT"]),
            user=settings["DB_USER"], password=settings["DB_PASSWORD"],
        )
        cls.addClassCleanup(cls.server.close)
        cls.database = settings["DB_NAME"]
        cur = cls.server.cursor()
        cur.execute(f"CREATE DATABASE `{cls.database}` CHARACTER SET utf8mb4")
        cls.addClassCleanup(cls.drop_database)
        cur.execute(f"USE `{cls.database}`")

        # tables.sql contains table DDL; load it only into our new test database.
        schema = (Path(__file__).resolve().parents[1] / "sql/tables.sql").read_text()
        schema = re.sub(r"--[^\n]*", "", schema)
        for statement in schema.split(";"):
            if statement.strip():
                cur.execute(statement)

        cur.execute("INSERT INTO department VALUES (1, 'TEST', 'Test department')")
        cur.execute("INSERT INTO professor VALUES (1, 1, 'Test', 'Professor', NULL)")
        cur.execute("INSERT INTO course VALUES (1, 1, 'TEST', '101', 'Test course')")
        cur.execute("INSERT INTO term VALUES (1, 'Fall', 2026)")
        cur.execute("INSERT INTO teaching VALUES (1, 1, 1, 1, 'In-Person')")
        password_hash = bcrypt.hashpw(b"ReviewTest123!", bcrypt.gensalt(rounds=4)).decode()
        cur.executemany(
            "INSERT INTO users (user_id, email, username, password_hash) VALUES (?, ?, ?, ?)",
            [(n, f"student{n}@example.com", f"student{n}", password_hash) for n in (1, 2, 3)],
        )
        cur.executemany(
            "INSERT INTO content (content_id, user_id, content_type, body, status) VALUES (?, 1, ?, ?, ?)",
            [(1, 'review', 'Helpful <script>alert(1)</script>', 'visible'),
             (2, 'review', 'Hidden review', 'hidden'),
             (3, 'review', 'Removed review', 'removed'),
             (4, 'review', 'Empty review', 'visible'),
             (10, 'comment', 'Visible comment', 'visible'),
             (11, 'comment', 'Hidden comment', 'hidden'),
             (12, 'comment', 'Removed comment', 'removed'),
             (13, 'comment', 'Visible reply', 'visible')],
        )
        cur.executemany(
            "INSERT INTO review (review_id, teaching_id, rating, difficulty, would_retake) VALUES (?, 1, 5, 2, 1)",
            [(n,) for n in (1, 2, 3, 4)],
        )
        cur.executemany(
            "INSERT INTO comment VALUES (?, 1, ?)",
            [(10, None), (11, None), (12, None), (13, 10)],
        )
        cur.execute("INSERT INTO tag VALUES (1, 'Clear'), (2, 'Helpful')")
        cur.execute("INSERT INTO review_tag VALUES (1, 1), (1, 2)")
        cur.executemany(
            "INSERT INTO vote (content_id, user_id, value) VALUES (1, ?, ?)",
            [(1, 1), (2, 1), (3, -1)],
        )
        cls.server.commit()
        cur.close()

        environment = patch.dict(os.environ, settings)
        environment.start()
        cls.addClassCleanup(environment.stop)
        from flask_app.app import app
        cls.app = app
        config = patch.dict(app.config, TESTING=True, SECRET_KEY="review-page-test-key")
        config.start()
        cls.addClassCleanup(config.stop)

    @classmethod
    def drop_database(cls):
        cur = cls.server.cursor()
        cur.execute(f"DROP DATABASE `{cls.database}`")
        cur.close()

    def setUp(self):
        self.client = self.app.test_client()

    def test_public_review_details_and_score(self):
        response = self.client.get("/review/1")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        for text in ("Test Professor", "TEST 101: Test course", "Fall 2026",
                     "Rating: 5/5", "Difficulty: 2/5", "Tags: Clear, Helpful", "Score: 1"):
            self.assertIn(text, html)
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<script>", html)

    def test_unavailable_reviews_return_404(self):
        for review_id in (2, 3, 999999):
            with self.subTest(review_id=review_id):
                response = self.client.get(f"/review/{review_id}")
                self.assertEqual(response.status_code, 404)

    def test_only_visible_comments_are_shown(self):
        html = self.client.get("/review/1").get_data(as_text=True)
        for text in ("Visible comment", "Visible reply"):
            self.assertIn(text, html)
        for text in ("Hidden comment", "Removed comment"):
            self.assertNotIn(text, html)

    def test_review_without_tags_votes_or_comments(self):
        response = self.client.get("/review/4")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn("Score: 0", html)
        self.assertIn("No comments yet.", html)
        self.assertNotIn("Tags:", html)

    def test_actions_lead_to_login_and_return_to_review(self):
        html = self.client.get("/review/1").get_data(as_text=True)
        links = Links(html).links
        for label in ("Vote", "Reply", "Report"):
            with self.subTest(action=label):
                target = urlsplit(links[label])
                self.assertEqual(target.path, "/login")
                self.assertEqual(parse_qs(target.query)["next"], ["/review/1"])
                self.assertEqual(self.client.get(links[label]).status_code, 200)
        response = self.client.post(links["Vote"], data={
            "username": "student1", "password": "ReviewTest123!", "next": "/review/1",
        }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.request.path, "/review/1")
        self.assertIn("Logged in as student1", response.get_data(as_text=True))

    def test_php_back_link_is_optional(self):
        self.assertNotIn("Back to professor", self.client.get("/review/1").get_data(as_text=True))
        with patch.dict(os.environ, PHP_URL="https://example.com/ryp/"):
            html = self.client.get("/review/1").get_data(as_text=True)
        self.assertEqual(
            Links(html).links["← Back to professor"],
            "https://example.com/ryp/professorpage.php?id=1",
        )

    def test_new_review_requires_login(self):
        for method in ("GET", "POST"):
            with self.subTest(method=method):
                response = self.client.open("/review/new", method=method)
                self.assertEqual(response.status_code, 302)
                target = urlsplit(response.location)
                self.assertEqual(target.path, "/login")
                self.assertEqual(parse_qs(target.query)["next"], ["/review/new"])

    def test_new_review_form_loads_classes_and_tags(self):
        response = self.client.post("/login?next=/review/new", data={
            "username": "student1", "password": "ReviewTest123!", "next": "/review/new",
        }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.request.path, "/review/new")
        html = response.get_data(as_text=True)
        self.assertIn('action="/review/new"', html)
        self.assertIn('value="1">Test Professor — TEST 101: Test course — Fall 2026', html)
        self.assertIn('name="tags" value="1"> Clear', html)
        self.assertIn('name="tags" value="2"> Helpful', html)
        self.assertIn('<button type="submit" disabled>', html)

    def test_new_review_post_does_not_save_yet(self):
        with self.client.session_transaction() as session:
            session["user_id"] = 1
            session["username"] = "student1"
        cur = self.server.cursor()
        cur.execute("SELECT COUNT(*) FROM content")
        before = cur.fetchone()[0]
        response = self.client.post("/review/new", data={
            "teaching_id": "1", "body": "This must not be saved yet.",
            "rating": "5", "difficulty": "2", "would_retake": "1", "tags": ["1"],
        })
        self.assertEqual(response.status_code, 501)
        self.assertIn("Nothing entered here will be saved.", response.get_data(as_text=True))
        self.server.rollback()  # Read a fresh snapshot after the request.
        cur.execute("SELECT COUNT(*) FROM content")
        self.assertEqual(cur.fetchone()[0], before)
        cur.close()


if __name__ == "__main__":
    unittest.main()
