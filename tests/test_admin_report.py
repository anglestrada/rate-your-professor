import os
from pathlib import Path
import re
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

import mariadb

ADMIN, S2, S3, S4 = 1, 2, 3, 4
SQL = Path(__file__).resolve().parents[1] / "sql"


def run_sql_file(cur, name):
    text = re.sub(r"--[^\n]*", "", (SQL / name).read_text())
    delimiter = ";"
    lines = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.upper().startswith("DELIMITER "):
            delimiter = stripped.split()[1]
            continue
        lines.append(line)
        if stripped.endswith(delimiter):
            statement = "\n".join(lines).strip()[:-len(delimiter)].strip()
            lines = []
            if statement:
                cur.execute(statement)


def page_text(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


@unittest.skipUnless(
    os.getenv("REVIEW_TEST_DB_HOST"),
    "Set REVIEW_TEST_DB_HOST to an isolated MariaDB server to run these tests.",
)
class AdminReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        settings = {
            "DB_HOST": os.environ["REVIEW_TEST_DB_HOST"],
            "DB_PORT": os.getenv("REVIEW_TEST_DB_PORT", "3306"),
            "DB_USER": os.getenv("REVIEW_TEST_DB_USER", "root"),
            "DB_PASSWORD": os.getenv("REVIEW_TEST_DB_PASSWORD", ""),
            "DB_NAME": f"ryp_report_test_{uuid4().hex}",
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
        run_sql_file(cur, "tables.sql")
        run_sql_file(cur, "views.sql")

        cur.execute("INSERT INTO department VALUES (1, 'CMPS', 'Computer Science'),"
                    " (2, 'MATH', 'Mathematics')")
        cur.execute("INSERT INTO professor VALUES (1, 1, 'Ada', 'Lovelace', NULL),"
                    " (2, 1, 'Alan', 'Turing', NULL), (3, 2, 'Emmy', 'Noether', NULL)")
        cur.execute("INSERT INTO course VALUES (1, 1, 'CMPS', '3420', 'Database Systems'),"
                    " (2, 2, 'MATH', '2510', 'Calculus I')")
        cur.execute("INSERT INTO term VALUES (1, 'Fall', 2025), (2, 'Spring', 2026)")
        cur.execute("INSERT INTO teaching VALUES (1, 1, 1, 1, 'In-Person'),"
                    " (2, 2, 1, 2, 'In-Person'), (3, 3, 2, 2, 'In-Person')")
        cur.executemany(
            "INSERT INTO users (user_id, email, username, password_hash, user_type, created_at)"
            " VALUES (?, ?, ?, 'x', ?, '2025-01-01')",
            [(1, "admin@example.com", "admin", "admin"),
             (2, "s2@example.com", "s2", "user"),
             (3, "s3@example.com", "s3", "user"),
             (4, "s4@example.com", "s4", "user")],
        )
        cur.executemany(
            "INSERT INTO content (content_id, user_id, content_type, body, created_at, status)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            [(1, S2, "review", "Clear lectures", "2025-12-01", "visible"),
             (2, S3, "review", "Good labs", "2025-12-02", "visible"),
             (3, S2, "review", "Hard exams", "2026-05-01", "visible"),
             (4, S3, "review", "Fair grader", "2026-05-02", "visible"),
             (5, S4, "review", "Selling my textbook", "2026-05-03", "hidden"),
             (10, S2, "comment", "Was the final hard?", "2026-05-04", "visible"),
             (11, S3, "comment", "Not really", "2026-05-05", "visible"),
             (12, S3, "comment", "Agreed", "2026-05-06", "visible")],
        )
        cur.executemany(
            "INSERT INTO review (review_id, teaching_id, rating, difficulty, would_retake)"
            " VALUES (?, ?, ?, ?, ?)",
            [(1, 1, 5, 4, 1), (2, 1, 4, 2, 1), (3, 2, 2, 5, 0), (4, 3, 3, 3, 1), (5, 3, 1, 1, 0)],
        )
        cur.executemany("INSERT INTO comment VALUES (?, ?, ?)",
                        [(10, 4, None), (11, 4, 10), (12, 1, None)])
        cur.execute("INSERT INTO report (reporter_id, content_id, reason) VALUES"
                    " (2, 5, 'spam'), (3, 5, 'off-topic')")
        cur.execute("INSERT INTO tag VALUES (1, 'Clear lectures')")

        run_sql_file(cur, "triggers.sql")
        run_sql_file(cur, "procedures.sql")
        cur.close()

        environment = patch.dict(os.environ, settings)
        environment.start()
        cls.addClassCleanup(environment.stop)
        from flask_app.app import app
        cls.app = app
        config = patch.dict(app.config, TESTING=True, SECRET_KEY="report-test-key")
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
            s["user_type"] = "admin" if user_id == ADMIN else "user"
            s["username"] = "admin" if user_id == ADMIN else f"s{user_id}"

    def query(self, sql, params=()):
        cur = self.server.cursor()
        cur.execute(sql, params)
        rows = cur.fetchall() if cur.description else None
        cur.close()
        return rows

    def token(self, url):
        html = self.client.get(url).get_data(as_text=True)
        return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)

    def test_only_admins_reach_the_pages(self):
        pages = ("/admin/statistics", "/admin/statistics/departments.csv", "/admin/activity")
        for page in pages:
            self.assertEqual(self.client.get(page).status_code, 302)
        self.login(S2)
        for page in pages:
            self.assertEqual(self.client.get(page).status_code, 403)

    def test_statistics_page(self):
        self.login(ADMIN)
        response = self.client.get("/admin/statistics")
        self.assertEqual(response.status_code, 200)
        text = page_text(response.get_data(as_text=True))
        for row in ("CMPS Computer Science 2 3 3.67 3.67 67",
                    "MATH Mathematics 1 1 3.00 3.00 100",
                    "Ada Lovelace CMPS 2 4.50 3.00 100",
                    "Fall 2025 2 4.50 3.00 100",
                    "Spring 2026 2 2.50 4.00 50",
                    "2025 2 2 1.00 0.50",
                    "2026 3 3 1.00 0.75"):
            self.assertIn(row, text)

    def test_csv_download(self):
        self.login(ADMIN)
        response = self.client.get("/admin/statistics/departments.csv")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "text/csv")
        self.assertIn('attachment; filename="ryp-departments-',
                      response.headers["Content-Disposition"])
        lines = response.get_data(as_text=True).splitlines()
        self.assertEqual(lines[0], "Code,Department,Professors,Reviews,"
                                   "Avg rating,Avg difficulty,Would retake %")
        self.assertIn("CMPS,Computer Science,2,3,3.67,3.67,67", lines)
        years = self.client.get("/admin/statistics/years.csv").get_data(as_text=True)
        self.assertIn("2026,3,3,1.00,0.75", years.splitlines())
        self.assertEqual(self.client.get("/admin/statistics/nope.csv").status_code, 404)

    def test_dashboard_uses_the_report_queue(self):
        self.login(ADMIN)
        html = self.client.get("/admin").get_data(as_text=True)
        self.assertIn("2 open on 1 posts", html)
        self.assertIn('href="/admin/statistics"', html)
        self.assertIn('href="/admin/activity"', html)

    def test_activity_log_shows_what_the_triggers_saved(self):
        self.query("UPDATE review SET rating = 1 WHERE review_id = 2")
        self.addCleanup(self.query, "UPDATE review SET rating = 4 WHERE review_id = 2")
        self.query("DELETE FROM content WHERE content_id = 12")
        self.login(ADMIN)
        response = self.client.get("/admin/activity")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn("4 &rarr; 1", html)
        self.assertIn("Ada Lovelace", html)
        self.assertIn("Agreed", html)

    def test_second_review_of_a_section_is_refused(self):
        self.login(S2)
        before = self.query("SELECT COUNT(*) FROM content")[0][0]
        response = self.client.post("/review/new", data={
            "csrf_token": self.token("/review/new"), "teaching_id": "1",
            "body": "Trying again", "rating": "5", "difficulty": "3",
            "would_retake": "1",
        })
        self.assertEqual(response.status_code, 400)
        self.assertIn("You already reviewed this section", response.get_data(as_text=True))
        self.assertEqual(self.query("SELECT COUNT(*) FROM content")[0][0], before)

    def test_edit_my_comment(self):
        self.login(S3)
        self.assertIn('href="/account/comment/11/edit"',
                      self.client.get("/account").get_data(as_text=True))
        self.assertEqual(self.client.get("/account/comment/10/edit").status_code, 404)
        token = self.token("/account/comment/11/edit")

        response = self.client.post("/account/comment/11/edit",
                                    data={"csrf_token": token, "body": "   "})
        self.assertIn("Comment cannot be empty", response.get_data(as_text=True))

        response = self.client.post("/account/comment/11/edit",
                                    data={"csrf_token": "wrong", "body": "No"})
        self.assertIn("Your form expired", response.get_data(as_text=True))

        response = self.client.post("/account/comment/11/edit",
                                    data={"csrf_token": token, "body": "Not at all"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.query("SELECT body FROM content WHERE content_id = 11"),
                         [("Not at all",)])

    def test_delete_my_comment(self):
        self.login(S3)
        token = self.token("/account/comment/11/edit")
        self.client.post("/account/comment/10/delete", data={"csrf_token": token})
        self.assertEqual(self.query("SELECT COUNT(*) FROM content WHERE content_id = 10"), [(1,)])

        self.login(S2)
        token = self.token("/account/comment/10/edit")
        response = self.client.post("/account/comment/10/delete", data={"csrf_token": token})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.query("SELECT COUNT(*) FROM content WHERE content_id = 10"), [(0,)])
        self.assertEqual(self.query("SELECT parent_comment_id FROM comment WHERE comment_id = 11"),
                         [(None,)])
        self.assertEqual(self.query("SELECT body FROM deleted_content WHERE content_id = 10"),
                         [("Was the final hard?",)])

    def test_api_needs_an_admin(self):
        pages = ("/api/admin/statistics", "/api/admin/activity", "/api/admin/summary")
        for page in pages:
            self.assertEqual(self.client.get(page).status_code, 401)
        self.login(S2)
        for page in pages:
            self.assertEqual(self.client.get(page).status_code, 403)

    def test_api_statistics(self):
        self.login(ADMIN)
        response = self.client.get("/api/admin/statistics")
        self.assertEqual(response.status_code, 200)
        reports = {report["name"]: report for report in response.get_json()["reports"]}
        self.assertEqual(list(reports), ["departments", "professors", "terms", "years"])
        rows = [[str(cell) for cell in row] for row in reports["departments"]["rows"]]
        self.assertIn(["CMPS", "Computer Science", "2", "3", "3.67", "3.67", "67"], rows)
        rows = [[str(cell) for cell in row] for row in reports["years"]["rows"]]
        self.assertIn(["2026", "3", "3", "1.00", "0.75"], rows)
        counts = self.client.get("/api/admin/summary").get_json()["counts"]
        self.assertEqual((int(counts["reports"]), counts["reported"]), (2, 1))

    def test_api_comment_procedures(self):
        self.login(S4)
        response = self.client.post("/api/reviews/4/comments", json={"body": "Thanks"})
        self.assertEqual(response.status_code, 201)
        comment_id = response.get_json()["comment_id"]
        self.assertEqual(self.query("SELECT user_id, review_id FROM content JOIN comment"
                                    " ON comment_id = content_id WHERE content_id = ?",
                                    (comment_id,)), [(S4, 4)])
        mine = self.client.get("/api/account").get_json()["comments"]
        self.assertIn(comment_id, [comment["comment_id"] for comment in mine])

        url = f"/api/comments/{comment_id}"
        response = self.client.put(url, json={"body": "   "})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json()["error"], "Comment cannot be empty")
        self.assertEqual(self.client.put(url, json={"body": "Thank you"}).status_code, 200)
        self.assertEqual(self.query("SELECT body FROM content WHERE content_id = ?",
                                    (comment_id,)), [("Thank you",)])

        self.login(S2)
        self.assertEqual(self.client.put(url, json={"body": "Mine now"}).status_code, 403)
        self.assertEqual(self.client.delete(url, json={}).status_code, 403)
        self.assertEqual(self.client.delete("/api/comments/999999", json={}).status_code, 404)

        self.login(S4)
        self.assertEqual(self.client.delete(url, json={}).status_code, 200)
        self.assertEqual(self.query("SELECT COUNT(*) FROM content WHERE content_id = ?",
                                    (comment_id,)), [(0,)])
        self.assertEqual(self.query("SELECT body FROM deleted_content WHERE content_id = ?",
                                    (comment_id,)), [("Thank you",)])

    def test_api_second_review_of_a_section_is_refused(self):
        self.login(S2)
        response = self.client.post("/api/reviews", json={
            "teaching_id": 1, "body": "Trying again", "rating": 5, "difficulty": 3,
            "would_retake": True,
        })
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json()["errors"],
                         ["You already reviewed this section. Edit your review instead."])

    def test_review_edit_cannot_move_to_a_section_already_reviewed(self):
        self.login(S2)
        api_url = "/api/reviews/3"
        edit_url = "/review/3/edit"
        payload = {
            "teaching_id": "1", "body": "Moving to my other section", "rating": "4",
            "difficulty": "3", "would_retake": "1",
        }
        snapshot = (
            "SELECT teaching_id, rating, difficulty, would_retake, body"
            " FROM review JOIN content ON content_id = review_id WHERE review_id = 3"
        )
        before = self.query(snapshot)
        self.query("INSERT INTO review_tag VALUES (3, 1)")
        self.addCleanup(self.query, "DELETE FROM review_tag WHERE review_id = 3")
        expected = "You already reviewed this section. Edit your review instead."

        response = self.client.put(api_url, json=payload)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json()["errors"], [expected])
        self.assertEqual(self.query(snapshot), before)

        response = self.client.post(edit_url, data={**payload, "csrf_token": self.token(edit_url)})
        self.assertEqual(response.status_code, 400)
        self.assertIn(expected, response.get_data(as_text=True))
        self.assertEqual(self.query(snapshot), before)
        self.assertEqual(self.query("SELECT tag_id FROM review_tag WHERE review_id = 3"), [(1,)])

    def test_review_edit_can_keep_or_move_to_an_unreviewed_section(self):
        self.login(S2)
        payload = {"body": "Hard exams", "rating": 2, "difficulty": 5, "would_retake": False}
        self.addCleanup(self.query, "UPDATE review SET teaching_id = 2 WHERE review_id = 3")
        for teaching_id in (2, 3):
            with self.subTest(teaching_id=teaching_id):
                response = self.client.put("/api/reviews/3", json={**payload, "teaching_id": teaching_id})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(self.query("SELECT teaching_id FROM review WHERE review_id = 3"),
                                 [(teaching_id,)])

    def test_api_activity(self):
        self.query("UPDATE review SET difficulty = 5 WHERE review_id = 4")
        self.addCleanup(self.query, "UPDATE review SET difficulty = 3 WHERE review_id = 4")
        self.login(ADMIN)
        data = self.client.get("/api/admin/activity").get_json()
        change = data["changes"][0]
        self.assertEqual((change["review_id"], change["old_difficulty"], change["new_difficulty"]),
                         (4, 3, 5))
        self.assertEqual(change["last_name"], "Noether")
        self.assertIn("deleted", data)

    def test_api_no_votes_on_your_own_post(self):
        self.login(S2)
        response = self.client.post("/api/reviews/1/votes", json={"value": 1})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.get_json()["errors"], ["You can't vote on your own post."])
        self.assertEqual(self.query("SELECT COUNT(*) FROM vote WHERE content_id = 1"), [(0,)])
        self.login(S3)
        self.addCleanup(self.query, "DELETE FROM vote WHERE content_id = 1")
        self.assertEqual(self.client.post("/api/reviews/1/votes", json={"value": 1}).status_code, 200)

    def test_api_report_rules(self):
        self.addCleanup(self.query, "DELETE FROM report WHERE content_id = 1")
        report = {"review_id": 1, "reason": "spam"}
        self.login(S2)
        response = self.client.post("/api/reports", json=report)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.get_json()["errors"], ["You can't report your own post."])
        self.login(S3)
        self.assertEqual(self.client.post("/api/reports", json=report).status_code, 201)
        response = self.client.post("/api/reports", json=report)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.query("SELECT COUNT(*) FROM report WHERE content_id = 1"), [(1,)])
        self.query("UPDATE report SET resolved_at = NOW() WHERE content_id = 1")
        self.assertEqual(self.client.post("/api/reports", json=report).status_code, 201)

    def test_api_review_length(self):
        self.login(S4)
        review = {"teaching_id": 1, "rating": 5, "difficulty": 3, "would_retake": True}
        for body, message in (("Too short", "Please write at least 10 characters."),
                              ("x" * 2001, "Your review is too long. Please shorten it.")):
            response = self.client.post("/api/reviews", json={**review, "body": body})
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.get_json()["errors"], [message])
        self.assertEqual(self.query("SELECT COUNT(*) FROM content WHERE user_id = 4"), [(1,)])

    def test_api_professor_requests_are_not_repeated(self):
        self.addCleanup(self.query, "DELETE FROM submission")
        self.login(S2)
        request = {"submission_type": "professor", "prof_name": "ada  lovelace"}
        response = self.client.post("/api/submissions", json=request)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.get_json()["error"], "Ada Lovelace is already on the site.")
        request["prof_name"] = "Grace  Hopper"
        self.assertEqual(self.client.post("/api/submissions", json=request).status_code, 201)
        self.assertEqual(self.query("SELECT submitted_prof_name FROM submission"), [("Grace Hopper",)])
        self.login(S3)
        request["prof_name"] = "grace hopper"
        self.assertEqual(self.client.post("/api/submissions", json=request).status_code, 409)
        self.assertEqual(self.query("SELECT COUNT(*) FROM submission"), [(1,)])

    def test_legacy_professor_request_blocks_spacing_variants(self):
        self.addCleanup(self.query, "DELETE FROM submission")
        self.query("INSERT INTO submission (user_id, submission_type, submitted_prof_name)"
                   " VALUES (2, 'professor', ?)", ("Grace\u00a0\tHopper",))
        self.login(S3)
        payload = {"submission_type": "professor", "prof_name": "Grace Hopper"}
        self.assertEqual(self.client.post("/api/submissions", json=payload).status_code, 409)
        response = self.client.post("/submit", data=payload)
        self.assertIn("That request was already sent", response.get_data(as_text=True))
        self.assertEqual(self.query("SELECT COUNT(*) FROM submission"), [(1,)])

    def test_api_concurrent_professor_requests_only_save_once(self):
        from flask_app import submissions

        self.addCleanup(self.query, "DELETE FROM submission")
        clients = [self.app.test_client(), self.app.test_client()]
        for client, user_id in zip(clients, (S2, S3)):
            with client.session_transaction() as session:
                session["user_id"] = user_id
        payload = {"submission_type": "professor", "prof_name": "Katherine Johnson"}
        ready = Barrier(2, timeout=5)
        original = submissions.check_and_save_submission

        def start_together(*args, **kwargs):
            # Both requests have already read validation data in their own transaction.
            ready.wait()
            return original(*args, **kwargs)

        def submit(client):
            return client.post("/api/submissions", json=payload).status_code

        with patch.object(submissions, "check_and_save_submission", start_together):
            with ThreadPoolExecutor(max_workers=2) as workers:
                self.assertEqual(sorted(workers.map(submit, clients)), [201, 409])
        self.assertEqual(self.query("SELECT submitted_prof_name FROM submission"),
                         [("Katherine Johnson",)])

    def test_api_approving_an_existing_professor_is_refused(self):
        self.addCleanup(self.query, "DELETE FROM submission")
        self.query("INSERT INTO submission (submission_id, user_id, submission_type, submitted_prof_name)"
                   " VALUES (50, 2, 'professor', 'Alan Turing')")
        self.login(ADMIN)
        response = self.client.post("/api/admin/submissions/50/approve", json={
            "first_name": "Alan", "last_name": "Turing", "title": "", "dept_id": 1,
        })
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.query("SELECT COUNT(*) FROM professor WHERE last_name = 'Turing'"), [(1,)])
        self.assertEqual(self.query("SELECT status FROM submission WHERE submission_id = 50"),
                         [("pending",)])

    def test_api_restore_hidden_content(self):
        self.addCleanup(self.query, "UPDATE content SET status = 'hidden' WHERE content_id = 5")
        self.login(S2)
        self.assertEqual(self.client.post("/api/admin/content/5/restore", json={}).status_code, 403)
        self.login(ADMIN)
        moderated = self.client.get("/api/admin/reports").get_json()["moderated"]
        self.assertEqual([(post["content_id"], post["status"]) for post in moderated], [(5, "hidden")])
        self.assertEqual(self.client.post("/api/admin/content/5/restore", json={}).status_code, 200)
        self.assertEqual(self.query("SELECT status FROM content WHERE content_id = 5"), [("visible",)])
        self.assertEqual(self.client.post("/api/admin/content/5/restore", json={}).status_code, 404)

    def test_api_restore_queue_paginates_and_clamps_after_restore(self):
        self.addCleanup(self.query, "DELETE FROM deleted_content WHERE content_id >= 10000")
        self.addCleanup(self.query, "DELETE FROM content WHERE content_id >= 10000")
        self.addCleanup(self.query, "UPDATE content SET status = 'hidden' WHERE content_id = 5")
        cur = self.server.cursor()
        try:
            ids = range(10000, 10100)
            cur.executemany(
                "INSERT INTO content (content_id, user_id, content_type, body, status)"
                " VALUES (?, 2, 'comment', 'Moderated comment', 'removed')",
                [(post_id,) for post_id in ids],
            )
            cur.executemany("INSERT INTO comment VALUES (?, 1, NULL)", [(post_id,) for post_id in ids])
        finally:
            cur.close()

        self.login(ADMIN)
        url = "/api/admin/reports"
        first = self.client.get(url).get_json()
        self.assertEqual(first["moderated_pagination"], {"page": 1, "pages": 2, "total": 101})
        self.assertEqual([p["content_id"] for p in first["moderated"]], list(reversed(ids)))
        second = self.client.get(url + "?moderated_page=2").get_json()
        self.assertEqual(second["moderated_pagination"], {"page": 2, "pages": 2, "total": 101})
        self.assertEqual([p["content_id"] for p in second["moderated"]], [5])
        self.assertEqual(self.client.post("/api/admin/content/5/restore", json={}).status_code, 200)
        clamped = self.client.get(url + "?moderated_page=2").get_json()
        self.assertEqual(clamped["moderated_pagination"], {"page": 1, "pages": 1, "total": 100})
        self.assertEqual(len(clamped["moderated"]), 100)

    def test_api_users_filter_treats_wildcards_as_text(self):
        self.login(ADMIN)
        self.assertEqual(self.client.get("/api/admin/users?q=%25").get_json()["users"], [])
        self.assertEqual(len(self.client.get("/api/admin/users?q=s").get_json()["users"]), 3)


if __name__ == "__main__":
    unittest.main()
