import os

import mariadb
from flask import Flask, render_template, request
from dotenv import load_dotenv
from werkzeug.middleware.proxy_fix import ProxyFix

from .auth import bp as auth_bp
from .review import bp as reviews_bp
from .submissions import bp as submissions_bp
from .users import bp as users_bp
from .account import bp as account_bp
from .admin import bp as admin_bp

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY")
# php/app.php forwards requests here and says which URL prefix it serves
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)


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
app.register_blueprint(admin_bp)


@app.context_processor
def php_link():
    php_url = os.getenv("PHP_URL", "").rstrip("/")
    if not php_url and request.script_root.endswith("/app.php"):
        php_url = request.script_root[:-len("/app.php")]
    return {"php_url": php_url}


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

