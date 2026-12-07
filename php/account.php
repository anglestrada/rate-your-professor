<?php
// The logged-in user's details, reviews, comments and requests.
// Flask's GET /api/account (flask_app/account.py) runs the queries.
require_once 'config.php';
require_once 'includes/flask.php';

// Who is visiting, checked with Flask's /api/me. require_login() and
// require_admin() reuse this answer instead of asking Flask again.
$currentUser = chk_user();
require_login('account.php');

if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    $commentId = filter_input(INPUT_POST, 'comment_id', FILTER_VALIDATE_INT);
    if (!form_token_valid()) {
        flash_message('Your form expired. Please try again.', 'error');
    } elseif (!$commentId || $commentId < 1) {
        flash_message("That comment doesn't exist.", 'error');
    } else {
        $deleted = flask_api('DELETE', '/comments/' . $commentId);
        if (flask_needs_login($deleted)) {
            header('Location: login.php?next=account.php', true, 303);
            exit;
        }
        if ($deleted['status'] === 200) {
            flash_message('Comment deleted.');
        } else {
            flash_message(api_errors($deleted)[0], 'error');
        }
    }
    header('Location: account.php', true, 303);
    exit;
}

$result = flask_api('GET', '/account');
if (flask_needs_login($result)) {
    header('Location: login.php?next=account.php', true, 303);
    exit;
}
$loadError = $result['status'] === 200 ? null : api_errors($result)[0];
$account = $result['data'] ?? [];
$user = $account['user'] ?? null;
$reviews = $account['reviews'] ?? [];
$comments = $account['comments'] ?? [];
$requests = $account['requests'] ?? [];
$flash = take_flash_messages();
$token = form_token();

// "2026-03-04T10:15:00" -> "Mar 04, 2026"
function account_date(?string $iso): string
{
    $time = $iso ? strtotime($iso) : false;
    return $time ? date('M d, Y', $time) : '';
}

// First 200 characters, like the Flask page's truncate(200)
function account_excerpt(string $text): string
{
    return mb_strlen($text) > 200 ? rtrim(mb_substr($text, 0, 197)) . '...' : $text;
}
?>
<!DOCTYPE html>
<html lang="en">

<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>My Account | CSUB Rate Your Professor</title>
    <link rel="stylesheet" href="<?= htmlspecialchars(stylesheet_url()) ?>">
</head>

<body>
    <?php include 'includes/navbar.php'; ?>
    <main class="page account-page">
        <?php if ($loadError !== null || $user === null): ?>
            <p class="form-error" role="alert"><?= htmlspecialchars($loadError ?? 'We couldn\'t load your account.') ?></p>
        <?php else: ?>
            <?= flash_html($flash) ?>
            <section class="account-header">
                <div class="avatar avatar-large"><?= htmlspecialchars(strtoupper(mb_substr($user['username'], 0, 1))) ?></div>
                <div>
                    <span class="section-kicker">My Account</span>
                    <h1><?= htmlspecialchars($user['username']) ?></h1>
                    <p class="muted">
                        <?= htmlspecialchars($user['email']) ?>
                        <?php if (!empty($user['class_year'])): ?> · <?= htmlspecialchars($user['class_year']) ?><?php endif; ?>
                        · Joined <?= htmlspecialchars(account_date($user['created_at'])) ?>
                    </p>
                </div>
            </section>

            <section class="content-card account-section">
                <div class="content-heading">
                    <div><h2>My Reviews (<?= count($reviews) ?>)</h2></div>
                </div>
                <?php if (empty($reviews)): ?>
                    <p class="empty-state">You haven't written any reviews yet. Find a professor and choose <strong>Write a Review</strong>.</p>
                <?php else: ?>
                    <ul class="account-list">
                        <?php foreach ($reviews as $review): ?>
                            <li>
                                <p>
                                    <a class="card-title" href="professorpage.php?id=<?= (int)$review['prof_id'] ?>">
                                        <?= htmlspecialchars($review['first_name'] . ' ' . $review['last_name']) ?></a>
                                    · <?= htmlspecialchars($review['subject'] . ' ' . $review['course_number']) ?>
                                    · <?= htmlspecialchars($review['season'] . ' ' . $review['term_year']) ?>
                                    <?php if ($review['status'] !== 'visible'): ?>
                                        <em>(<?= htmlspecialchars($review['status']) ?> by a moderator)</em>
                                    <?php endif; ?>
                                </p>
                                <p class="muted">
                                    Rating: <?= (int)$review['rating'] ?>/5 · Difficulty: <?= (int)$review['difficulty'] ?>/5
                                    · <?= htmlspecialchars(account_date($review['created_at'])) ?>
                                    <?php if ($review['status'] === 'visible'): ?>
                                        · <a href="review.php?id=<?= (int)$review['review_id'] ?>">Open review</a>
                                    <?php endif; ?>
                                    · <a href="edit_review.php?id=<?= (int)$review['review_id'] ?>">Edit</a>
                                    · <a href="delete_review.php?id=<?= (int)$review['review_id'] ?>">Delete</a>
                                </p>
                                <p><?= htmlspecialchars(account_excerpt($review['body'])) ?></p>
                            </li>
                        <?php endforeach; ?>
                    </ul>
                <?php endif; ?>
            </section>

            <section class="content-card account-section">
                <div class="content-heading">
                    <div><h2>My Comments (<?= count($comments) ?>)</h2></div>
                </div>
                <?php if (empty($comments)): ?>
                    <p class="empty-state">You haven't commented on any reviews yet.</p>
                <?php else: ?>
                    <ul class="account-list">
                        <?php foreach ($comments as $comment): ?>
                            <li>
                                <p>
                                    On a review of
                                    <a class="card-title" href="<?= $comment['review_status'] === 'visible'
                                        ? 'review.php?id=' . (int)$comment['review_id']
                                        : 'professorpage.php?id=' . (int)$comment['prof_id'] ?>">
                                        <?= htmlspecialchars($comment['first_name'] . ' ' . $comment['last_name']) ?></a>
                                    · <?= htmlspecialchars(account_date($comment['created_at'])) ?>
                                    <?php if ($comment['status'] !== 'visible'): ?>
                                        <em>(<?= htmlspecialchars($comment['status']) ?> by a moderator)</em>
                                    <?php endif; ?>
                                </p>
                                <p><?= htmlspecialchars(account_excerpt($comment['body'])) ?></p>
                                <div class="admin-row-actions">
                                    <a href="edit_comment.php?id=<?= (int)$comment['comment_id'] ?>">Edit</a>
                                    <form method="POST" action="account.php" class="inline-form"
                                        onsubmit="return confirm('Delete this comment?');">
                                        <input type="hidden" name="form_token" value="<?= htmlspecialchars($token) ?>">
                                        <input type="hidden" name="comment_id" value="<?= (int)$comment['comment_id'] ?>">
                                        <button type="submit" class="button button-secondary">Delete</button>
                                    </form>
                                </div>
                            </li>
                        <?php endforeach; ?>
                    </ul>
                <?php endif; ?>
            </section>

            <section class="content-card account-section" id="requests">
                <div class="content-heading">
                    <div><h2>My Requests (<?= count($requests) ?>)</h2></div>
                    <a class="button button-secondary" href="request_professor.php">New Request</a>
                </div>
                <?php if (isset($_GET['requested'])): ?>
                    <p class="form-notice">Request sent. An admin will review it.</p>
                <?php endif; ?>
                <?php if (empty($requests)): ?>
                    <p class="empty-state">No requests yet. <a href="request_professor.php">Request a professor or course</a></p>
                <?php else: ?>
                    <ul class="account-list">
                        <?php foreach ($requests as $request): ?>
                            <li>
                                <strong><?= htmlspecialchars($request['submitted_prof_name'] ?? $request['submitted_class_code'] ?? '') ?></strong>
                                (<?= htmlspecialchars($request['submission_type']) ?>)
                                · <?= htmlspecialchars(account_date($request['created_at'])) ?>
                                · <span class="status-<?= htmlspecialchars($request['status']) ?>"><?= htmlspecialchars($request['status']) ?></span>
                                <?php if ($request['status'] === 'rejected'): ?>
                                    : <?= htmlspecialchars($request['reject_reason'] ?? '') ?>
                                <?php endif; ?>
                            </li>
                        <?php endforeach; ?>
                    </ul>
                <?php endif; ?>
            </section>
        <?php endif; ?>
    </main>
    <?php include 'includes/footer.php'; ?>
</body>

</html>
