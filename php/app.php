<?php
// Serves the Flask pages through this PHP site, so they work off campus
// without a tunnel. Flask runs on Artemis (see run_flask.sh) and only
// listens on 127.0.0.1, so this file is the only way in.
// app.php/login is passed to Flask as /login.
// PHP pages call Flask's JSON API from the server with includes/flask.php
// instead of going through this file.

$configFile = __DIR__ . '/config.php';
if (file_exists($configFile)) {
    require_once $configFile;
}
$port = defined('FLASK_PORT') ? FLASK_PORT : 5134;

$prefix = $_SERVER['SCRIPT_NAME'];
$path = $_SERVER['PATH_INFO'] ?? '';
if ($path === '') {
    header('Location: ' . $prefix . '/');
    exit;
}

// Every Flask page now has a PHP version. Old links and bookmarks to a Flask
// page (e.g. app.php/review/102) go to the PHP page instead. Anything else,
// like /api/... and /static/..., is still passed to Flask below.
$phpPages = [
    '#^/$#' => 'index.php',
    '#^/login$#' => 'login.php',
    '#^/register$#' => 'register.php',
    '#^/account$#' => 'account.php',
    '#^/submit$#' => 'request_professor.php',
    '#^/review/new$#' => 'professorpage.php',
    '#^/review/(\d+)$#' => 'review.php?id=$1',
    '#^/review/(\d+)/edit$#' => 'edit_review.php?id=$1',
    '#^/review/(\d+)/delete$#' => 'delete_review.php?id=$1',
    '#^/review/(\d+)/report$#' => 'report.php?review=$1',
    '#^/review/(\d+)/comment/(\d+)/report$#' => 'report.php?review=$1&comment=$2',
    '#^/admin$#' => 'admin.php',
    '#^/admin/reports$#' => 'admin_reports.php',
    '#^/admin/submissions$#' => 'admin_requests.php',
    '#^/admin/submissions/(\d+)/approve$#' => 'admin_approve.php?id=$1',
    '#^/admin/users$#' => 'admin_users.php',
    '#^/admin/statistics$#' => 'admin_statistics.php',
    '#^/admin/activity$#' => 'admin_activity.php',
    '#^/account/comment/(\d+)/edit$#' => 'edit_comment.php?id=$1',
];
if (in_array($_SERVER['REQUEST_METHOD'], ['GET', 'HEAD'], true)) {
    foreach ($phpPages as $pattern => $page) {
        if (preg_match($pattern, $path)) {
            $siteDir = rtrim(str_replace('\\', '/', dirname($prefix)), '/') . '/';
            $target = $siteDir . preg_replace($pattern, $page, $path);
            $query = $_SERVER['QUERY_STRING'] ?? '';
            if ($query !== '') {
                $target .= (str_contains($target, '?') ? '&' : '?') . $query;
            }
            header('Location: ' . $target, true, 302);
            exit;
        }
    }
}
$url = "http://127.0.0.1:$port" . $path;
if (($_SERVER['QUERY_STRING'] ?? '') !== '') {
    $url .= '?' . $_SERVER['QUERY_STRING'];
}

$headers = [
    'X-Forwarded-Prefix: ' . $prefix,
    'X-Forwarded-Proto: ' . (!empty($_SERVER['HTTPS']) && $_SERVER['HTTPS'] !== 'off' ? 'https' : 'http'),
    'X-Forwarded-Host: ' . $_SERVER['HTTP_HOST'],
    'X-Forwarded-For: ' . $_SERVER['REMOTE_ADDR'],
    'Expect:',
];
foreach (['CONTENT_TYPE' => 'Content-Type', 'HTTP_COOKIE' => 'Cookie',
          'HTTP_ACCEPT' => 'Accept', 'HTTP_USER_AGENT' => 'User-Agent'] as $key => $name) {
    if (isset($_SERVER[$key])) {
        $headers[] = "$name: " . $_SERVER[$key];
    }
}

$responseHeaders = [];
$ch = curl_init($url);
curl_setopt_array($ch, [
    CURLOPT_CUSTOMREQUEST => $_SERVER['REQUEST_METHOD'],
    CURLOPT_NOBODY => $_SERVER['REQUEST_METHOD'] === 'HEAD',
    CURLOPT_HTTPHEADER => $headers,
    CURLOPT_RETURNTRANSFER => true,
    CURLOPT_FOLLOWLOCATION => false,
    CURLOPT_CONNECTTIMEOUT => 3,
    CURLOPT_TIMEOUT => 30,
    CURLOPT_HEADERFUNCTION => function ($ch, $line) use (&$responseHeaders) {
        $responseHeaders[] = rtrim($line, "\r\n");
        return strlen($line);
    },
]);
if (!in_array($_SERVER['REQUEST_METHOD'], ['GET', 'HEAD'], true)) {
    curl_setopt($ch, CURLOPT_POSTFIELDS, file_get_contents('php://input'));
}
$body = curl_exec($ch);

if ($body === false) {
    http_response_code(503);
    echo '<!doctype html><title>Flask is not running</title>',
         '<p style="font-family: Arial, sans-serif">The login, review and account pages are offline right now. ',
         'Start them on Artemis with <code>~/ryp/run_flask.sh</code>.</p>';
    exit;
}
http_response_code(curl_getinfo($ch, CURLINFO_RESPONSE_CODE));

$pass = ['content-type', 'content-disposition', 'location', 'set-cookie', 'cache-control', 'vary'];
foreach ($responseHeaders as $line) {
    $name = strtolower(strtok($line, ':'));
    if (!in_array($name, $pass, true)) {
        continue;
    }
    if ($name === 'set-cookie' && preg_match('/^Set-Cookie:\s*session=/i', $line)) {
        // Older versions of this file limited the cookie to app.php. Delete
        // that copy, or the browser keeps sending it ahead of the new one.
        header('Set-Cookie: session=; Expires=Thu, 01 Jan 1970 00:00:00 GMT; Max-Age=0; Path=' . $prefix, false);
    }
    if ($name === 'set-cookie') {
        // Keep the login cookie inside this site instead of all of artemis.
        // Use the folder app.php is in, not app.php itself, so the PHP pages
        // get the same cookie and know who is logged in (see includes/flask.php).
        $sitePath = rtrim(str_replace('\\', '/', dirname($prefix)), '/') . '/';
        $line = preg_replace('/;\s*Path=\/(?=;|$)/i', '; Path=' . $sitePath, $line);
    }
    header($line, false);
}
echo $body;
