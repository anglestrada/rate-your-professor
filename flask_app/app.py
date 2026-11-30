import os
from flask import Flask, render_template
from dotenv import load_dotenv
from db import get_db
from auth import bp as auth_bp

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY")
app.register_blueprint(auth_bp)
@app.route("/")
def test_conn():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
    SELECT COUNT(*)
    FROM professor
    """)
    row = cur.fetchone()
    conn.close()
    return render_template("index.html", count=row[0])

