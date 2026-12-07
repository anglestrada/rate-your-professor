# rate-your-professor

CSUB RATE YOUR PROFESSOR
DATABASE CLASS PROJECT

Some pages are written in PHP and some in Flask. Both connect to the same
MariaDB database (`csubryp`) on Artemis.

## Repo layout

| Folder | What goes there |
|---|---|
| `sql/` | `tables.sql` (schema), `data.sql` (mock data), `views.sql` (score, similarity and report views), `triggers.sql`, `procedures.sql`, `csubryp.sql` (loads all of them into `csubryp`) |
| `php/` | PHP pages. `includes/` for shared pieces like the connection and nav, `css/` for styles |
| `flask_app/` | Flask app. `templates/` for HTML, `static/` for CSS, JS and images |
| `docs/` | ER diagram and other write-ups |

## One-time setup (everyone)

### 1. SSH key for Artemis

Add this to `~/.ssh/config` on your computer, with your own Artemis username:

```
Host artemis
    HostName artemis.cs.csub.edu
    User YOUR_ARTEMIS_USERNAME

# Database tunnel only, for working on your own computer
Host artemis-tunnel
    HostName artemis.cs.csub.edu
    User YOUR_ARTEMIS_USERNAME
    LocalForward 3307 127.0.0.1:3306
    ExitOnForwardFailure yes
```

Then copy your public key to Artemis. It asks for your Artemis password one last time.

```sh
ls ~/.ssh/id_ed25519.pub || ssh-keygen -t ed25519   # make a key if you don't have one
ssh-copy-id artemis                                 # Mac / Linux
```

On Windows (PowerShell), instead of `ssh-copy-id`:

```powershell
type $env:USERPROFILE\.ssh\id_ed25519.pub | ssh artemis "mkdir -p ~/.ssh && cat >> ~/.ssh/authorized_keys"
```

After that, `ssh artemis` logs in without a password.

### 2. Your MariaDB password

Your own MariaDB account has access to `csubryp`. The password is in `~/.my.cnf`
on Artemis:

```sh
ssh artemis grep password .my.cnf
```

## PHP (on Artemis, no setup on your computer)

```sh
ssh artemis
git clone https://github.com/anglestrada/rate-your-professor.git ~/ryp
ln -s ~/ryp/php ~/public_html/ryp
cp ~/ryp/php/config.example.php ~/ryp/php/config.php
nano ~/ryp/php/config.php          # fill in your MariaDB username and password
```

Your pages are at `https://artemis.cs.csub.edu/~YOUR_ARTEMIS_USERNAME/ryp/`.
Get teammates' changes with `cd ~/ryp && git pull`.

The repo lives in `~/ryp`, and only the `php/` folder is linked into
`public_html`. That keeps `.git/` and `.env` off the web.

## Flask on Artemis

`php/app.php` forwards requests to Flask running on Artemis, so the Flask
pages open from the PHP site, off campus too, with no tunnel:
`https://artemis.cs.csub.edu/~YOUR_ARTEMIS_USERNAME/ryp/app.php/`. The PHP
nav's Log In and Sign Up buttons go there.

After the PHP setup above:

```sh
cd ~/ryp
cp .env.example .env               # DB_HOST=localhost, DB_PORT=3306, fill in the rest
./run_flask.sh                     # first run also creates .venv
```

`run_flask.sh` starts Flask in a tmux session called `flask`, listening only
on `127.0.0.1:5134`. It keeps running after you log out. After a `git pull`,
run `./run_flask.sh restart`. `./run_flask.sh stop` stops it, and
`tmux attach -t flask` shows its output (detach with Ctrl+B then D).
If port 5134 is taken, set `FLASK_PORT=…` when running the script and
`define("FLASK_PORT", …)` in `php/config.php`.
The launcher refuses an occupied port and reports success only while its tmux
session is alive and Flask's stylesheet returns a successful response.

## Flask (on your computer, through the tunnel)

Start the tunnel. Run it again after a reboot, sleep or Wi-Fi change.

```sh
ssh -f -N artemis-tunnel
```

Then set up the project:

```sh
cd rate-your-professor
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # fill in DB_USER, DB_PASSWORD and SECRET_KEY
```

`pip install mariadb` needs MariaDB's C library first:

- Mac: `brew install mariadb-connector-c`
- Linux (Debian/Ubuntu): `sudo apt install libmariadb-dev`

For `SECRET_KEY`, generate your own and paste it into `.env`:

```sh
python3 -c "import secrets; print(secrets.token_hex(32))"
```

Run the app, then open `http://127.0.0.1:5000`. The home page shows how many
professors are in the database, which confirms the connection works.

```sh
flask --app flask_app/app.py run --debug
```

`--debug` reloads the app when you save a file. Run `source .venv/bin/activate`
again in each new terminal.

To stop the tunnel: `pkill -f "ssh -f -N artemis-tunnel"`.

## Review tests

`/review/<id>` is public. Adding comments, replying, voting and reporting
content require login. Signing in returns visitors to their requested page.
`get_db()` stays in `flask_app/app.py`; the auth and review routes import it
inside their handlers to avoid circular imports during startup.

`/review/new` requires login. It validates the form, saves `content`, `review`
and selected `review_tag` rows in one transaction, then redirects to the saved
review. A failed insert rolls back the entire submission. Form errors keep
the entered values, and the author always comes from the logged-in session.

`/review/<id>/edit` and `/review/<id>/delete` require the logged-in user to own
the review. The review page shows its author links to both forms. Editing
prefills the existing fields and tags, uses the same validation as a new review
and saves everything in one transaction. It preserves the author, creation
date, votes, reports and moderation status. Hidden or removed reviews stay off
public pages after editing.

Deletion first shows a confirmation page. A POST with a valid form token
permanently deletes the review and every comment/reply's content row in one
transaction, including their dependent votes and reports. Comment IDs are
collected before deletion so nested reply cascades cannot leave orphaned
content. Failed edits or deletions roll back and allow retry.

Comments and replies share `/review/<id>/comment`. Both save their `content`
and `comment` rows in one transaction. Replies set `parent_comment_id`, which
must identify a visible comment on the same visible review. Replies appear
under their parent; visible replies remain readable if a parent is moderated.
Validation or database errors keep the text and selected parent for retry.

Voting uses `/review/<id>/vote` for reviews and
`/review/<id>/comment/<comment_id>/vote` for comments and nested replies.
Users can upvote or downvote, change direction, or click the selected vote
again to remove it. Each user has at most one vote per piece of content.
The page shows updated totals and the logged-in user's selected votes.
Comment votes require a visible comment belonging to the visible review.

Reporting uses `/review/<id>/report` for reviews and
`/review/<id>/comment/<comment_id>/report` for comments and nested replies.
The shared form shows the reported content, requires a reason and accepts an
optional summary of up to 500 characters. Reports use the logged-in user's ID,
remain unresolved for moderation, and show a confirmation after saving.
Comment targets must be visible and belong to the visible review. Errors
preserve the selected reason, summary and reported target for retry.

`/admin/reports` requires an admin login and lists unresolved reports, oldest
first, beside the reported review, comment or reply. Each entry includes the
reporter, reason, optional summary, date, content author and current status.
Hidden and removed content remains available in this queue while its reports
are unresolved. Admins have a Moderation queue link in the navigation.
Admins can hide or remove content and resolve all its open reports in one
transaction, or resolve a single report while keeping the content as it is.
Actions require a form token and POST; a failed save rolls back both changes.
Hidden/removed content disappears from public Flask pages and the PHP professor
page, which already filters for visible content. Removed content remains in
the database for moderation history.

The integration tests require a real, isolated MariaDB server. They create a
unique `ryp_review_test_...` database, load `sql/tables.sql`, add test fixtures
and drop that database afterward. The test account needs permission to create
and drop databases and create triggers within its test database. The tests do
not use `DB_NAME` or the shared `csubryp` data.

With your virtual environment active, point them at your local test server:

```sh
REVIEW_TEST_DB_HOST=127.0.0.1 REVIEW_TEST_DB_PORT=33307 \
REVIEW_TEST_DB_USER=root \
python -m unittest discover -s tests -v
```

Set `REVIEW_TEST_DB_PASSWORD` in your environment if your test server requires
a password. Without `REVIEW_TEST_DB_HOST`, these tests are skipped. They check
public review details, hidden/removed/missing reviews, visible comments, vote
totals, empty results, optional PHP links and the login round trip. Submission
checks cover saved rows and tags, optional fields, invalid inputs, preserved
form values, form tokens, and rollback after a forced failure on the second
tag insert. Comment and reply checks cover parent validation, nested display,
login return paths, preserved form values, and forced transaction rollback.
Voting checks cover reviews, comments and nested replies, toggling, per-user
totals, login protection, invalid inputs and tokens, unavailable or mismatched
targets, and rollback after a failed update.
Report checks cover reviews, comments and replies, login, reporter identity,
reasons, summary limits, confirmation, invalid form tokens and mismatched or
unavailable targets, and retry after a failed save.
Moderation queue checks cover admin access, the login return path, report and
content details, escaped text, unresolved filtering and the empty queue.
Action checks cover hiding/removing content, resolving reports, admin and form
token protection, stale reports and rollback after a failed resolution.
Owner action checks cover login, ownership (including admins), prefilled forms,
validation, form tokens, preserved moderation status, nested deletion without
orphaned content, and rollback after failed tag inserts or review deletion.

The same command also runs `tests/test_submissions.py`, which covers requesting
a professor or course (`/submit`) and approving or rejecting requests
(`/admin/submissions`, admins only), and `tests/test_manage_users.py`, which
covers suspending, banning and reactivating users (`/admin/users`),
`tests/test_account_page.py` for `/account`,
`tests/test_admin_dashboard.py` for the admin dashboard (`/admin`), and
`tests/test_admin_report.py` for the site report and its CSV export
(`/admin/statistics`), the activity log (`/admin/activity`), and editing and
deleting your own comments. That last file also loads `views.sql`,
`triggers.sql` and `procedures.sql`.

`tests/test_artemis_launch.py` also checks startup failures and PHP GET/HEAD
forwarding using temporary local servers. Proxy checks require PHP CLI with its
cURL extension; set `REVIEW_TEST_PHP` to its executable or wrapper if needed.
These deployment checks do not use the database.

## Working with the database

**`csubryp` is shared.** `tables.sql` starts by dropping every table, so
running it on `csubryp` wipes everyone's data.

Test schema changes on your personal database first. It has the same name as
your Artemis username.

```sh
ssh artemis
cd ~/ryp/sql
(echo "SET foreign_key_checks=0;"; cat tables.sql data.sql views.sql; echo "SET foreign_key_checks=1;") | mariadb YOUR_ARTEMIS_USERNAME
```

Don't use `csubryp.sql` for this. Its first line is `USE csubryp`.

On a database that already has the Phase 4 tables, reload `sql/triggers.sql`
to apply the one-review-per-section rule to edits. This replaces triggers and
keeps existing reviews and history rows.

## Team rules

- `main` is protected. Make a branch and open a pull request.
- Change the schema only through a PR that edits `sql/tables.sql`. A renamed
  column breaks both the PHP and Flask pages.
- Never commit `.env` or `php/config.php`. Both are gitignored.
- Never put `.env` inside `public_html`. Apache would serve it as plain text,
  password included.
- Hash passwords with bcrypt (`$2y$`, what PHP's `password_hash` makes). In
  Flask, check them with the `bcrypt` package, not Werkzeug's
  `generate_password_hash`, which PHP can't read.
- Logins don't carry over between the PHP and Flask pages. Keep everything that
  needs a login in one of them.
