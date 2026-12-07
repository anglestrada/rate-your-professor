<?php
// Delete your own review: delete_review.php?id=N
// Replaces Flask's /review/N/delete. Asks first; Flask then deletes the
// review with all its comments, replies, votes and reports.
require_once 'config.php';
require_once 'includes/flask.php';

$reviewId = filter_input(INPUT_GET, 'id', FILTER_VALIDATE_INT);
if (!$reviewId || $reviewId < 1) {
    show_message_page(404, 'Review not found', "That review doesn't exist.");
}
$pageUrl = 'delete_review.php?id=' . $reviewId;
// Who is visiting, checked with Flask's /api/me. require_login() and
// require_admin() reuse this answer instead of asking Flask again.
$currentUser = chk_user();
require_login($pageUrl);

// Flask only returns the review to its author
$result = flask_api('GET', '/reviews/' . $reviewId . '/edit');
if (flask_needs_login($result)) {
    header('Location: login.php?next=' . urlencode($pageUrl), true, 303);
    exit;
}
if ($result['status'] === 403) {
    show_message_page(403, 'Not your review', 'You can only delete reviews you wrote.');
}
if ($result['status'] === 404) {
    show_message_page(404, 'Review not found', "That review doesn't exist.");
}
if ($result['status'] !== 200) {
    show_message_page(503, 'Review unavailable', api_errors($result)[0]);
}
$review = $result['data']['review'];
$cancel = $review['status'] === 'visible' ? 'review.php?id=' . $reviewId : 'account.php';
$errors = [];

if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    if (!form_token_valid()) {
        $errors = ['Your form expired. Please try again.'];
    } else {
        $delete = flask_api('DELETE', '/reviews/' . $reviewId);
        if ($delete['status'] === 200) {
            flash_message('Your review was deleted.');
            header('Location: professorpage.php?id=' . (int)$review['prof_id'], true, 303);
            exit;
        }
        if (flask_needs_login($delete)) {
            header('Location: login.php?next=' . urlencode($pageUrl), true, 303);
            exit;
        }
        $errors = api_errors($delete, "We couldn't delete your review. Please try again.");
    }
}

$token = form_token();
?>
<!DOCTYPE html>
<html lang="en">

<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Delete Your Review | CSUB Rate Your Professor</title>
    <link rel="stylesheet" href="<?= htmlspecialchars(stylesheet_url()) ?>">
</head>

<body>
    <?php include 'includes/navbar.php'; ?>
    <main class="page auth-page">
        <section class="auth-card">
            <span class="section-kicker">Delete review</span>
            <h1>Delete your review?</h1>
            <p class="muted">
                Your review of <?= htmlspecialchars($review['first_name'] . ' ' . $review['last_name']) ?>:
            </p>
            <blockquote class="quoted-content"><?= nl2br(htmlspecialchars($review['body'])) ?></blockquote>
            <p class="form-error">This permanently deletes your review and all its comments, replies, votes and reports.</p>

            <?php foreach ($errors as $error): ?>
                <p class="form-error" role="alert"><?= htmlspecialchars($error) ?></p>
            <?php endforeach; ?>

            <form method="POST" action="<?= htmlspecialchars($pageUrl) ?>" class="stack-form">
                <input type="hidden" name="form_token" value="<?= htmlspecialchars($token) ?>">
                <button type="submit" class="button button-danger">Delete Review Permanently</button>
            </form>
            <p class="auth-switch"><a href="<?= htmlspecialchars($cancel) ?>">Cancel</a></p>
        </section>
    </main>
    <?php include 'includes/footer.php'; ?>
</body>

</html>
