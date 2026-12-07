<?php
// Helpers for PHP pages that send requests to the Flask API.
//
// PHP renders every page. Flask (see flask_app/api.py) handles logins and
// other changes and answers with JSON. Flask only listens on 127.0.0.1, so
// these calls are made from the server, never from the browser.
//
// Who is logged in lives in Flask's "session" cookie. Its path is the folder
// these pages live in, so the browser sends it to every PHP page and to
// app.php. flask_api() passes it along to Flask and sends any updated cookie
// back to the browser.

$flaskConfig = __DIR__ . '/../config.php';
if (file_exists($flaskConfig)) {
    require_once $flaskConfig;
}

// Folder these pages are served from, e.g. /~username/ryp/
function site_path(): string
{
    $dir = str_replace('\\', '/', dirname($_SERVER['SCRIPT_NAME']));
    return rtrim($dir, '/') . '/';
}

// Raw value of Flask's login cookie, or null. Read from the header instead of
// $_COOKIE, which URL-decodes values.
function flask_session_cookie(): ?string
{
    foreach (explode(';', $_SERVER['HTTP_COOKIE'] ?? '') as $pair) {
        $parts = explode('=', trim($pair), 2);
        if ($parts[0] === 'session' && isset($parts[1])
                && preg_match('/^[A-Za-z0-9._-]+$/', $parts[1])) {
            return $parts[1];
        }
    }
    return null;
}

// Flask sets its cookie with Path=/. Narrow it to this site's folder so it
// isn't sent to every other page on the server.
function site_cookie_header(string $line): string
{
    $path = site_path();
    if (preg_match('/;\s*Path=/i', $line)) {
        return preg_replace('/;\s*Path=\/(?=;|$)/i', '; Path=' . $path, $line);
    }
    return $line . '; Path=' . $path;
}

// Before this change app.php limited the cookie to .../app.php. Delete that
// old copy so it can't shadow the new one on the Flask pages.
function clear_old_flask_cookie(): void
{
    if (!headers_sent()) {
        setcookie('session', '', ['expires' => 1, 'path' => site_path() . 'app.php']);
    }
}

// Call the Flask API. $path is relative to /api, e.g. '/login'.
// Returns ['status' => HTTP status, 'data' => decoded JSON or null].
// status is 0 when Flask isn't running.
// Call it before the page prints anything so cookie changes can be sent.
function flask_api(string $method, string $path, ?array $data = null): array
{
    $port = defined('FLASK_PORT') ? FLASK_PORT : 5134;
    $headers = ['Accept: application/json', 'Expect:'];
    if (isset($_SERVER['REMOTE_ADDR'])) {
        $headers[] = 'X-Forwarded-For: ' . $_SERVER['REMOTE_ADDR'];
    }
    $cookie = flask_session_cookie();
    if ($cookie !== null) {
        $headers[] = 'Cookie: session=' . $cookie;
    }

    $setCookies = [];
    $ch = curl_init("http://127.0.0.1:$port/api" . $path);
    $options = [
        CURLOPT_CUSTOMREQUEST => $method,
        CURLOPT_RETURNTRANSFER => true,
        CURLOPT_FOLLOWLOCATION => false,
        CURLOPT_CONNECTTIMEOUT => 3,
        CURLOPT_TIMEOUT => 30,
        CURLOPT_HEADERFUNCTION => function ($ch, $line) use (&$setCookies) {
            if (preg_match('/^Set-Cookie:\s*session=/i', $line)) {
                $setCookies[] = rtrim($line, "\r\n");
            }
            return strlen($line);
        },
    ];
    if ($method !== 'GET') {
        // Flask's POST routes only accept JSON
        $headers[] = 'Content-Type: application/json';
        $options[CURLOPT_POSTFIELDS] = json_encode($data ?? new stdClass());
    }
    $options[CURLOPT_HTTPHEADER] = $headers;
    curl_setopt_array($ch, $options);

    $body = curl_exec($ch);
    if ($body === false) {
        error_log('Flask API ' . $method . ' ' . $path . ': ' . curl_error($ch));
        return ['status' => 0, 'data' => null];
    }

    if (!headers_sent()) {
        foreach ($setCookies as $line) {
            header(site_cookie_header($line), false);
        }
    }
    $decoded = json_decode($body, true);
    return [
        'status' => curl_getinfo($ch, CURLINFO_RESPONSE_CODE),
        'data' => is_array($decoded) ? $decoded : null,
    ];
}

// Check who is visiting with Flask's GET /api/me (flask_app/api.py).
// Returns ['user_id', 'username', 'user_type'], or null for visitors who
// aren't logged in. Flask reads the role and status from the database each
// time, so a new admin sees the admin menu without logging in again.
// Asks Flask at most once per page load, and not at all without a cookie.
// Public pages stay public; use require_login() to make a page members-only.
function chk_user(): ?array
{
    static $checked = false;
    static $user = null;
    if (!$checked) {
        $checked = true;
        if (flask_session_cookie() !== null) {
            $result = flask_api('GET', '/me');
            if ($result['status'] === 200 && !empty($result['data']['logged_in'])) {
                $user = $result['data']['user'];
            }
        }
    }
    return $user;
}

// Older name for chk_user(), kept so existing calls keep working
function current_user(): ?array
{
    return chk_user();
}

// Message to show when flask_api() returns status 0
const FLASK_OFFLINE = 'This part of the site is offline right now. Start it on Artemis with ~/ryp/run_flask.sh.';

// True when Flask says the user isn't logged in. Flask answers a suspended
// or banned user with a redirect to its login page (see users.py), so a
// redirect counts as logged out too.
function flask_needs_login(array $result): bool
{
    return $result['status'] === 401 || ($result['status'] >= 300 && $result['status'] < 400);
}

// Error messages from a failed flask_api() call, as a list of strings.
// Review routes send {"errors": [...]}, the others {"error": "..."}.
function api_errors(array $result, string $fallback = 'Something went wrong. Please try again.'): array
{
    if ($result['status'] === 0) {
        return [FLASK_OFFLINE];
    }
    if (flask_needs_login($result)) {
        return ['Please log in again.'];
    }
    $data = $result['data'] ?? [];
    if (!empty($data['errors']) && is_array($data['errors'])) {
        return array_map('strval', $data['errors']);
    }
    if (!empty($data['error'])) {
        return [(string)$data['error']];
    }
    return [$fallback];
}

// Send logged-out visitors to login.php, coming back here afterwards.
// Call it before the page prints anything.
function require_login(?string $returnTo = null): array
{
    $user = chk_user();
    if ($user === null) {
        header('Location: login.php?next=' . urlencode($returnTo ?? this_page()), true, 303);
        exit;
    }
    return $user;
}

// --- Form tokens -----------------------------------------------------------
// Each form that changes something carries a token another site can't know.

// For login and sign-up, before anyone is logged in. Uses a PHP session, so
// call it before the page prints anything.
// PHP's own session, for form tokens and one-time messages. Call it before
// the page prints anything.
function start_php_session(): void
{
    if (session_status() === PHP_SESSION_NONE) {
        session_set_cookie_params([
            'path' => site_path(),
            'httponly' => true,
            'samesite' => 'Lax',
            'secure' => !empty($_SERVER['HTTPS']) && $_SERVER['HTTPS'] !== 'off',
        ]);
        session_start();
    }
}

function form_token(): string
{
    start_php_session();
    if (empty($_SESSION['form_token'])) {
        $_SESSION['form_token'] = bin2hex(random_bytes(32));
    }
    return $_SESSION['form_token'];
}

function form_token_valid(): bool
{
    $submitted = $_POST['form_token'] ?? '';
    return is_string($submitted) && hash_equals(form_token(), $submitted);
}

// For the Log Out button in the navbar. Flask keeps this token in the
// logged-in session and returns it from /api/me, so it stays the same even
// when Flask re-signs the cookie, and other sites can't know it. It needs
// no PHP session, so it works after the page has started printing.
// (It used to be a hash of the cookie, which broke whenever the cookie changed.)
function login_token(): string
{
    return (string)(chk_user()['logout_token'] ?? '');
}

function login_token_valid(): bool
{
    $submitted = $_POST['login_token'] ?? '';
    $expected = login_token();
    return $expected !== '' && is_string($submitted) && hash_equals($expected, $submitted);
}

// --- One-time messages -------------------------------------------------------
// Set a message, redirect, and the next page shows it once
// (e.g. "Your review was updated.").

function flash_message(string $message, string $type = 'notice'): void
{
    start_php_session();
    $_SESSION['flash'][] = ['type' => $type === 'error' ? 'error' : 'notice', 'text' => $message];
}

// Messages waiting for this page. Call before the page prints anything.
function take_flash_messages(): array
{
    // No PHP session yet means no messages; don't start one just to check
    if (session_status() === PHP_SESSION_NONE && !isset($_COOKIE[session_name()])) {
        return [];
    }
    start_php_session();
    $messages = $_SESSION['flash'] ?? [];
    unset($_SESSION['flash']);
    return $messages;
}

// HTML for take_flash_messages() results
function flash_html(array $messages): string
{
    $html = '';
    foreach ($messages as $message) {
        $class = $message['type'] === 'error' ? 'form-error' : 'form-notice';
        $role = $message['type'] === 'error' ? ' role="alert"' : '';
        $html .= '<p class="' . $class . '"' . $role . '>' . htmlspecialchars($message['text']) . '</p>';
    }
    return $html;
}

// --- Admins ------------------------------------------------------------------

// Logged-out visitors go to login; logged-in non-admins get a 403 page.
// Flask's /api/admin routes check this again on every call.
function require_admin(?string $returnTo = null): array
{
    $user = require_login($returnTo);
    if ($user['user_type'] !== 'admin') {
        http_response_code(403);
        $title = 'Admins only';
        include __DIR__ . '/message_page.php';
        exit;
    }
    return $user;
}

// Show a full error page and stop, e.g. for a review that doesn't exist.
function show_message_page(int $status, string $title, string $message): void
{
    http_response_code($status);
    include __DIR__ . '/message_page.php';
    exit;
}

// --- Stylesheet ------------------------------------------------------------

// ../styles/style.css with its last-changed time added, e.g. ?v=1765100000.
// Browsers keep a stylesheet for a while; a new ?v makes them load the new
// one as soon as style.css changes, instead of showing the old styles.
function stylesheet_url(): string
{
    $file = __DIR__ . '/../../styles/style.css';
    $version = is_file($file) ? filemtime($file) : 0;
    return '../styles/style.css?v=' . $version;
}

// --- Redirects -------------------------------------------------------------

// Only allow going back to one of these PHP pages, e.g. professorpage.php?id=3
function safe_return_page(?string $page): string
{
    if (is_string($page)
            && preg_match('/^[A-Za-z0-9_-]+\.php(\?[^\r\n#]*)?$/', $page)
            && !preg_match('/^(login|register|logout|app|tag_search)\.php/', $page)) {
        return $page;
    }
    return 'index.php';
}

// This page plus its query string, for ?next= links
function this_page(): string
{
    $page = basename($_SERVER['PHP_SELF']);
    $query = $_SERVER['QUERY_STRING'] ?? '';
    return $query === '' ? $page : $page . '?' . $query;
}
