<?php
require_once 'config.php';
require_once 'includes/flask.php';

// Logging out changes state, so it only happens from the navbar's POST form
if ($_SERVER['REQUEST_METHOD'] !== 'POST') {
    header('Allow: POST');
    http_response_code(405);
    exit('Use the Log Out button.');
}

$next = safe_return_page($_POST['next'] ?? null);

// Not logged in (anymore): nothing to do
if (chk_user() === null) {
    clear_old_flask_cookie();
    header('Location: ' . $next, true, 303);
    exit;
}

if (!login_token_valid()) {
    // Say so instead of quietly staying logged in. This page's navbar has a
    // fresh Log Out button.
    show_message_page(400, "Couldn't log you out", 'Your page was out of date. Please press Log Out again.');
}

// Flask clears the session and sends back an expired cookie
$result = flask_api('POST', '/logout');
if ($result['status'] === 0) {
    http_response_code(503);
    exit(FLASK_OFFLINE);
}
clear_old_flask_cookie();

header('Location: ' . $next, true, 303);
exit;
