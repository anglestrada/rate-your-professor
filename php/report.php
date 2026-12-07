<?php
// Report a review (report.php?review=N) or a comment on it (&comment=M).
// Replaces Flask's /review/N/report pages. Flask checks and saves the report
// with the logged-in user as the reporter; admins see it in admin_reports.php.
require_once 'config.php';
require_once 'includes/flask.php';

$reviewId = filter_input(INPUT_GET, 'review', FILTER_VALIDATE_INT);
$commentId = filter_input(INPUT_GET, 'comment', FILTER_VALIDATE_INT) ?: null;
if (!$reviewId || $reviewId < 1 || ($commentId !== null && $commentId < 1)) {
    show_message_page(404, 'Not found', "That review or comment doesn't exist or isn't public.");
}
$pageUrl = 'report.php?review=' . $reviewId . ($commentId ? '&comment=' . $commentId : '');
$backUrl = 'review.php?id=' . $reviewId . ($commentId ? '#comment-' . $commentId : '');
// Who is visiting, checked with Flask's /api/me. require_login() and
// require_admin() reuse this answer instead of asking Flask again.
$currentUser = chk_user();
require_login($pageUrl);

$target = flask_api('GET', '/reports/target?' . http_build_query([
    'review_id' => $reviewId,
    'comment_id' => $commentId,
]));
if (flask_needs_login($target)) {
    header('Location: login.php?next=' . urlencode($pageUrl), true, 303);
    exit;
}
if ($target['status'] === 404) {
    show_message_page(404, 'Not found', "That review or comment doesn't exist or isn't public.");
}
if ($target['status'] !== 200) {
    show_message_page(503, 'Reporting unavailable', api_errors($target)[0]);
}
$review = $target['data']['review'];
$comment = $target['data']['comment'] ?? null;
$reasons = $target['data']['reasons'] ?? [];
$what = $comment ? 'comment' : 'review';

$values = ['reason' => '', 'summary' => ''];
$errors = [];

if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    foreach ($values as $key => $_) {
        $value = $_POST[$key] ?? '';
        $values[$key] = is_string($value) ? $value : '';
    }
    if (!form_token_valid()) {
        $errors = ['Your form expired. Please try again.'];
    } else {
        $result = flask_api('POST', '/reports', [
            'review_id' => $reviewId,
            'comment_id' => $commentId,
            'reason' => $values['reason'],
            'summary' => $values['summary'],
        ]);
        if ($result['status'] === 201) {
            flash_message('Your report was submitted. Thank you.');
            header('Location: ' . $backUrl, true, 303);
            exit;
        }
        if (flask_needs_login($result)) {
            header('Location: login.php?next=' . urlencode($pageUrl), true, 303);
            exit;
        }
        $errors = api_errors($result, "We couldn't submit your report. Please try again.");
    }
}

$token = form_token();
?>
<!DOCTYPE html>
<html lang="en">

<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Report <?= ucfirst($what) ?> | CSUB Rate Your Professor</title>
    <link rel="stylesheet" href="<?= htmlspecialchars(stylesheet_url()) ?>">
</head>

<body>
    <?php include 'includes/navbar.php'; ?>
    <main class="page auth-page">
        <section class="auth-card">
            <span class="section-kicker">Report <?= $what ?></span>
            <h1>Report this <?= $what ?></h1>
            <p class="muted">
                <?php if ($comment): ?>
                    Comment by <strong><?= htmlspecialchars($comment['username']) ?></strong> on a review of
                <?php else: ?>
                    Review of
                <?php endif; ?>
                <?= htmlspecialchars($review['first_name'] . ' ' . $review['last_name']) ?>
            </p>
            <blockquote class="quoted-content"><?= nl2br(htmlspecialchars($comment['body'] ?? $review['body'])) ?></blockquote>

            <?php foreach ($errors as $error): ?>
                <p class="form-error" role="alert"><?= htmlspecialchars($error) ?></p>
            <?php endforeach; ?>

            <form method="POST" action="<?= htmlspecialchars($pageUrl) ?>" class="stack-form">
                <input type="hidden" name="form_token" value="<?= htmlspecialchars($token) ?>">

                <label for="reason">Reason</label>
                <select id="reason" name="reason" required>
                    <option value="">Choose a reason</option>
                    <?php foreach ($reasons as $value => $label): ?>
                        <option value="<?= htmlspecialchars($value) ?>" <?= $values['reason'] === $value ? 'selected' : '' ?>>
                            <?= htmlspecialchars($label) ?>
                        </option>
                    <?php endforeach; ?>
                </select>

                <label for="summary">Summary (optional, up to 500 characters)</label>
                <textarea id="summary" name="summary" rows="4" maxlength="500"><?= htmlspecialchars($values['summary']) ?></textarea>

                <button type="submit" class="button button-primary">Submit Report</button>
            </form>
            <p class="auth-switch"><a href="<?= htmlspecialchars($backUrl) ?>">Back to the review</a></p>
        </section>
    </main>
    <?php include 'includes/footer.php'; ?>
</body>

</html>
