<?php
// Tag search for the review form on professorpage.php.
// The browser calls this with ?q=word; Flask's /api/tags runs the query.
require_once 'config.php';
require_once 'includes/flask.php';

// Who is searching (null if not logged in), checked with Flask's /api/me
$currentUser = chk_user();

header('Content-Type: application/json');
header('Cache-Control: no-store');

$query = $_GET['q'] ?? '';
$query = is_string($query) ? trim($query) : '';
if ($query === '') {
    echo json_encode(['tags' => []]);
    exit;
}

$result = flask_api('GET', '/tags?' . http_build_query([
    'q' => mb_substr($query, 0, 40),
    'limit' => 10,
]));
if ($result['status'] !== 200) {
    http_response_code($result['status'] === 0 ? 503 : 502);
    echo json_encode(['error' => api_errors($result)[0]]);
    exit;
}

$tags = [];
foreach ($result['data']['tags'] ?? [] as $tag) {
    $tags[] = ['tag_id' => (int)$tag['tag_id'], 'label' => (string)$tag['label']];
}
echo json_encode(['tags' => $tags]);
