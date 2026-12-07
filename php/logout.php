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

if (login_token_valid()) {
    // Flask clears the session and sends back an expired cookie
    $result = flask_api('POST', '/logout');
    if ($result['status'] === 0) {
        http_response_code(503);
        exit(FLASK_OFFLINE);
    }
    clear_old_flask_cookie();
}

header('Location: ' . $next, true, 303);
exit;
