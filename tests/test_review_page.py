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
from markupsafe import escape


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
            self.links.setdefault(data.strip(), self.href)

    def handle_endtag(self, tag):
        if tag == "a":
            self.href = None


class CommentNesting(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.parents = {}
        self.text = {}
        self.buttons = {}
        self.stack = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if tag == "li":
            comment_id = dict(attrs).get("id", "")
            if comment_id.startswith("comment-"):
                self.text[comment_id] = []
                self.buttons[comment_id] = []
                self.parents[comment_id] = next(
                    (parent for parent in reversed(self.stack) if parent.startswith("comment-")), None,
                )
            self.stack.append(comment_id)
        elif tag == "button":
            comment_id = self.current_comment()
            if comment_id:
                self.buttons[comment_id].append(dict(attrs))

    def current_comment(self):
        return next((parent for parent in reversed(self.stack) if parent.startswith("comment-")), None)

    def handle_data(self, data):
        comment_id = self.current_comment()
        if comment_id:
            self.text[comment_id].append(data)

    def handle_endtag(self, tag):
        if tag == "li" and self.stack:
            self.stack.pop()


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
        cur.execute(
            "INSERT INTO users (user_id, email, username, password_hash, user_type) "
            "VALUES (4, 'admin@example.com', 'moderator', ?, 'admin')",
            (password_hash,),
        )
        cur.executemany(
            "INSERT INTO content (content_id, user_id, content_type, body, status) VALUES (?, 1, ?, ?, ?)",
            [(1, 'review', 'Helpful <script>alert(1)</script>', 'visible'),
             (2, 'review', 'Hidden review', 'hidden'),
             (3, 'review', 'Removed review', 'removed'),
             (4, 'review', 'Empty review', 'visible'),
             (5, 'review', 'Voting test review', 'visible'),
             (10, 'comment', 'Visible comment', 'visible'),
             (11, 'comment', 'Hidden comment', 'hidden'),
             (12, 'comment', 'Removed comment', 'removed'),
             (13, 'comment', 'Visible reply', 'visible'),
             (20, 'comment', 'Voting test comment', 'visible'),
             (21, 'comment', 'Voting test nested reply', 'visible'),
             (22, 'comment', 'Hidden voting test comment', 'hidden'),
             (23, 'comment', 'Removed voting test comment', 'removed')],
        )
        cur.executemany(
            "INSERT INTO review (review_id, teaching_id, rating, difficulty, would_retake) VALUES (?, 1, 5, 2, 1)",
            [(n,) for n in (1, 2, 3, 4, 5)],
        )
        cur.executemany(
            "INSERT INTO comment VALUES (?, ?, ?)",
            [(10, 1, None), (11, 1, None), (12, 1, None), (13, 1, 10),
             (20, 5, None), (21, 5, 20), (22, 5, None), (23, 5, None)],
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

    def new_review_data(self, **changes):
        with self.client.session_transaction() as session:
            session["user_id"] = 2
            session["username"] = "student2"
        response = self.client.get("/review/new")
        self.assertEqual(response.status_code, 200)
        token = re.search(r'name="csrf_token" value="([^"]+)"', response.get_data(as_text=True))
        self.assertIsNotNone(token)
        data = {
            "csrf_token": token.group(1), "teaching_id": "1",
            "body": "  A helpful class with clear examples.  ",
            "rating": "5", "difficulty": "3", "grade": "A-",
            "attendance": "0", "textbook": "1", "would_retake": "0",
            "tags": ["1", "2"],
        }
        data.update(changes)
        return data

    def row_counts(self):
        self.server.rollback()  # Read commits made by the request's connection.
        cur = self.server.cursor()
        cur.execute("""
            SELECT (SELECT COUNT(*) FROM content),
                   (SELECT COUNT(*) FROM review),
                   (SELECT COUNT(*) FROM review_tag)
        """)
        counts = cur.fetchone()
        cur.close()
        return counts

    def new_comment_data(self, **changes):
        with self.client.session_transaction() as session:
            session["user_id"] = 2
            session["username"] = "student2"
        response = self.client.get("/review/1")
        self.assertEqual(response.status_code, 200)
        token = re.search(r'name="csrf_token" value="([^"]+)"', response.get_data(as_text=True))
        self.assertIsNotNone(token)
        data = {"csrf_token": token.group(1), "body": "  A helpful comment.  "}
        data.update(changes)
        return data

    def comment_row_counts(self):
        self.server.rollback()
        cur = self.server.cursor()
        cur.execute("SELECT (SELECT COUNT(*) FROM content), (SELECT COUNT(*) FROM comment)")
        counts = cur.fetchone()
        cur.close()
        return counts

    def clear_test_votes(self):
        self.server.rollback()
        cur = self.server.cursor()
        cur.execute("DELETE FROM vote WHERE content_id IN (5, 20, 21)")
        self.server.commit()
        cur.close()

    def prepare_vote_test(self):
        self.clear_test_votes()
        self.addCleanup(self.clear_test_votes)

    def new_vote_data(self, user_id=2, value="1"):
        with self.client.session_transaction() as session:
            session.clear()
            session["user_id"] = user_id
            session["username"] = f"student{user_id}"
        response = self.client.get("/review/5")
        self.assertEqual(response.status_code, 200)
        token = re.search(r'name="vote_csrf_token" value="([^"]+)"', response.get_data(as_text=True))
        self.assertIsNotNone(token)
        return {"vote_csrf_token": token.group(1), "value": value}

    def votes_for_content(self, content_id=5):
        self.server.rollback()
        cur = self.server.cursor()
        cur.execute("SELECT user_id, value FROM vote WHERE content_id = ? ORDER BY user_id", (content_id,))
        rows = cur.fetchall()
        cur.close()
        return rows

    def assert_comment_vote(self, html, comment_id, score, selection):
        nesting = CommentNesting(html)
        key = f"comment-{comment_id}"
        self.assertIn(f"Score: {score}", "".join(nesting.text[key]))
        pressed = {button["value"]: button["aria-pressed"] for button in nesting.buttons[key]}
        self.assertEqual(pressed, {
            "1": "true" if selection == 1 else "false",
            "-1": "true" if selection == -1 else "false",
        })

    def new_report_data(self, review_id=5, comment_id=None, **changes):
        # A user can only have one open report per post
        self.server.rollback()
        cur = self.server.cursor()
        cur.execute("UPDATE report SET resolved_at = NOW() WHERE resolved_at IS NULL")
        self.server.commit()
        cur.close()
        with self.client.session_transaction() as session:
            session["user_id"] = 2
            session["username"] = "student2"
        target = f"/review/{review_id}/report"
        if comment_id is not None:
            target = f"/review/{review_id}/comment/{comment_id}/report"
        response = self.client.get(target)
        self.assertEqual(response.status_code, 200)
        token = re.search(r'name="report_csrf_token" value="([^"]+)"', response.get_data(as_text=True))
        self.assertIsNotNone(token)
        data = {
            "report_csrf_token": token.group(1), "reason": "spam",
            "summary": "  This does not discuss the class.  ",
        }
        data.update(changes)
        return data

    def report_rows(self):
        self.server.rollback()
        cur = self.server.cursor()
        cur.execute("SELECT reporter_id, content_id, reason, summary, resolved_at FROM report ORDER BY report_id")
        rows = cur.fetchall()
        cur.close()
        return rows

    def prepare_report_queue(self):
        self.server.rollback()
        cur = self.server.cursor()
        cur.execute("SELECT report_id FROM report WHERE resolved_at IS NULL")
        existing_ids = [row[0] for row in cur.fetchall()]
        cur.execute("UPDATE report SET resolved_at = NOW() WHERE resolved_at IS NULL")
        self.server.commit()
        cur.close()

        def restore_reports():
            cur = self.server.cursor()
            for report_id in existing_ids:
                cur.execute("UPDATE report SET resolved_at = NULL WHERE report_id = ?", (report_id,))
            self.server.commit()
            cur.close()

        self.addCleanup(restore_reports)
        with self.client.session_transaction() as session:
            session["user_id"] = 4
            session["username"] = "moderator"
            session["user_type"] = "admin"

    def add_queue_report(self, content_id, summary=None, resolved=False, created_at="2026-11-01 10:00:00"):
        cur = self.server.cursor()
        cur.execute(
            "INSERT INTO report (reporter_id, content_id, reason, summary, created_at, resolved_at) "
            "VALUES (2, ?, 'harassment', ?, ?, ?)",
            (content_id, summary, created_at, created_at if resolved else None),
        )
        report_id = cur.lastrowid
        self.server.commit()
        cur.close()

        def delete_report():
            cur = self.server.cursor()
            cur.execute("DELETE FROM report WHERE report_id = ?", (report_id,))
            self.server.commit()
            cur.close()

        self.addCleanup(delete_report)
        return report_id

    def count_db_calls(self):
        from flask_app.app import get_db
        return patch("flask_app.app.get_db", wraps=get_db)

    def test_admin_reports_requires_login_and_returns_after_admin_login(self):
        with patch("flask_app.app.get_db") as get_db:
            response = self.client.get("/admin/reports")
        get_db.assert_not_called()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(urlsplit(response.location).path, "/login")
        self.assertEqual(parse_qs(urlsplit(response.location).query)["next"], ["/admin/reports"])
        response = self.client.post(response.location, data={
            "username": "moderator", "password": "ReviewTest123!", "next": "/admin/reports",
        }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.request.path, "/admin/reports")
        self.assertEqual(Links(response.get_data(as_text=True)).links["Admin"], "/admin")

    def test_admin_reports_refuses_non_admin_users(self):
        for user_type in (None, "user"):
            with self.subTest(user_type=user_type):
                with self.client.session_transaction() as session:
                    session.clear()
                    session["user_id"] = 2
                    if user_type:
                        session["user_type"] = user_type
                with self.count_db_calls() as get_db:
                    response = self.client.get("/admin/reports")
                self.assertEqual(response.status_code, 403)
                self.assertEqual(get_db.call_count, 1)  # only the account status check
                self.assertNotIn('href="/admin"', self.client.get("/review/1").get_data(as_text=True))
        self.client.get("/logout")
        self.assertNotIn('href="/admin"', self.client.get("/review/1").get_data(as_text=True))

    def test_admin_reports_lists_review_comment_and_reply_with_report_details(self):
        self.prepare_report_queue()
        for content_id, label, body, summary in (
            (1, "Review", 'Helpful <script>alert(1)</script>', '<script>alert("summary")</script>'),
            (10, "Comment", "Visible comment", "Check this comment."),
            (13, "Reply", "Visible reply", None),
        ):
            with self.subTest(content_id=content_id):
                report_id = self.add_queue_report(content_id, summary=summary)
                response = self.client.get("/admin/reports")
                self.assertEqual(response.status_code, 200)
                html = response.get_data(as_text=True)
                row = html.split(f'<tr id="report-{report_id}">')[1].split("</tr>")[0]
                for text in (f"Report #{report_id}", "Reported by student2 on 2026-11-01 10:00:00",
                             "Reason: Harassment", f"{label} #{content_id} by student1",
                             "Status: visible", str(escape(body)), str(escape(summary or "Not provided"))):
                    self.assertIn(text, row)
                self.assertNotIn("<script>", html)

    def test_admin_reports_keeps_unresolved_reports_for_hidden_and_removed_content(self):
        self.prepare_report_queue()
        for content_id, status, body in (
            (2, "hidden", "Hidden review"), (3, "removed", "Removed review"),
            (11, "hidden", "Hidden comment"), (12, "removed", "Removed comment"),
        ):
            with self.subTest(content_id=content_id):
                report_id = self.add_queue_report(content_id)
                html = self.client.get("/admin/reports").get_data(as_text=True)
                row = html.split(f'<tr id="report-{report_id}">')[1].split("</tr>")[0]
                self.assertIn(f"Status: {status}", row)
                self.assertIn(body, row)

    def test_admin_reports_orders_oldest_first_and_keeps_separate_reports(self):
        self.prepare_report_queue()
        newest = self.add_queue_report(1, created_at="2026-11-03 10:00:00")
        oldest = self.add_queue_report(1)
        same_time = self.add_queue_report(10)
        before = self.report_rows()
        html = self.client.get("/admin/reports").get_data(as_text=True)
        self.assertEqual(re.findall(r'<tr id="report-(\d+)">', html),
                         [str(oldest), str(same_time), str(newest)])
        self.assertEqual(self.report_rows(), before)
        self.assertIn('name="action" value="hide"', html)

    def test_admin_reports_omits_resolved_reports_and_shows_empty_queue(self):
        self.prepare_report_queue()
        resolved = self.add_queue_report(1, summary="Already handled", resolved=True)
        response = self.client.get("/admin/reports")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn("No unresolved reports.", html)
        self.assertNotIn(f'id="report-{resolved}"', html)
        self.assertNotIn("Already handled", html)
        pending = self.add_queue_report(10)
        self.assertIn(f'id="report-{pending}"', self.client.get("/admin/reports").get_data(as_text=True))
        cur = self.server.cursor()
        cur.execute("UPDATE report SET resolved_at = NOW() WHERE report_id = ?", (pending,))
        self.server.commit()
        cur.close()
        html = self.client.get("/admin/reports").get_data(as_text=True)
        self.assertIn("No unresolved reports.", html)
        self.assertNotIn(f'id="report-{pending}"', html)

    def moderation_data(self, action="hide"):
        html = self.client.get("/admin/reports").get_data(as_text=True)
        token = re.search(r'name="csrf_token" value="([^"]+)"', html)
        self.assertIsNotNone(token)
        return {"csrf_token": token.group(1), "action": action}

    def content_status(self, content_id, status=None):
        self.server.rollback()
        cur = self.server.cursor()
        if status is not None:
            cur.execute("UPDATE content SET status = ? WHERE content_id = ?", (status, content_id))
            self.server.commit()
        cur.execute("SELECT status FROM content WHERE content_id = ?", (content_id,))
        result = cur.fetchone()[0]
        cur.close()
        return result

    def test_moderation_requires_admin_and_post(self):
        target = "/admin/reports/1/resolve"
        with patch("flask_app.app.get_db") as get_db:
            response = self.client.post(target)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(parse_qs(urlsplit(response.location).query)["next"], [target])
        with self.client.session_transaction() as session:
            session["user_id"] = 2
            session["user_type"] = "user"
        with self.count_db_calls() as get_db:
            self.assertEqual(self.client.post(target).status_code, 403)
        self.assertEqual(get_db.call_count, 1)  # only the account status check
        self.assertEqual(self.client.get(target).status_code, 405)

    def test_moderation_hides_review_and_resolves_only_its_open_reports(self):
        self.prepare_report_queue()
        first = self.add_queue_report(5)
        second = self.add_queue_report(5)
        other = self.add_queue_report(20)
        self.addCleanup(self.content_status, 5, "visible")
        response = self.client.post(f"/admin/reports/{first}/resolve", data=self.moderation_data())
        self.assertEqual(response.status_code, 303)
        self.assertEqual(urlsplit(response.location).path, "/admin/reports")
        self.assertEqual(self.content_status(5), "hidden")
        self.assertEqual(self.client.get("/review/5").status_code, 404)
        html = self.client.get(response.location).get_data(as_text=True)
        for report_id in (first, second):
            self.assertNotIn(f'id="report-{report_id}"', html)
        self.assertIn(f'id="report-{other}"', html)
        self.server.rollback()
        cur = self.server.cursor()
        cur.execute("SELECT COUNT(*) FROM report WHERE report_id IN (?, ?) AND resolved_at IS NOT NULL", (first, second))
        self.assertEqual(cur.fetchone()[0], 2)
        cur.close()

    def test_moderation_removes_comment_and_reply_from_public_page(self):
        self.prepare_report_queue()
        for content_id, body in ((20, "Voting test comment"), (21, "Voting test nested reply")):
            with self.subTest(content_id=content_id):
                report_id = self.add_queue_report(content_id)
                self.addCleanup(self.content_status, content_id, "visible")
                response = self.client.post(f"/admin/reports/{report_id}/resolve", data=self.moderation_data("remove"))
                self.assertEqual(response.status_code, 303)
                self.assertEqual(self.content_status(content_id), "removed")
                page = self.client.get("/review/5")
                self.assertEqual(page.status_code, 200)
                self.assertNotIn(body, page.get_data(as_text=True))
                if content_id == 20:
                    self.assertIn("Voting test nested reply", page.get_data(as_text=True))

    def test_moderation_can_resolve_one_report_without_changing_content(self):
        self.prepare_report_queue()
        first = self.add_queue_report(5)
        second = self.add_queue_report(5)
        response = self.client.post(f"/admin/reports/{first}/resolve", data=self.moderation_data("resolve"))
        self.assertEqual(response.status_code, 303)
        self.assertEqual(self.content_status(5), "visible")
        html = self.client.get("/admin/reports").get_data(as_text=True)
        self.assertNotIn(f'id="report-{first}"', html)
        self.assertIn(f'id="report-{second}"', html)

    def test_moderation_rejects_bad_tokens_actions_and_unavailable_reports(self):
        self.prepare_report_queue()
        report_id = self.add_queue_report(5)
        resolved = self.add_queue_report(5, resolved=True)
        data = self.moderation_data()
        before = self.report_rows()
        for changes in ({"csrf_token": ""}, {"csrf_token": "invalid"}, {"csrf_token": "\u00e9"},
                        {"action": "delete"}, {"action": ""}):
            with self.subTest(changes=changes):
                self.assertEqual(self.client.post(f"/admin/reports/{report_id}/resolve", data={**data, **changes}).status_code, 400)
        for target, status in ((999999, 404), (2 ** 40, 404), (resolved, 409)):
            self.assertEqual(self.client.post(f"/admin/reports/{target}/resolve", data=data).status_code, status)
        self.assertEqual(self.content_status(5), "visible")
        self.assertEqual(self.report_rows(), before)

    def test_moderation_failed_resolution_rolls_back_content_and_reports(self):
        self.prepare_report_queue()
        report_id = self.add_queue_report(5)
        data = self.moderation_data()
        before = self.report_rows()
        cur = self.server.cursor()
        cur.execute("""
            CREATE TRIGGER reject_resolution BEFORE UPDATE ON report FOR EACH ROW
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Forced resolution failure'
        """)
        try:
            with self.assertLogs(self.app.logger, level="ERROR"):
                response = self.client.post(f"/admin/reports/{report_id}/resolve", data=data)
            self.assertEqual(response.status_code, 500)
            self.assertIn("Please try again.", response.get_data(as_text=True))
            self.assertNotIn("Forced resolution failure", response.get_data(as_text=True))
            self.assertEqual(self.content_status(5), "visible")
            self.assertEqual(self.report_rows(), before)
        finally:
            cur.execute("DROP TRIGGER reject_resolution")
            cur.close()
        self.addCleanup(self.content_status, 5, "visible")
        self.assertEqual(self.client.post(f"/admin/reports/{report_id}/resolve", data=data).status_code, 303)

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

    def test_comment_form_requires_login_and_returns_to_review_after_login(self):
        html = self.client.get("/review/1").get_data(as_text=True)
        links = Links(html).links
        self.assertIn("Log in to add a comment", links)
        self.assertNotIn('name="body"', html)
        response = self.client.post("/review/1/comment", data={"body": "Not logged in."})
        self.assertEqual(response.status_code, 302)
        target = urlsplit(response.location)
        self.assertEqual(target.path, "/login")
        self.assertEqual(parse_qs(target.query)["next"], ["/review/1/comment"])
        response = self.client.post(response.location, data={
            "username": "student2", "password": "ReviewTest123!", "next": "/review/1/comment",
        }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.request.path, "/review/1")
        self.assertIn('action="/review/1/comment"', response.get_data(as_text=True))

    def test_top_level_comment_saves_both_rows_and_appears_on_review(self):
        data = self.new_comment_data(user_id="3")
        before = self.comment_row_counts()
        response = self.client.post("/review/1/comment", data=data)
        self.assertEqual(response.status_code, 303)
        target = urlsplit(response.location)
        self.assertEqual(target.path, "/review/1")
        comment_id = int(target.fragment.removeprefix("comment-"))
        self.assertEqual(self.comment_row_counts(), (before[0] + 1, before[1] + 1))
        cur = self.server.cursor()
        cur.execute("""
            SELECT c.user_id, c.content_type, c.body, c.status,
                   m.review_id, m.parent_comment_id
            FROM content AS c JOIN comment AS m ON m.comment_id = c.content_id
            WHERE m.comment_id = ?
        """, (comment_id,))
        self.assertEqual(cur.fetchone(), (2, 'comment', data['body'].strip(), 'visible', 1, None))
        cur.close()
        page = self.client.get(response.location)
        self.assertEqual(page.status_code, 200)
        self.assertIn(f'id="comment-{comment_id}"', page.get_data(as_text=True))
        self.assertIn(data["body"].strip(), page.get_data(as_text=True))
        self.assertIn("Your comment was posted.", page.get_data(as_text=True))

    def test_comment_validation_preserves_text_and_does_not_save(self):
        data = self.new_comment_data()
        before = self.comment_row_counts()
        for body, message in (
            (" \n ", "Please write a comment."),
            ("x" * 65536, "Your comment is too long."),
            ("\u00e9" * 32768, "Your comment is too long."),
        ):
            with self.subTest(error=message, length=len(body)):
                response = self.client.post("/review/1/comment", data={**data, "body": body})
                self.assertEqual(response.status_code, 400)
                html = response.get_data(as_text=True)
                self.assertIn(message, html)
                self.assertIn(str(escape(body)), html)
                self.assertEqual(self.comment_row_counts(), before)

    def test_comment_rejects_invalid_tokens_and_escapes_preserved_text(self):
        data = self.new_comment_data(body='<script>alert("comment")</script>')
        before = self.comment_row_counts()
        for token in (None, "invalid", "\u00e9"):
            with self.subTest(token=token):
                submitted = {**data, "csrf_token": token}
                if token is None:
                    submitted.pop("csrf_token")
                response = self.client.post("/review/1/comment", data=submitted)
                self.assertEqual(response.status_code, 400)
                html = response.get_data(as_text=True)
                self.assertIn("Your form expired.", html)
                self.assertIn(str(escape(data["body"])), html)
                self.assertNotIn(data["body"], html)
                self.assertEqual(self.comment_row_counts(), before)

    def test_comment_cannot_be_added_to_unavailable_review(self):
        data = self.new_comment_data()
        before = self.comment_row_counts()
        for review_id in (2, 3, 999999):
            with self.subTest(review_id=review_id):
                response = self.client.post(f"/review/{review_id}/comment", data=data)
                self.assertEqual(response.status_code, 404)
                self.assertEqual(self.comment_row_counts(), before)

    def test_failed_comment_insert_rolls_back_content_and_allows_retry(self):
        data = self.new_comment_data()
        cur = self.server.cursor()
        cur.execute("""
            CREATE TRIGGER reject_comment_insert
            BEFORE INSERT ON comment FOR EACH ROW
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Forced comment insert failure'
        """)
        try:
            before = self.comment_row_counts()
            with self.assertLogs(self.app.logger, level="ERROR"):
                response = self.client.post("/review/1/comment", data=data)
            self.assertEqual(response.status_code, 500)
            html = response.get_data(as_text=True)
            self.assertIn("We couldn&#39;t post your comment. Please try again.", html)
            self.assertNotIn("Forced comment insert failure", html)
            self.assertIn(data["body"], html)
            self.assertEqual(self.comment_row_counts(), before)
        finally:
            cur.execute("DROP TRIGGER reject_comment_insert")
            cur.close()
        self.assertEqual(self.client.post("/review/1/comment", data=data).status_code, 303)

    def test_replies_are_nested_and_reply_form_can_be_selected_or_cancelled(self):
        self.new_comment_data()
        response = self.client.get("/review/1?reply_to=10")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        parents = CommentNesting(html).parents
        self.assertIsNone(parents["comment-10"])
        self.assertEqual(parents["comment-13"], "comment-10")
        self.assertIn('href="/review/1/comment?parent_comment_id=10"', html)
        self.assertIn("Reply to student1", html)
        self.assertIn('name="parent_comment_id" value="10"', html)
        self.assertIn('action="/review/1/comment?parent_comment_id=10"', html)
        self.assertIn("Post reply", html)
        cancelled = self.client.get(Links(html).links["Cancel reply"])
        self.assertEqual(cancelled.status_code, 200)
        self.assertNotIn('name="parent_comment_id"', cancelled.get_data(as_text=True))
        self.assertIn("Post comment", cancelled.get_data(as_text=True))

    def test_reply_and_reply_to_reply_save_and_display_under_their_parents(self):
        parent_id = 10
        for depth in (1, 2):
            with self.subTest(depth=depth):
                body = f'Reply depth {depth}: <script>alert("reply")</script>'
                data = self.new_comment_data(parent_comment_id=str(parent_id), body=body, user_id="3")
                before = self.comment_row_counts()
                response = self.client.post("/review/1/comment", data=data)
                self.assertEqual(response.status_code, 303)
                target = urlsplit(response.location)
                comment_id = int(target.fragment.removeprefix("comment-"))
                self.assertEqual(self.comment_row_counts(), (before[0] + 1, before[1] + 1))
                cur = self.server.cursor()
                cur.execute("""
                    SELECT c.user_id, c.content_type, c.body, m.review_id, m.parent_comment_id
                    FROM content AS c JOIN comment AS m ON m.comment_id = c.content_id
                    WHERE m.comment_id = ?
                """, (comment_id,))
                self.assertEqual(cur.fetchone(), (2, 'comment', body, 1, parent_id))
                cur.close()
                page = self.client.get(response.location)
                self.assertEqual(page.status_code, 200)
                html = page.get_data(as_text=True)
                self.assertIn("Your reply was posted.", html)
                self.assertIn(str(escape(body)), html)
                self.assertNotIn(body, html)
                self.assertEqual(CommentNesting(html).parents[f"comment-{comment_id}"], f"comment-{parent_id}")
                parent_id = comment_id

    def test_reply_login_returns_to_the_selected_parent(self):
        reply_url = "/review/1/comment?parent_comment_id=10"
        before = self.comment_row_counts()
        for method in ("GET", "POST"):
            with self.subTest(method=method):
                response = self.client.open(reply_url, method=method, data={"parent_comment_id": "10"} if method == "POST" else None)
                self.assertEqual(response.status_code, 302)
                login_url = response.location
                self.assertEqual(urlsplit(login_url).path, "/login")
                self.assertEqual(parse_qs(urlsplit(login_url).query)["next"], [reply_url])
        response = self.client.post(login_url, data={
            "username": "student2", "password": "ReviewTest123!", "next": reply_url,
        }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.request.path, "/review/1")
        self.assertEqual(response.request.args.get("reply_to"), "10")
        self.assertIn('name="parent_comment_id" value="10"', response.get_data(as_text=True))
        self.assertEqual(self.comment_row_counts(), before)

    def test_reply_rejects_invalid_unavailable_and_cross_review_parents(self):
        data = self.new_comment_data()
        before = self.comment_row_counts()
        for review_id, parent_id, status in (
            (1, "invalid", 400), (1, "0", 400), (1, "-1", 400),
            (1, str(2 ** 40), 400), (1, "999999", 404), (1, "1", 404),
            (1, "11", 404), (1, "12", 404), (4, "10", 404),
            (2, "10", 404), (3, "10", 404),
        ):
            with self.subTest(review_id=review_id, parent_id=parent_id):
                response = self.client.post(
                    f"/review/{review_id}/comment", data={**data, "parent_comment_id": parent_id},
                )
                self.assertEqual(response.status_code, status)
                self.assertEqual(self.client.get(f"/review/{review_id}?reply_to={parent_id}").status_code, status)
                self.assertEqual(self.comment_row_counts(), before)

    def test_reply_errors_preserve_parent_and_escaped_body(self):
        data = self.new_comment_data(parent_comment_id="10", body='<script>alert("reply")</script>')
        before = self.comment_row_counts()
        for changes, message in (
            ({"csrf_token": "invalid"}, "Your form expired."),
            ({"body": " \n "}, "Please write a comment."),
        ):
            with self.subTest(error=message):
                submitted = {**data, **changes}
                response = self.client.post("/review/1/comment", data=submitted)
                self.assertEqual(response.status_code, 400)
                html = response.get_data(as_text=True)
                self.assertIn(message, html)
                self.assertIn("Reply to student1", html)
                self.assertIn('name="parent_comment_id" value="10"', html)
                self.assertIn(str(escape(submitted["body"])), html)
                self.assertNotIn('<script>alert("reply")</script>', html)
                self.assertEqual(self.comment_row_counts(), before)

    def test_failed_reply_rolls_back_content_and_allows_retry(self):
        data = self.new_comment_data(parent_comment_id="10")
        cur = self.server.cursor()
        cur.execute("""
            CREATE TRIGGER reject_reply_insert
            BEFORE INSERT ON comment FOR EACH ROW
            BEGIN
                IF NEW.parent_comment_id IS NOT NULL THEN
                    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Forced reply insert failure';
                END IF;
            END
        """)
        try:
            before = self.comment_row_counts()
            with self.assertLogs(self.app.logger, level="ERROR"):
                response = self.client.post("/review/1/comment", data=data)
            self.assertEqual(response.status_code, 500)
            html = response.get_data(as_text=True)
            self.assertIn('name="parent_comment_id" value="10"', html)
            self.assertIn(data["body"], html)
            self.assertNotIn("Forced reply insert failure", html)
            self.assertEqual(self.comment_row_counts(), before)
        finally:
            cur.execute("DROP TRIGGER reject_reply_insert")
            cur.close()
        self.assertEqual(self.client.post("/review/1/comment", data=data).status_code, 303)

    def test_visible_reply_stays_readable_when_its_parent_is_hidden(self):
        cur = self.server.cursor()
        cur.execute(
            "INSERT INTO content (user_id, content_type, body) VALUES (1, 'comment', ?)",
            ("Visible child of a moderated comment",),
        )
        comment_id = cur.lastrowid
        cur.execute("INSERT INTO comment VALUES (?, 1, 11)", (comment_id,))
        self.server.commit()
        cur.close()
        response = self.client.get("/review/1")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn("Visible child of a moderated comment", html)
        self.assertNotIn("Hidden comment", html)
        self.assertIsNone(CommentNesting(html).parents[f"comment-{comment_id}"])

    def test_review_vote_requires_login_and_get_never_changes_votes(self):
        self.prepare_vote_test()
        response = self.client.post("/review/5/vote", data={"value": "1"})
        self.assertEqual(response.status_code, 302)
        target = urlsplit(response.location)
        self.assertEqual(target.path, "/login")
        self.assertEqual(parse_qs(target.query)["next"], ["/review/5/vote"])
        response = self.client.post(response.location, data={
            "username": "student2", "password": "ReviewTest123!", "next": "/review/5/vote",
        }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.request.path, "/review/5")
        self.assertIn('action="/review/5/vote"', response.get_data(as_text=True))
        self.assertEqual(self.client.get("/review/5/vote?value=1").status_code, 302)
        self.assertEqual(self.votes_for_content(), [])

    def test_comment_and_nested_reply_votes_create_change_and_toggle(self):
        self.prepare_vote_test()
        data = self.new_vote_data()
        data.update(user_id="3", content_id="5")
        for comment_id in (20, 21):
            for value, expected in (("1", 1), ("-1", -1), ("-1", None), ("1", 1), ("1", None)):
                with self.subTest(comment_id=comment_id, value=value, expected=expected):
                    response = self.client.post(
                        f"/review/5/comment/{comment_id}/vote", data={**data, "value": value},
                    )
                    self.assertEqual(response.status_code, 303)
                    target = urlsplit(response.location)
                    self.assertEqual((target.path, target.fragment), ("/review/5", f"comment-{comment_id}"))
                    self.assertEqual(self.votes_for_content(comment_id), [(2, expected)] if expected else [])
                    page = self.client.get(response.location)
                    self.assertEqual(page.status_code, 200)
                    html = page.get_data(as_text=True)
                    self.assert_comment_vote(html, comment_id, expected or 0, expected)
                    self.assertEqual(CommentNesting(html).parents["comment-21"], "comment-20")
                    self.assertEqual(self.votes_for_content(5), [])

    def test_comment_votes_are_isolated_by_user_and_content(self):
        self.prepare_vote_test()
        data = self.new_vote_data(user_id=2)
        self.assertEqual(self.client.post("/review/5/comment/20/vote", data=data).status_code, 303)
        data = self.new_vote_data(user_id=3, value="-1")
        response = self.client.post("/review/5/comment/20/vote", data=data, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assert_comment_vote(response.get_data(as_text=True), 20, 0, -1)
        data = self.new_vote_data(user_id=2)
        self.assertEqual(self.client.post("/review/5/comment/21/vote", data=data).status_code, 303)
        self.assertEqual(self.client.post("/review/5/vote", data=data).status_code, 303)
        html = self.client.get("/review/5").get_data(as_text=True)
        self.assert_comment_vote(html, 20, 0, 1)
        self.assert_comment_vote(html, 21, 1, 1)
        self.assertEqual(self.votes_for_content(20), [(2, 1), (3, -1)])
        self.assertEqual(self.votes_for_content(21), [(2, 1)])
        self.assertEqual(self.votes_for_content(5), [(2, 1)])

    def test_comment_vote_requires_login_and_get_never_votes(self):
        self.prepare_vote_test()
        target_url = "/review/5/comment/21/vote"
        html = self.client.get("/review/5").get_data(as_text=True)
        self.assertIn("Log in to vote", html)
        for method in ("GET", "POST"):
            response = self.client.open(target_url, method=method)
            self.assertEqual(response.status_code, 302)
            self.assertEqual(urlsplit(response.location).path, "/login")
            self.assertEqual(parse_qs(urlsplit(response.location).query)["next"], [target_url])
        response = self.client.post(response.location, data={
            "username": "student2", "password": "ReviewTest123!", "next": target_url,
        }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.request.path, "/review/5")
        self.assertIn('action="/review/5/comment/21/vote#comment-21"', response.get_data(as_text=True))
        self.assertEqual(self.client.get(target_url + "?value=1").status_code, 302)
        self.assertEqual(self.votes_for_content(21), [])

    def test_comment_vote_rejects_invalid_values_and_tokens(self):
        self.prepare_vote_test()
        data = self.new_vote_data()
        for changes, message in (
            ({"value": "0"}, "Please choose Upvote or Downvote."),
            ({"value": "up"}, "Please choose Upvote or Downvote."),
            ({"vote_csrf_token": ""}, "Your form expired."),
            ({"vote_csrf_token": "\u00e9"}, "Your form expired."),
        ):
            with self.subTest(error=message):
                response = self.client.post("/review/5/comment/20/vote", data={**data, **changes})
                self.assertEqual(response.status_code, 400)
                html = response.get_data(as_text=True)
                self.assertIn(message, "".join(CommentNesting(html).text["comment-20"]))
                self.assertEqual(self.votes_for_content(20), [])

    def test_comment_vote_rejects_unavailable_and_cross_review_targets(self):
        self.prepare_vote_test()
        data = self.new_vote_data()
        for review_id, comment_id in (
            (5, 22), (5, 23), (5, 999999), (5, 5), (5, 10), (1, 20),
            (2, 20), (3, 20), (999999, 20), (5, 2 ** 40), (2 ** 40, 20),
        ):
            with self.subTest(review_id=review_id, comment_id=comment_id):
                response = self.client.post(f"/review/{review_id}/comment/{comment_id}/vote", data=data)
                self.assertEqual(response.status_code, 404)
                self.assertEqual(self.votes_for_content(20), [])
                self.assertEqual(self.votes_for_content(21), [])

    def test_comment_vote_failed_update_keeps_the_existing_vote(self):
        self.prepare_vote_test()
        data = self.new_vote_data()
        target_url = "/review/5/comment/20/vote"
        self.assertEqual(self.client.post(target_url, data=data).status_code, 303)
        cur = self.server.cursor()
        cur.execute("""
            CREATE TRIGGER reject_comment_vote_change
            BEFORE UPDATE ON vote FOR EACH ROW
            BEGIN
                IF NEW.content_id = 20 THEN
                    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Forced comment vote failure';
                END IF;
            END
        """)
        try:
            with self.assertLogs(self.app.logger, level="ERROR"):
                response = self.client.post(target_url, data={**data, "value": "-1"})
            self.assertEqual(response.status_code, 500)
            html = response.get_data(as_text=True)
            self.assertIn("We couldn't save your vote.", "".join(CommentNesting(html).text["comment-20"]))
            self.assertNotIn("Forced comment vote failure", html)
            self.assert_comment_vote(html, 20, 1, 1)
            self.assertEqual(self.votes_for_content(20), [(2, 1)])
        finally:
            cur.execute("DROP TRIGGER reject_comment_vote_change")
            cur.close()
        self.assertEqual(self.client.post(target_url, data={**data, "value": "-1"}).status_code, 303)
        self.assertEqual(self.votes_for_content(20), [(2, -1)])

    def test_comment_vote_allows_visible_reply_when_parent_is_moderated(self):
        self.prepare_vote_test()
        data = self.new_vote_data()
        cur = self.server.cursor()
        cur.execute("UPDATE content SET status = 'hidden' WHERE content_id = 20")
        self.server.commit()
        try:
            response = self.client.post("/review/5/comment/21/vote", data=data, follow_redirects=True)
            self.assertEqual(response.status_code, 200)
            html = response.get_data(as_text=True)
            self.assert_comment_vote(html, 21, 1, 1)
            self.assertIsNone(CommentNesting(html).parents["comment-21"])
            self.assertNotIn("Voting test comment", html)
            self.assertEqual(self.client.post("/review/5/comment/20/vote", data=data).status_code, 404)
        finally:
            cur.execute("UPDATE content SET status = 'visible' WHERE content_id = 20")
            self.server.commit()
            cur.close()

    def test_review_vote_creates_changes_and_removes_one_vote_per_user(self):
        self.prepare_vote_test()
        data = self.new_vote_data()
        data.update(user_id="3", content_id="10")  # The route and session decide these IDs.
        for value, expected in (("1", 1), ("-1", -1), ("-1", None), ("1", 1), ("1", None)):
            with self.subTest(value=value, expected=expected):
                response = self.client.post("/review/5/vote", data={**data, "value": value})
                self.assertEqual(response.status_code, 303)
                target = urlsplit(response.location)
                self.assertEqual(target.path, "/review/5")
                self.assertEqual(target.fragment, "review-votes")
                self.assertEqual(self.votes_for_content(), [(2, expected)] if expected is not None else [])
                page = self.client.get(response.location)
                self.assertEqual(page.status_code, 200)
                html = page.get_data(as_text=True)
                self.assertIn(f"Score: {expected or 0}", html)
                for button_value in (1, -1):
                    pressed = "true" if expected == button_value else "false"
                    self.assertIn(f'value="{button_value}" aria-pressed="{pressed}"', html)
                if expected is None:
                    self.assertNotIn("(selected)", html)
                else:
                    self.assertIn("Upvote (selected)" if expected == 1 else "Downvote (selected)", html)

    def test_review_vote_totals_and_selection_are_separate_for_each_user(self):
        self.prepare_vote_test()
        data = self.new_vote_data(user_id=2, value="1")
        self.assertEqual(self.client.post("/review/5/vote", data=data).status_code, 303)
        data = self.new_vote_data(user_id=3, value="-1")
        response = self.client.post("/review/5/vote", data=data, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("Score: 0", response.get_data(as_text=True))
        self.assertIn("Downvote (selected)", response.get_data(as_text=True))
        self.assertEqual(self.votes_for_content(), [(2, 1), (3, -1)])
        self.new_vote_data(user_id=2)
        html = self.client.get("/review/5").get_data(as_text=True)
        self.assertIn("Score: 0", html)
        self.assertIn("Upvote (selected)", html)
        self.assertEqual(self.votes_for_content(1), [(1, 1), (2, 1), (3, -1)])

    def test_review_vote_rejects_invalid_values_without_saving(self):
        self.prepare_vote_test()
        data = self.new_vote_data()
        for value in (None, "", "0", "2", "-2", "up", "1.0", "\u00e9"):
            with self.subTest(value=value):
                submitted = {**data, "value": value}
                if value is None:
                    submitted.pop("value")
                response = self.client.post("/review/5/vote", data=submitted)
                self.assertEqual(response.status_code, 400)
                self.assertIn("Please choose Upvote or Downvote.", response.get_data(as_text=True))
                self.assertEqual(self.votes_for_content(), [])

    def test_review_vote_rejects_missing_or_invalid_form_tokens(self):
        self.prepare_vote_test()
        data = self.new_vote_data()
        for token in (None, "invalid", "\u00e9"):
            with self.subTest(token=token):
                submitted = {**data, "vote_csrf_token": token}
                if token is None:
                    submitted.pop("vote_csrf_token")
                response = self.client.post("/review/5/vote", data=submitted)
                self.assertEqual(response.status_code, 400)
                self.assertIn("Your form expired.", response.get_data(as_text=True))
                self.assertEqual(self.votes_for_content(), [])

    def test_review_vote_rejects_unavailable_reviews_and_comment_ids(self):
        self.prepare_vote_test()
        data = self.new_vote_data()
        for review_id in (2, 3, 999999, 10):
            with self.subTest(review_id=review_id):
                response = self.client.post(f"/review/{review_id}/vote", data=data)
                self.assertEqual(response.status_code, 404)
                self.assertEqual(self.votes_for_content(review_id), [])

    def test_review_vote_failed_update_preserves_the_existing_vote(self):
        self.prepare_vote_test()
        data = self.new_vote_data()
        self.assertEqual(self.client.post("/review/5/vote", data=data).status_code, 303)
        cur = self.server.cursor()
        cur.execute("""
            CREATE TRIGGER reject_review_vote_change
            BEFORE UPDATE ON vote FOR EACH ROW
            BEGIN
                IF NEW.content_id = 5 THEN
                    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Forced vote update failure';
                END IF;
            END
        """)
        try:
            with self.assertLogs(self.app.logger, level="ERROR"):
                response = self.client.post("/review/5/vote", data={**data, "value": "-1"})
            self.assertEqual(response.status_code, 500)
            html = response.get_data(as_text=True)
            self.assertIn("We couldn&#39;t save your vote. Please try again.", html)
            self.assertNotIn("Forced vote update failure", html)
            self.assertIn("Score: 1", html)
            self.assertIn("Upvote (selected)", html)
            self.assertEqual(self.votes_for_content(), [(2, 1)])
        finally:
            cur.execute("DROP TRIGGER reject_review_vote_change")
            cur.close()
        self.assertEqual(self.client.post("/review/5/vote", data={**data, "value": "-1"}).status_code, 303)
        self.assertEqual(self.votes_for_content(), [(2, -1)])

    def test_review_without_tags_votes_or_comments(self):
        response = self.client.get("/review/4")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn("Score: 0", html)
        self.assertIn("No comments yet.", html)
        self.assertNotIn("Tags:", html)

    def test_review_report_requires_login_and_returns_to_the_form(self):
        before = self.report_rows()
        html = self.client.get("/review/5").get_data(as_text=True)
        link = Links(html).links["Report"]
        self.assertEqual(parse_qs(urlsplit(link).query)["next"], ["/review/5/report"])
        for method in ("GET", "POST"):
            response = self.client.open("/review/5/report", method=method)
            self.assertEqual(response.status_code, 302)
            self.assertEqual(urlsplit(response.location).path, "/login")
            self.assertEqual(parse_qs(urlsplit(response.location).query)["next"], ["/review/5/report"])
        response = self.client.post(response.location, data={
            "username": "student2", "password": "ReviewTest123!", "next": "/review/5/report",
        }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.request.path, "/review/5/report")
        html = response.get_data(as_text=True)
        self.assertIn("Voting test review", html)
        self.assertIn('action="/review/5/report"', html)
        for reason in ("spam", "harassment", "personal attack", "off-topic", "false information", "other"):
            self.assertIn(f'value="{reason}"', html)
        self.assertEqual(self.report_rows(), before)
        review_html = self.client.get("/review/5").get_data(as_text=True)
        self.assertEqual(Links(review_html).links["Report this review"], "/review/5/report")

    def test_comment_and_reply_reports_save_the_target_and_confirm(self):
        for comment_id, summary in ((20, "  This comment needs review.  "), (21, None)):
            with self.subTest(comment_id=comment_id):
                data = self.new_report_data(comment_id=comment_id, reporter_id="3", content_id="5")
                if summary is None:
                    data.pop("summary")
                else:
                    data["summary"] = summary
                before = self.report_rows()
                target = f"/review/5/comment/{comment_id}/report"
                response = self.client.post(target, data=data)
                self.assertEqual(response.status_code, 303)
                destination = urlsplit(response.location)
                self.assertEqual((destination.path, destination.fragment), ("/review/5", f"comment-{comment_id}"))
                self.assertEqual(self.report_rows(), before + [
                    (2, comment_id, 'spam', summary.strip() if summary else None, None),
                ])
                page = self.client.get(response.location)
                self.assertEqual(page.status_code, 200)
                self.assertIn("Your report was submitted. Thank you.", page.get_data(as_text=True))
                if summary:
                    self.assertNotIn(summary.strip(), page.get_data(as_text=True))
                self.assertEqual(self.client.post(target, data=data).status_code, 400)
                self.assertEqual(len(self.report_rows()), len(before) + 1)

    def test_comment_report_login_keeps_the_selected_target(self):
        before = self.report_rows()
        target = "/review/5/comment/21/report"
        html = self.client.get("/review/5").get_data(as_text=True)
        self.assertIn(f'href="{target}"', html)
        self.assertNotIn('/comment/22/report', html)
        for method in ("GET", "POST"):
            response = self.client.open(target, method=method)
            self.assertEqual(response.status_code, 302)
            self.assertEqual(urlsplit(response.location).path, "/login")
            self.assertEqual(parse_qs(urlsplit(response.location).query)["next"], [target])
        response = self.client.post(response.location, data={
            "username": "student2", "password": "ReviewTest123!", "next": target,
        }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.request.path, target)
        html = response.get_data(as_text=True)
        self.assertIn("Report comment", html)
        self.assertIn("Voting test nested reply", html)
        self.assertIn(f'action="{target}"', html)
        self.assertEqual(Links(html).links["Back to review"], "/review/5#comment-21")
        self.assertEqual(self.report_rows(), before)

    def test_comment_report_rejects_unavailable_and_cross_review_targets(self):
        data = self.new_report_data(comment_id=20)
        before = self.report_rows()
        for review_id, comment_id in (
            (5, 22), (5, 23), (5, 999999), (5, 5), (5, 10), (1, 20),
            (2, 20), (3, 20), (999999, 20), (5, 2 ** 40), (2 ** 40, 20),
        ):
            with self.subTest(review_id=review_id, comment_id=comment_id):
                target = f"/review/{review_id}/comment/{comment_id}/report"
                self.assertEqual(self.client.get(target).status_code, 404)
                self.assertEqual(self.client.post(target, data=data).status_code, 404)
                self.assertEqual(self.report_rows(), before)

    def test_comment_report_errors_keep_target_reason_and_escaped_summary(self):
        data = self.new_report_data(comment_id=20, reason="harassment", summary='<script>alert("report")</script>')
        before = self.report_rows()
        target = "/review/5/comment/20/report"
        for changes, message in (
            ({"report_csrf_token": "invalid"}, "Your form expired."),
            ({"reason": "invalid"}, "Please choose a reason for your report."),
            ({"summary": "\u00e9" * 501}, "Please keep the summary to 500 characters or fewer."),
        ):
            with self.subTest(error=message):
                submitted = {**data, **changes}
                response = self.client.post(target, data=submitted)
                self.assertEqual(response.status_code, 400)
                html = response.get_data(as_text=True)
                self.assertIn(message, html)
                self.assertIn(f'action="{target}"', html)
                self.assertIn("Voting test comment", html)
                self.assertIn(str(escape(submitted["summary"])), html)
                self.assertNotIn('<script>alert("report")</script>', html)
                if submitted["reason"] == "harassment":
                    self.assertIn('value="harassment" selected', html)
                self.assertEqual(self.report_rows(), before)

    def test_failed_comment_report_preserves_form_and_allows_retry(self):
        data = self.new_report_data(comment_id=20)
        target = "/review/5/comment/20/report"
        cur = self.server.cursor()
        cur.execute("""
            CREATE TRIGGER reject_comment_report
            BEFORE INSERT ON report FOR EACH ROW
            BEGIN
                IF NEW.content_id = 20 THEN
                    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Forced comment report failure';
                END IF;
            END
        """)
        try:
            before = self.report_rows()
            with self.assertLogs(self.app.logger, level="ERROR"):
                response = self.client.post(target, data=data)
            self.assertEqual(response.status_code, 500)
            html = response.get_data(as_text=True)
            self.assertIn("We couldn&#39;t submit your report. Please try again.", html)
            self.assertIn(f'action="{target}"', html)
            self.assertIn('value="spam" selected', html)
            self.assertIn(data["summary"], html)
            self.assertNotIn("Forced comment report failure", html)
            self.assertEqual(self.report_rows(), before)
        finally:
            cur.execute("DROP TRIGGER reject_comment_report")
            cur.close()
        self.assertEqual(self.client.post(target, data=data).status_code, 303)
        self.assertEqual(len(self.report_rows()), len(before) + 1)

    def test_report_allows_visible_reply_when_parent_is_moderated(self):
        data = self.new_report_data(comment_id=21)
        cur = self.server.cursor()
        cur.execute("UPDATE content SET status = 'hidden' WHERE content_id = 20")
        self.server.commit()
        try:
            target = "/review/5/comment/21/report"
            self.assertEqual(self.client.get(target).status_code, 200)
            self.assertEqual(self.client.post(target, data=data).status_code, 303)
            self.assertEqual(self.client.get("/review/5/comment/20/report").status_code, 404)
            self.assertEqual(self.report_rows()[-1][:3], (2, 21, 'spam'))
        finally:
            cur.execute("UPDATE content SET status = 'visible' WHERE content_id = 20")
            self.server.commit()
            cur.close()

    def test_review_report_saves_session_reporter_and_shows_confirmation(self):
        data = self.new_report_data(reporter_id="3", content_id="20")
        before = self.report_rows()
        response = self.client.post("/review/5/report", data=data)
        self.assertEqual(response.status_code, 303)
        self.assertEqual(urlsplit(response.location).path, "/review/5")
        self.assertEqual(self.report_rows(), before + [(2, 5, 'spam', data['summary'].strip(), None)])
        page = self.client.get(response.location)
        self.assertEqual(page.status_code, 200)
        self.assertIn("Your report was submitted. Thank you.", page.get_data(as_text=True))
        self.assertNotIn(data["summary"].strip(), page.get_data(as_text=True))
        self.assertEqual(self.client.post("/review/5/report", data=data).status_code, 400)
        self.assertEqual(len(self.report_rows()), len(before) + 1)

    def test_review_report_accepts_optional_summary_and_500_unicode_characters(self):
        for summary in (None, " \n ", "\u00e9" * 500):
            with self.subTest(summary_length=len(summary) if summary else 0):
                data = self.new_report_data(reason="personal attack")
                if summary is None:
                    data.pop("summary")
                else:
                    data["summary"] = summary
                before = self.report_rows()
                response = self.client.post("/review/5/report", data=data)
                self.assertEqual(response.status_code, 303)
                stored_summary = (summary.strip() or None) if summary is not None else None
                self.assertEqual(self.report_rows(), before + [(2, 5, 'personal attack', stored_summary, None)])

    def test_review_report_rejects_invalid_reason_or_long_summary(self):
        data = self.new_report_data()
        before = self.report_rows()
        for changes, message in (
            ({"reason": ""}, "Please choose a reason for your report."),
            ({"reason": "invalid"}, "Please choose a reason for your report."),
            ({"reason": "SPAM"}, "Please choose a reason for your report."),
            ({"summary": "x" * 501}, "Please keep the summary to 500 characters or fewer."),
            ({"summary": "\u00e9" * 501}, "Please keep the summary to 500 characters or fewer."),
        ):
            with self.subTest(error=message):
                response = self.client.post("/review/5/report", data={**data, **changes})
                self.assertEqual(response.status_code, 400)
                self.assertIn(message, response.get_data(as_text=True))
                self.assertEqual(self.report_rows(), before)

    def test_review_report_invalid_tokens_preserve_and_escape_form_values(self):
        data = self.new_report_data(reason="harassment", summary='<script>alert("report")</script>')
        before = self.report_rows()
        for token in (None, "invalid", "\u00e9"):
            with self.subTest(token=token):
                submitted = {**data, "report_csrf_token": token}
                if token is None:
                    submitted.pop("report_csrf_token")
                response = self.client.post("/review/5/report", data=submitted)
                self.assertEqual(response.status_code, 400)
                html = response.get_data(as_text=True)
                self.assertIn("Your form expired.", html)
                self.assertIn('value="harassment" selected', html)
                self.assertIn(str(escape(data["summary"])), html)
                self.assertNotIn(data["summary"], html)
                self.assertEqual(self.report_rows(), before)

    def test_review_report_rejects_unavailable_reviews_and_comment_ids(self):
        data = self.new_report_data()
        before = self.report_rows()
        for review_id in (2, 3, 999999, 20, 0, 2 ** 40):
            with self.subTest(review_id=review_id):
                self.assertEqual(self.client.get(f"/review/{review_id}/report").status_code, 404)
                self.assertEqual(self.client.post(f"/review/{review_id}/report", data=data).status_code, 404)
                self.assertEqual(self.report_rows(), before)

    def test_review_report_failed_insert_preserves_form_and_allows_retry(self):
        data = self.new_report_data()
        cur = self.server.cursor()
        cur.execute("""
            CREATE TRIGGER reject_report_insert
            BEFORE INSERT ON report FOR EACH ROW
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Forced report insert failure'
        """)
        try:
            before = self.report_rows()
            with self.assertLogs(self.app.logger, level="ERROR"):
                response = self.client.post("/review/5/report", data=data)
            self.assertEqual(response.status_code, 500)
            html = response.get_data(as_text=True)
            self.assertIn("We couldn&#39;t submit your report. Please try again.", html)
            self.assertIn('value="spam" selected', html)
            self.assertIn(data["summary"], html)
            self.assertNotIn("Forced report insert failure", html)
            self.assertEqual(self.report_rows(), before)
        finally:
            cur.execute("DROP TRIGGER reject_report_insert")
            cur.close()
        self.assertEqual(self.client.post("/review/5/report", data=data).status_code, 303)
        self.assertEqual(len(self.report_rows()), len(before) + 1)

    def test_actions_lead_to_login_and_return_to_review(self):
        html = self.client.get("/review/1").get_data(as_text=True)
        links = Links(html).links
        for label in ("Vote", "Reply", "Report"):
            with self.subTest(action=label):
                target = urlsplit(links[label])
                self.assertEqual(target.path, "/login")
                expected_next = "/review/1/report" if label == "Report" else "/review/1"
                self.assertEqual(parse_qs(target.query)["next"], [expected_next])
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

    def test_review_php_links_follow_proxy_prefix_and_explicit_url(self):
        headers = {"X-Forwarded-Prefix": "/~student/ryp/app.php"}
        for configured, expected in (("", "/~student/ryp"),
                                     ("https://example.com/ryp/", "https://example.com/ryp")):
            with self.subTest(php_url=configured), patch.dict(os.environ, PHP_URL=configured):
                response = self.client.get("/review/1", headers=headers)
                self.assertEqual(response.status_code, 200)
                links = Links(response.get_data(as_text=True)).links
                self.assertEqual(links["Browse professors"], expected + "/")
                self.assertEqual(links["\u2190 Back to professor"], expected + "/professorpage.php?id=1")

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
        self.assertIn('<button type="submit">Submit review</button>', html)
        self.assertIn('name="csrf_token"', html)

    def test_new_review_saves_all_rows_and_redirects(self):
        data = self.new_review_data(tags=["1", "2", "1"], user_id="3")
        before = self.row_counts()
        response = self.client.post("/review/new", data=data)
        self.assertEqual(response.status_code, 303)
        review_id = int(urlsplit(response.location).path.rsplit("/", 1)[1])
        self.assertEqual(self.row_counts(), tuple(a + b for a, b in zip(before, (1, 1, 2))))
        cur = self.server.cursor()
        cur.execute("""
            SELECT c.user_id, c.content_type, c.body, c.status,
                   r.teaching_id, r.rating, r.difficulty, r.grade,
                   r.attendance, r.textbook, r.would_retake
            FROM content AS c JOIN review AS r ON r.review_id = c.content_id
            WHERE r.review_id = ?
        """, (review_id,))
        self.assertEqual(cur.fetchone(), (
            2, 'review', data['body'].strip(), 'visible', 1, 5, 3, 'A-', 0, 1, 0,
        ))
        cur.execute("SELECT tag_id FROM review_tag WHERE review_id = ? ORDER BY tag_id", (review_id,))
        self.assertEqual(cur.fetchall(), [(1,), (2,)])
        cur.close()
        page = self.client.get(response.location)
        self.assertEqual(page.status_code, 200)
        self.assertIn("Your review was posted.", page.get_data(as_text=True))
        self.assertIn(data["body"].strip(), page.get_data(as_text=True))

    def test_new_review_accepts_no_tags_and_unspecified_optional_fields(self):
        data = self.new_review_data(tags=[], grade="", attendance="", textbook="", would_retake="1")
        before = self.row_counts()
        response = self.client.post("/review/new", data=data)
        self.assertEqual(response.status_code, 303)
        review_id = int(urlsplit(response.location).path.rsplit("/", 1)[1])
        self.assertEqual(self.row_counts(), tuple(a + b for a, b in zip(before, (1, 1, 0))))
        cur = self.server.cursor()
        cur.execute("SELECT grade, attendance, textbook, would_retake FROM review WHERE review_id = ?", (review_id,))
        self.assertEqual(cur.fetchone(), (None, None, None, 1))
        cur.close()

    def test_new_review_rejects_invalid_values_without_inserts(self):
        data = self.new_review_data()
        before = self.row_counts()
        invalid_cases = [
            ({"teaching_id": ""}, "Please choose a valid professor"),
            ({"teaching_id": "invalid"}, "Please choose a valid professor"),
            ({"teaching_id": "999999"}, "Please choose a valid professor"),
            ({"body": " \n "}, "Please write a review."),
            ({"body": "x" * 65536}, "Your review is too long."),
            ({"body": "\u00e9" * 32768}, "Your review is too long."),
            ({"rating": "0"}, "Rating must be a whole number"),
            ({"rating": "6"}, "Rating must be a whole number"),
            ({"rating": "1.5"}, "Rating must be a whole number"),
            ({"difficulty": ""}, "Difficulty must be a whole number"),
            ({"difficulty": "0"}, "Difficulty must be a whole number"),
            ({"difficulty": "6"}, "Difficulty must be a whole number"),
            ({"grade": "Z"}, "Please choose a valid grade"),
            ({"attendance": "true"}, "Attendance must be Yes, No or Not specified."),
            ({"textbook": "invalid"}, "Textbook must be Yes, No or Not specified."),
            ({"would_retake": ""}, "Please choose whether you would take"),
            ({"would_retake": "on"}, "Please choose whether you would take"),
            ({"tags": ["999999"]}, "Please choose tags from the available options."),
            ({"tags": ["invalid"]}, "Please choose tags from the available options."),
        ]
        for changes, message in invalid_cases:
            with self.subTest(fields=list(changes), error=message):
                response = self.client.post("/review/new", data={**data, **changes})
                self.assertEqual(response.status_code, 400)
                self.assertIn(message, response.get_data(as_text=True))
                self.assertEqual(self.row_counts(), before)

    def test_new_review_preserves_form_values_and_escapes_text_on_error(self):
        data = self.new_review_data(body='<script>alert("review")</script>', rating="6", tags=["2"])
        response = self.client.post("/review/new", data=data)
        self.assertEqual(response.status_code, 400)
        html = response.get_data(as_text=True)
        self.assertIn(str(escape(data["body"])), html)
        self.assertNotIn(data["body"], html)
        self.assertIn('value="6" required', html)
        self.assertIn('value="1" selected>Test Professor', html)
        self.assertIn('value="A-" selected', html)
        self.assertIn('name="tags" value="2" checked', html)

    def test_new_review_rejects_missing_or_invalid_form_tokens(self):
        data = self.new_review_data()
        before = self.row_counts()
        for token in (None, "invalid", "\u00e9"):
            with self.subTest(token=token):
                submitted = {**data, "csrf_token": token}
                if token is None:
                    submitted.pop("csrf_token")
                response = self.client.post("/review/new", data=submitted)
                self.assertEqual(response.status_code, 400)
                self.assertIn("Your form expired.", response.get_data(as_text=True))
                self.assertEqual(self.row_counts(), before)

    def test_new_review_rolls_back_all_rows_if_second_tag_insert_fails(self):
        data = self.new_review_data()
        cur = self.server.cursor()
        cur.execute("""
            CREATE TRIGGER reject_second_review_tag
            BEFORE INSERT ON review_tag FOR EACH ROW
            BEGIN
                IF NEW.tag_id = 2 THEN
                    SIGNAL SQLSTATE '45000'
                    SET MESSAGE_TEXT = 'Forced second-tag failure';
                END IF;
            END
        """)
        try:
            before = self.row_counts()
            with self.assertLogs(self.app.logger, level="ERROR"):
                response = self.client.post("/review/new", data=data)
            self.assertEqual(response.status_code, 500)
            html = response.get_data(as_text=True)
            self.assertIn("We couldn&#39;t save your review. Please try again.", html)
            self.assertNotIn("Forced second-tag failure", html)
            self.assertIn(data["body"], html)
            self.assertEqual(self.row_counts(), before)
        finally:
            cur.execute("DROP TRIGGER reject_second_review_tag")
            cur.close()

        # After the database failure is removed, the same form can be retried.
        self.assertEqual(self.client.post("/review/new", data=data).status_code, 303)

    def delete_test_content(self, content_ids):
        self.server.rollback()
        cur = self.server.cursor()
        for content_id in content_ids:
            cur.execute("DELETE FROM content WHERE content_id = ?", (content_id,))
        self.server.commit()
        cur.close()

    def own_review_fixture(self):
        self.server.rollback()
        cur = self.server.cursor()
        cur.execute("INSERT INTO content (user_id, content_type, body) VALUES (2, 'review', ?)",
                    ('Original <script>alert("own review")</script>',))
        review_id = cur.lastrowid
        cur.execute("""
            INSERT INTO review (review_id, teaching_id, rating, difficulty, grade,
                                attendance, textbook, would_retake)
            VALUES (?, 1, 4, 2, 'B+', 0, NULL, 1)
        """, (review_id,))
        cur.execute("INSERT INTO review_tag VALUES (?, 1)", (review_id,))
        self.server.commit()
        cur.close()
        self.addCleanup(self.delete_test_content, [review_id])
        return review_id

    def own_review_form(self, review_id, action="edit", **changes):
        with self.client.session_transaction() as session:
            session.clear()
            session["user_id"] = 2
            session["username"] = "student2"
            session["user_type"] = "user"
        response = self.client.get(f"/review/{review_id}/{action}")
        self.assertEqual(response.status_code, 200)
        token = re.search(r'name="csrf_token" value="([^"]+)"', response.get_data(as_text=True))
        self.assertIsNotNone(token)
        data = {"csrf_token": token.group(1)}
        if action == "edit":
            data.update(teaching_id="1", body="  Updated own review.  ", rating="3", difficulty="4",
                        grade="A-", attendance="1", textbook="0", would_retake="0", tags=["2"])
        data.update(changes)
        return data

    def review_thread_fixture(self, review_id):
        cur = self.server.cursor()
        content_ids = []
        parent = None
        for status in ("visible", "visible", "hidden", "removed"):
            cur.execute("INSERT INTO content (user_id, content_type, body, status) VALUES (3, 'comment', ?, ?)",
                        (f"Thread {status}", status))
            content_ids.append(cur.lastrowid)
            cur.execute("INSERT INTO comment VALUES (?, ?, ?)", (cur.lastrowid, review_id, parent))
            parent = content_ids[-1]
        for content_id in [review_id, *content_ids]:
            cur.execute("INSERT INTO vote (content_id, user_id, value) VALUES (?, 1, 1)", (content_id,))
            cur.execute("INSERT INTO report (content_id, reporter_id, reason) VALUES (?, 1, 'spam')", (content_id,))
        self.server.commit()
        cur.close()
        self.addCleanup(self.delete_test_content, content_ids)
        return [review_id, *content_ids]

    def review_state(self, content_ids):
        self.server.rollback()
        cur = self.server.cursor()
        result = {}
        placeholders = ", ".join("?" for _ in content_ids)
        for table, key in (("content", "content_id"), ("review", "review_id"), ("comment", "comment_id"),
                           ("review_tag", "review_id"), ("vote", "content_id"), ("report", "content_id")):
            cur.execute(f"SELECT * FROM {table} WHERE {key} IN ({placeholders}) ORDER BY 1", content_ids)
            result[table] = cur.fetchall()
        cur.close()
        return result

    def test_own_review_actions_require_login_and_return_to_form(self):
        review_id = self.own_review_fixture()
        for action in ("edit", "delete"):
            for method in ("GET", "POST"):
                with self.subTest(action=action, method=method):
                    target = f"/review/{review_id}/{action}"
                    response = self.client.open(target, method=method)
                    self.assertEqual(response.status_code, 302)
                    self.assertEqual(parse_qs(urlsplit(response.location).query)["next"], [target])
        response = self.client.post(response.location, data={
            "username": "student2", "password": "ReviewTest123!", "next": target,
        }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.request.path, target)

    def test_own_review_actions_refuse_other_users_and_admins(self):
        review_id = self.own_review_fixture()
        before = self.review_state([review_id])
        for user_id, user_type in ((1, "user"), (4, "admin")):
            with self.client.session_transaction() as session:
                session["user_id"] = user_id
                session["user_type"] = user_type
            for action in ("edit", "delete"):
                for method in ("GET", "POST"):
                    with self.subTest(user_id=user_id, action=action, method=method):
                        response = self.client.open(f"/review/{review_id}/{action}", method=method,
                                                    data={"user_id": "2", "content_id": str(review_id)})
                        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.review_state([review_id]), before)

    def test_own_review_actions_reject_missing_reviews_and_comment_ids(self):
        with self.client.session_transaction() as session:
            session["user_id"] = 2
        for review_id in (0, 999999, 10, 2 ** 40):
            for action in ("edit", "delete"):
                for method in ("GET", "POST"):
                    with self.subTest(review_id=review_id, action=action, method=method):
                        self.assertEqual(self.client.open(f"/review/{review_id}/{action}", method=method).status_code, 404)

    def test_own_review_links_and_prefilled_edit_form(self):
        review_id = self.own_review_fixture()
        self.assertNotIn("Edit your review", self.client.get(f"/review/{review_id}").get_data(as_text=True))
        before = self.review_state([review_id])
        self.own_review_form(review_id)
        html = self.client.get(f"/review/{review_id}").get_data(as_text=True)
        links = Links(html).links
        self.assertEqual(links["Edit your review"], f"/review/{review_id}/edit")
        self.assertEqual(links["Delete your review"], f"/review/{review_id}/delete")
        self.assertNotIn("Edit your review", self.client.get("/review/1").get_data(as_text=True))
        html = self.client.get(f"/review/{review_id}/edit").get_data(as_text=True)
        for text in ('action="/review/' + str(review_id) + '/edit"', 'value="1" selected>Test Professor',
                     'name="rating" type="number" min="1" max="5" step="1" value="4"',
                     'value="B+" selected', 'name="tags" value="1" checked',
                     'Original &lt;script&gt;', 'value="0" selected>No'):
            self.assertIn(text, html)
        self.assertNotIn("<script>", html)
        self.assertEqual(self.review_state([review_id]), before)

    def test_edit_own_review_updates_fields_tags_and_preserves_related_data(self):
        review_id = self.own_review_fixture()
        content_ids = self.review_thread_fixture(review_id)
        before = self.review_state(content_ids)
        data = self.own_review_form(review_id, tags=["2", "2"], user_id="3", status="visible")
        response = self.client.post(f"/review/{review_id}/edit", data=data)
        self.assertEqual(response.status_code, 303)
        self.assertEqual(urlsplit(response.location).path, f"/review/{review_id}")
        after = self.review_state(content_ids)
        cur = self.server.cursor()
        cur.execute("SELECT user_id, body, status FROM content WHERE content_id = ?", (review_id,))
        self.assertEqual(cur.fetchone(), (2, "Updated own review.", "visible"))
        cur.execute("SELECT teaching_id, rating, difficulty, grade, attendance, textbook, would_retake FROM review WHERE review_id = ?", (review_id,))
        self.assertEqual(cur.fetchone(), (1, 3, 4, 'A-', 1, 0, 0))
        cur.close()
        self.assertEqual(after["review_tag"], [(review_id, 2)])
        for table in ("comment", "vote", "report"):
            self.assertEqual(after[table], before[table])
        self.assertEqual(after["content"][0][4], before["content"][0][4])  # Original creation date.
        self.assertIn("Your review was updated.", self.client.get(response.location).get_data(as_text=True))

    def test_edit_own_review_accepts_empty_optional_fields_and_keeps_moderation_status(self):
        review_id = self.own_review_fixture()
        for status in ("hidden", "removed"):
            with self.subTest(status=status):
                self.content_status(review_id, status)
                data = self.own_review_form(review_id, tags=[], grade="", attendance="", textbook="", status="visible")
                response = self.client.post(f"/review/{review_id}/edit", data=data, follow_redirects=True)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.request.path, f"/review/{review_id}/edit")
                self.assertIn("Your review was updated.", response.get_data(as_text=True))
                self.assertIn(f"This review is {status}.", response.get_data(as_text=True))
                self.assertEqual(self.content_status(review_id), status)
                self.assertEqual(self.client.get(f"/review/{review_id}").status_code, 404)
                state = self.review_state([review_id])
                self.assertEqual(state["review_tag"], [])
                self.assertEqual(state["review"][0][4:7], (None, None, None))

    def test_edit_own_review_rejects_invalid_fields_and_preserves_escaped_input(self):
        review_id = self.own_review_fixture()
        data = self.own_review_form(review_id)
        before = self.review_state([review_id])
        for changes in ({"body": " "}, {"body": "\u00e9" * 32768}, {"rating": "6"},
                        {"difficulty": "1.5"}, {"teaching_id": "999999"}, {"grade": "Z"},
                        {"attendance": "yes"}, {"textbook": "yes"}, {"would_retake": ""},
                        {"tags": ["999999"]}):
            with self.subTest(fields=list(changes)):
                response = self.client.post(f"/review/{review_id}/edit", data={**data, **changes})
                self.assertEqual(response.status_code, 400)
                self.assertEqual(self.review_state([review_id]), before)
        data.update(body='<script>alert("edit")</script>', rating="6")
        html = self.client.post(f"/review/{review_id}/edit", data=data).get_data(as_text=True)
        self.assertIn(str(escape(data["body"])), html)
        self.assertNotIn("<script>", html)
        self.assertIn('name="tags" value="2" checked', html)

    def test_own_review_actions_reject_missing_and_invalid_tokens(self):
        review_id = self.own_review_fixture()
        before = self.review_state([review_id])
        for action in ("edit", "delete"):
            data = self.own_review_form(review_id, action)
            for token in (None, "invalid", "\u00e9"):
                with self.subTest(action=action, token=token):
                    submitted = {**data, "csrf_token": token}
                    if token is None:
                        submitted.pop("csrf_token")
                    self.assertEqual(self.client.post(f"/review/{review_id}/{action}", data=submitted).status_code, 400)
                    self.assertEqual(self.review_state([review_id]), before)

    def test_edit_own_review_rolls_back_all_changes_after_tag_failure(self):
        review_id = self.own_review_fixture()
        data = self.own_review_form(review_id)
        before = self.review_state([review_id])
        cur = self.server.cursor()
        cur.execute("""
            CREATE TRIGGER reject_edit_tag BEFORE INSERT ON review_tag FOR EACH ROW
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Forced edit tag failure'
        """)
        try:
            with self.assertLogs(self.app.logger, level="ERROR"):
                response = self.client.post(f"/review/{review_id}/edit", data=data)
            self.assertEqual(response.status_code, 500)
            self.assertIn("Please try again.", response.get_data(as_text=True))
            self.assertNotIn("Forced edit tag failure", response.get_data(as_text=True))
            self.assertIn('name="tags" value="2" checked', response.get_data(as_text=True))
            self.assertEqual(self.review_state([review_id]), before)
        finally:
            cur.execute("DROP TRIGGER reject_edit_tag")
            cur.close()
        self.assertEqual(self.client.post(f"/review/{review_id}/edit", data=data).status_code, 303)

    def test_delete_own_review_get_confirms_without_deleting(self):
        review_id = self.own_review_fixture()
        before = self.review_state([review_id])
        self.own_review_form(review_id, "delete")
        html = self.client.get(f"/review/{review_id}/delete").get_data(as_text=True)
        self.assertIn("Delete review permanently", html)
        self.assertIn("Original &lt;script&gt;", html)
        self.assertNotIn("<script>", html)
        self.assertEqual(Links(html).links["Cancel"], f"/review/{review_id}")
        self.assertEqual(self.review_state([review_id]), before)

    def test_delete_own_review_removes_nested_content_and_all_related_rows(self):
        review_id = self.own_review_fixture()
        content_ids = self.review_thread_fixture(review_id)
        unrelated = self.review_state([1, 10, 13])
        data = self.own_review_form(review_id, "delete", user_id="1", content_id="1")
        response = self.client.post(f"/review/{review_id}/delete", data=data)
        self.assertEqual(response.status_code, 303)
        self.assertEqual(urlsplit(response.location).path, "/")
        self.assertEqual(self.review_state(content_ids), {key: [] for key in unrelated})
        self.assertEqual(self.review_state([1, 10, 13]), unrelated)
        self.assertEqual(self.client.get(f"/review/{review_id}").status_code, 404)
        self.assertIn("Your review was deleted.", self.client.get(response.location).get_data(as_text=True))

    def test_delete_own_review_handles_no_comments_and_moderated_reviews(self):
        for status in ("visible", "hidden", "removed"):
            with self.subTest(status=status):
                review_id = self.own_review_fixture()
                self.content_status(review_id, status)
                data = self.own_review_form(review_id, "delete")
                target = f"/review/{review_id}/delete"
                self.assertEqual(self.client.post(target, data=data).status_code, 303)
                self.assertTrue(all(rows == [] for rows in self.review_state([review_id]).values()))
                self.assertEqual(self.client.post(target, data=data).status_code, 404)

    def test_delete_own_review_rolls_back_comments_and_related_rows_on_failure(self):
        review_id = self.own_review_fixture()
        content_ids = self.review_thread_fixture(review_id)
        data = self.own_review_form(review_id, "delete")
        before = self.review_state(content_ids)
        cur = self.server.cursor()
        cur.execute("""
            CREATE TRIGGER reject_review_delete BEFORE DELETE ON content FOR EACH ROW
            BEGIN
                IF OLD.content_type = 'review' THEN
                    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Forced review delete failure';
                END IF;
            END
        """)
        try:
            with self.assertLogs(self.app.logger, level="ERROR"):
                response = self.client.post(f"/review/{review_id}/delete", data=data)
            self.assertEqual(response.status_code, 500)
            self.assertIn("Please try again.", response.get_data(as_text=True))
            self.assertNotIn("Forced review delete failure", response.get_data(as_text=True))
            self.assertEqual(self.review_state(content_ids), before)
        finally:
            cur.execute("DROP TRIGGER reject_review_delete")
            cur.close()
        self.assertEqual(self.client.post(f"/review/{review_id}/delete", data=data).status_code, 303)


if __name__ == "__main__":
    unittest.main()
