import os

import mariadb
from flask import Flask, render_template
from dotenv import load_dotenv

from .auth import bp as auth_bp
from .review import bp as reviews_bp
from .submissions import bp as submissions_bp
from .users import bp as users_bp
from .account import bp as account_bp

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY")


def get_db():
    return mariadb.connect(
        host=os.getenv("DB_HOST"),
        port=int(os.getenv("DB_PORT")),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        database=os.getenv("DB_NAME"),
    )


app.register_blueprint(auth_bp)
app.register_blueprint(reviews_bp)
app.register_blueprint(submissions_bp)
app.register_blueprint(users_bp)
app.register_blueprint(account_bp)


@app.context_processor
def php_link():
    return {"php_url": os.getenv("PHP_URL", "").rstrip("/")}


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

