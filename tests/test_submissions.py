"""Request/approve integration tests (#23), on a temporary database on real MariaDB.

Uses the same REVIEW_TEST_DB_* settings as test_review_page.py.
"""

import os
from pathlib import Path
import re
import unittest
from unittest.mock import patch
from uuid import uuid4

import mariadb

STUDENT, ADMIN = 1, 2


@unittest.skipUnless(
    os.getenv("REVIEW_TEST_DB_HOST"),
    "Set REVIEW_TEST_DB_HOST to an isolated MariaDB server to run these tests.",
)
class SubmissionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        settings = {
            "DB_HOST": os.environ["REVIEW_TEST_DB_HOST"],
            "DB_PORT": os.getenv("REVIEW_TEST_DB_PORT", "3306"),
            "DB_USER": os.getenv("REVIEW_TEST_DB_USER", "root"),
            "DB_PASSWORD": os.getenv("REVIEW_TEST_DB_PASSWORD", ""),
            "DB_NAME": f"ryp_submission_test_{uuid4().hex}",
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

        cur.execute("INSERT INTO department VALUES (1, 'CMPS', 'Computer Science'),"
                    " (2, 'MATH', 'Mathematics')")
        cur.execute("INSERT INTO course VALUES (1, 1, 'CMPS', '3420', 'Database Systems')")
        cur.execute(
            "INSERT INTO users (user_id, email, username, password_hash, user_type)"
            " VALUES (1, 's@example.com', 'student', 'x', 'user'),"
            "        (2, 'a@example.com', 'admin', 'x', 'admin')"
        )
        cur.close()

        environment = patch.dict(os.environ, settings)
        environment.start()
        cls.addClassCleanup(environment.stop)
        from flask_app.app import app
        cls.app = app
        config = patch.dict(app.config, TESTING=True, SECRET_KEY="submission-test-key")
        config.start()
        cls.addClassCleanup(config.stop)

    @classmethod
    def drop_database(cls):
        cur = cls.server.cursor()
        cur.execute(f"DROP DATABASE `{cls.database}`")
        cur.close()

    def setUp(self):
        self.client = self.app.test_client()

    # --- helpers --------------------------------------------------------

    def login(self, user_id):
        with self.client.session_transaction() as s:
            s["user_id"] = user_id
            s["user_type"] = "admin" if user_id == ADMIN else "user"
            s["username"] = "admin" if user_id == ADMIN else "user"

    def query(self, sql, params=()):
        cur = self.server.cursor(dictionary=True)
        cur.execute(sql, params)
        rows = cur.fetchall()
        cur.close()
        return rows

    def add_request(self, kind, name=None, code=None, dept=None):
        cur = self.server.cursor()
        cur.execute(
            "INSERT INTO submission (user_id, submission_type, submitted_prof_name,"
            " submitted_class_code, submitted_dept) VALUES (?, ?, ?, ?, ?)",
            (STUDENT, kind, name, code, dept),
        )
        new_id = cur.lastrowid
        cur.close()
        return new_id

    def submission(self, submission_id):
        return self.query("SELECT * FROM submission WHERE submission_id = ?",
                          (submission_id,))[0]

    # --- /submit --------------------------------------------------------

    def test_submit_needs_login(self):
        response = self.client.get("/submit")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login?next=/submit", response.location)

    def test_professor_request_is_pending(self):
        self.login(STUDENT)
        response = self.client.post("/submit", data={
            "submission_type": "professor", "prof_name": "  Ada Lovelace ",
            "class_code": "ignored", "dept": "CMPS",
        })
        self.assertEqual(response.status_code, 302)
        row = self.query("SELECT * FROM submission WHERE submitted_prof_name = 'Ada Lovelace'")[0]
        self.assertEqual(row["status"], "pending")
        self.assertEqual(row["user_id"], STUDENT)
        self.assertEqual(row["submitted_dept"], "CMPS")
        self.assertIsNone(row["submitted_class_code"])
        self.assertIsNone(row["reviewed_at"])

    def test_course_request_is_pending(self):
        self.login(STUDENT)
        self.client.post("/submit", data={
            "submission_type": "course", "class_code": "MATH 3000", "dept": "",
        })
        row = self.query("SELECT * FROM submission WHERE submitted_class_code = 'MATH 3000'")[0]
        self.assertEqual(row["status"], "pending")
        self.assertIsNone(row["submitted_dept"])
        self.assertIsNone(row["submitted_prof_name"])

    def test_bad_requests_save_nothing(self):
        self.login(STUDENT)
        before = self.query("SELECT COUNT(*) AS n FROM submission")[0]["n"]
        for data in (
            {"submission_type": "professor", "prof_name": ""},
            {"submission_type": "course", "class_code": "not a code!"},
            {"submission_type": "course", "class_code": "CMPS 1", "dept": "FAKE"},
            {"submission_type": "teacher", "prof_name": "X"},
        ):
            with self.subTest(data=data):
                response = self.client.post("/submit", data=data)
                self.assertEqual(response.status_code, 200)
                self.assertIn('class="error"', response.get_data(as_text=True))
        self.assertEqual(self.query("SELECT COUNT(*) AS n FROM submission")[0]["n"], before)

    # --- admin access ---------------------------------------------------

    def test_admin_pages_refuse_students(self):
        sid = self.add_request("professor", name="Grace Hopper")
        self.login(STUDENT)
        for method, url in (("get", "/admin/submissions"),
                            ("get", f"/admin/submissions/{sid}/approve"),
                            ("post", f"/admin/submissions/{sid}/approve"),
                            ("post", f"/admin/submissions/{sid}/reject")):
            with self.subTest(url=url, method=method):
                self.assertEqual(getattr(self.client, method)(url).status_code, 403)
        self.assertEqual(self.submission(sid)["status"], "pending")

    def test_admin_pages_send_visitors_to_login(self):
        response = self.client.get("/admin/submissions")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.location)

    def test_list_shows_pending_only(self):
        sid = self.add_request("professor", name="Listed Person")
        done = self.add_request("professor", name="Already Done")
        self.server.cursor().execute(
            "UPDATE submission SET status='rejected', reject_reason='x', reviewed_at=NOW()"
            " WHERE submission_id = ?", (done,))
        self.login(ADMIN)
        html = self.client.get("/admin/submissions").get_data(as_text=True)
        self.assertIn("Listed Person", html)
        self.assertNotIn("Already Done", html)
        self.assertIn(f"/admin/submissions/{sid}/approve", html)

    # --- approve --------------------------------------------------------

    def test_approve_form_is_prefilled(self):
        sid = self.add_request("course", code="cmps-4910", dept=None)
        self.login(ADMIN)
        html = self.client.get(f"/admin/submissions/{sid}/approve").get_data(as_text=True)
        self.assertIn('value="CMPS"', html)
        self.assertIn('value="4910"', html)
        self.assertRegex(html, r'<option value="1"\s+selected>')

    def test_approve_professor(self):
        sid = self.add_request("professor", name="Alan Turing", dept="CMPS")
        self.login(ADMIN)
        response = self.client.post(f"/admin/submissions/{sid}/approve", data={
            "first_name": "Alan", "last_name": "Turing", "title": "", "dept_id": "1",
        })
        self.assertEqual(response.status_code, 302)
        prof = self.query("SELECT * FROM professor WHERE last_name = 'Turing'")
        self.assertEqual(len(prof), 1)
        self.assertEqual(prof[0]["dept_id"], 1)
        self.assertIsNone(prof[0]["title"])
        sub = self.submission(sid)
        self.assertEqual(sub["status"], "approved")
        self.assertIsNotNone(sub["reviewed_at"])

    def test_approve_course(self):
        sid = self.add_request("course", code="MATH 2510", dept="MATH")
        self.login(ADMIN)
        self.client.post(f"/admin/submissions/{sid}/approve", data={
            "subject": "math", "course_number": "2510", "title": "Discrete Structures",
            "dept_id": "2",
        })
        course = self.query("SELECT * FROM course WHERE subject = 'MATH' AND course_number = '2510'")
        self.assertEqual(len(course), 1)
        self.assertEqual(course[0]["title"], "Discrete Structures")
        self.assertEqual(self.submission(sid)["status"], "approved")

    def test_duplicate_course_rolls_back(self):
        sid = self.add_request("course", code="CMPS 3420")
        self.login(ADMIN)
        response = self.client.post(f"/admin/submissions/{sid}/approve", data={
            "subject": "CMPS", "course_number": "3420", "title": "Again", "dept_id": "1",
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn("already in the database", response.get_data(as_text=True))
        self.assertEqual(self.query("SELECT COUNT(*) AS n FROM course WHERE course_number = '3420'")[0]["n"], 1)
        sub = self.submission(sid)
        self.assertEqual(sub["status"], "pending")
        self.assertIsNone(sub["reviewed_at"])

    def test_approve_missing_fields_saves_nothing(self):
        sid = self.add_request("professor", name="Nobody")
        self.login(ADMIN)
        before = self.query("SELECT COUNT(*) AS n FROM professor")[0]["n"]
        for data in ({"first_name": "Nobody", "last_name": "", "dept_id": "1"},
                     {"first_name": "No", "last_name": "Body", "dept_id": "99"}):
            with self.subTest(data=data):
                response = self.client.post(f"/admin/submissions/{sid}/approve", data=data)
                self.assertEqual(response.status_code, 200)
        self.assertEqual(self.query("SELECT COUNT(*) AS n FROM professor")[0]["n"], before)
        self.assertEqual(self.submission(sid)["status"], "pending")

    def test_cannot_approve_twice(self):
        sid = self.add_request("professor", name="Once Only")
        self.login(ADMIN)
        data = {"first_name": "Once", "last_name": "Only", "dept_id": "1"}
        self.client.post(f"/admin/submissions/{sid}/approve", data=data)
        self.client.post(f"/admin/submissions/{sid}/approve", data=data)
        self.assertEqual(self.query("SELECT COUNT(*) AS n FROM professor WHERE last_name = 'Only'")[0]["n"], 1)

    def test_unknown_request_is_404(self):
        self.login(ADMIN)
        self.assertEqual(self.client.get("/admin/submissions/999999/approve").status_code, 404)

    # --- reject ---------------------------------------------------------

    def test_reject_needs_a_reason(self):
        sid = self.add_request("professor", name="Maybe Later")
        self.login(ADMIN)
        self.client.post(f"/admin/submissions/{sid}/reject", data={"reject_reason": "   "})
        self.assertEqual(self.submission(sid)["status"], "pending")

    def test_reject(self):
        sid = self.add_request("professor", name="Not Real")
        self.login(ADMIN)
        response = self.client.post(f"/admin/submissions/{sid}/reject",
                                    data={"reject_reason": "Not a CSUB professor"})
        self.assertEqual(response.status_code, 302)
        sub = self.submission(sid)
        self.assertEqual(sub["status"], "rejected")
        self.assertEqual(sub["reject_reason"], "Not a CSUB professor")
        self.assertIsNotNone(sub["reviewed_at"])


if __name__ == "__main__":
    unittest.main()
