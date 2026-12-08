<?php
// One review with its comments: review.php?id=N
// Replaces Flask's /review/N page. Flask's GET /api/reviews/N loads it, and
// votes and replies are sent to Flask (flask_app/review.py).
require_once 'config.php';
require_once 'includes/flask.php';
require_once 'includes/reply_form.php';

$reviewId = filter_input(INPUT_GET, 'id', FILTER_VALIDATE_INT);
if (!$reviewId || $reviewId < 1) {
    show_message_page(404, 'Review not found', "That review doesn't exist or isn't public.");
}
$pageUrl = 'review.php?id=' . $reviewId;

// Who is visiting (null if not logged in), checked with Flask's /api/me
$currentUser = chk_user();

$replyState = null;
$voteError = null;   // ['comment_id' => null|int, 'message' => string]

if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    $action = $_POST['action'] ?? '';

    if ($action === 'reply') {
        $replyState = submit_reply_form($pageUrl, [$reviewId]);

    } elseif ($action === 'vote') {
        require_login($pageUrl);
        $commentId = filter_input(INPUT_POST, 'comment_id', FILTER_VALIDATE_INT) ?: null;
        $anchor = $commentId ? 'comment-' . $commentId : 'review-votes';
        if (!form_token_valid()) {
            $voteError = ['comment_id' => $commentId, 'message' => 'Your form expired. Please try again.'];
        } else {
            $result = flask_api('POST', '/reviews/' . $reviewId . '/votes', [
                'value' => (string)($_POST['value'] ?? ''),
                'comment_id' => $commentId,
            ]);
            if ($result['status'] === 200) {
                header('Location: ' . $pageUrl . '#' . $anchor, true, 303);
                exit;
            }
            if (flask_needs_login($result)) {
                header('Location: login.php?next=' . urlencode($pageUrl), true, 303);
                exit;
            }
            $voteError = ['comment_id' => $commentId, 'message' => api_errors($result)[0]];
        }
    }
}

$flash = take_flash_messages();
$pageToken = $currentUser !== null ? form_token() : '';

$result = flask_api('GET', '/reviews/' . $reviewId);
if ($result['status'] === 404) {
    show_message_page(404, 'Review not found', "That review doesn't exist or isn't public.");
}
if ($result['status'] !== 200) {
    show_message_page(503, 'Review unavailable', api_errors($result)[0]);
}
$review = $result['data']['review'];
$tags = $result['data']['tags'] ?? [];
$comments = $result['data']['comments'] ?? [];
$isOwner = !empty($result['data']['is_owner']);

// Replies under their parent. A reply whose parent was moderated stays
// readable at the top level, as on the Flask page.
$commentIds = array_column($comments, 'comment_id');
$children = [];
foreach ($comments as $comment) {
    $parent = $comment['parent_comment_id'];
    $children[in_array($parent, $commentIds, true) ? $parent : 0][] = $comment;
}

// Open every thread after a reply or a reply error, so it's visible
$openThreads = $replyState !== null || isset($_GET['replied']);

$replyPage = [
    'url' => $pageUrl,
    'user' => $currentUser,
    'token' => $pageToken,
    'reply' => $replyState,
];

function review_date(?string $iso): string
{
    $time = $iso ? strtotime($iso) : false;
    return $time ? date('M d, Y', $time) : '';
}

// Upvote / score / downvote. Logged-out visitors get links to log in.
function vote_controls(array $item, ?int $commentId, ?array $currentUser, string $token, string $pageUrl, bool $own = false): string
{
    $score = (int)$item['score'];
    $mine = (int)$item['user_vote'];
    $label = $commentId === null ? 'review' : 'comment';

    if ($own) {
        return '<div class="vote-controls"><span class="vote-score" title="Votes on your ' . $label . '">'
            . $score . '</span></div>';
    }

    if ($currentUser === null) {
        $login = htmlspecialchars('login.php?next=' . urlencode($pageUrl));
        return '<div class="vote-controls"><a class="vote-button" href="' . $login
            . '" aria-label="Log in to upvote">▲</a><span class="vote-score">' . $score
            . '</span><a class="vote-button" href="' . $login
            . '" aria-label="Log in to downvote">▼</a></div>';
    }

    $target = $commentId === null ? 'review-votes' : 'comment-' . $commentId;
    $html = '<form method="POST" action="' . htmlspecialchars($pageUrl) . '#' . $target . '" class="vote-controls">';
    $html .= '<input type="hidden" name="action" value="vote">';
    $html .= '<input type="hidden" name="form_token" value="' . htmlspecialchars($token) . '">';
    if ($commentId !== null) {
        $html .= '<input type="hidden" name="comment_id" value="' . $commentId . '">';
    }
    foreach ([1 => ['▲', 'Upvote'], -1 => ['▼', 'Downvote']] as $value => [$arrow, $name]) {
        $selected = $mine === $value;
        $button = '<button type="submit" name="value" value="' . $value . '" class="vote-button'
            . ($selected ? ' is-selected' : '') . '" aria-pressed="' . ($selected ? 'true' : 'false')
            . '" title="' . $name . ($selected ? ' (click again to remove)' : '') . '" aria-label="'
            . $name . ' this ' . $label . '">' . $arrow . '</button>';
        $html .= $value === 1 ? $button . '<span class="vote-score">' . $score . '</span>' : $button;
    }
    return $html . '</form>';
}

function vote_error_html(?array $voteError, ?int $commentId): string
{
    if ($voteError === null || $voteError['comment_id'] !== $commentId) {
        return '';
    }
    return '<p class="form-error" role="alert">' . htmlspecialchars($voteError['message']) . '</p>';
}

function show_comments(array $children, int $parentId, array $ctx): void
{
    foreach ($children[$parentId] ?? [] as $comment) {
        $commentId = (int)$comment['comment_id'];
        $username = $comment['username'];
        $own = $ctx['user'] !== null && $ctx['user']['username'] === $username;
        $report = $own ? '' : '<a class="reply-button reply-secondary" href="report.php?review=' . $ctx['review_id']
            . '&amp;comment=' . $commentId . '">Report</a>';

        echo '<div class="review-comment" id="comment-' . $commentId . '">';
        echo '<div class="comment-header">';
        echo '<span class="comment-avatar">' . htmlspecialchars(strtoupper(mb_substr($username, 0, 1))) . '</span>';
        echo '<strong>' . htmlspecialchars($username) . '</strong>';
        echo '<span class="muted comment-date">' . htmlspecialchars(review_date($comment['created_at'])) . '</span>';
        echo '</div>';
        echo '<p>' . nl2br(htmlspecialchars($comment['body'])) . '</p>';
        echo vote_error_html($ctx['vote_error'], $commentId);
        echo '<div class="comment-footer">';
        echo reply_box($ctx['reply_page'], $ctx['review_id'], $commentId, $report);
        echo vote_controls($comment, $commentId, $ctx['user'], $ctx['token'], $ctx['url'], $own);
        echo '</div>';

        if (!empty($children[$commentId])) {
            echo '<details class="review-replies"' . ($ctx['open'] ? ' open' : '') . '>';
            echo '<summary>Show replies (' . count($children[$commentId]) . ')</summary>';
            echo '<div class="reply-list">';
            show_comments($children, $commentId, $ctx);
            echo '</div></details>';
        }
        echo '</div>';
    }
}

$professorName = $review['first_name'] . ' ' . $review['last_name'];
?>
<!DOCTYPE html>
<html lang="en">

<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Review of <?= htmlspecialchars($professorName) ?> | CSUB Rate Your Professor</title>
    <link rel="stylesheet" href="<?= htmlspecialchars(stylesheet_url()) ?>">
</head>

<body>
    <?php include 'includes/navbar.php'; ?>
    <main class="page review-page">
        <div class="breadcrumb">
            <span><a href="index.php">Home</a><b>/</b></span>
            <span><a href="professorpage.php?id=<?= (int)$review['prof_id'] ?>"><?= htmlspecialchars($professorName) ?></a><b>/</b></span>
            <span>Review</span>
        </div>

        <?= flash_html($flash) ?>
        <?php if (isset($_GET['replied'])): ?>
            <p class="form-notice">Your reply was posted.</p>
        <?php endif; ?>

        <article class="review-card review-detail" id="review-<?= (int)$review['review_id'] ?>">
            <div class="review-card-header">
                <div>
                    <span class="review-course">
                        <?= htmlspecialchars($review['subject'] . ' ' . $review['course_number']) ?>
                    </span>
                    <small><?= htmlspecialchars($review['course_title']) ?> · <?= htmlspecialchars($review['season'] . ' ' . $review['term_year']) ?></small>
                    <small class="review-author">
                        Review of <a href="professorpage.php?id=<?= (int)$review['prof_id'] ?>"><?= htmlspecialchars($professorName) ?></a>
                        by <strong><?= htmlspecialchars($review['username']) ?></strong>
                        on <?= htmlspecialchars(review_date($review['created_at'])) ?>
                    </small>
                </div>
                <div class="review-rating">
                    <strong><?= number_format((float)$review['rating'], 1) ?></strong><span>/ 5</span>
                </div>
            </div>

            <div class="review-meta">
                <div><span>Difficulty</span><strong><?= (int)$review['difficulty'] ?> / 5</strong></div>
                <div><span>Would Retake</span><strong><?= $review['would_retake'] === null ? 'N/A' : ($review['would_retake'] ? 'Yes' : 'No') ?></strong></div>
                <div><span>Grade</span><strong><?= htmlspecialchars($review['grade'] ?? 'N/A') ?></strong></div>
            </div>

            <div class="review-body review-body-stack">
                <p><?= nl2br(htmlspecialchars($review['body'])) ?></p>

                <?php if ($tags): ?>
                    <div class="review-tags">
                        <?php foreach ($tags as $tag): ?>
                            <span class="tag-chip tag-static"><?= htmlspecialchars($tag) ?></span>
                        <?php endforeach; ?>
                    </div>
                <?php endif; ?>
            </div>

            <!-- Edit/Delete/Report on the left, votes at the bottom right -->
            <div class="review-actions" id="review-votes">
                <div class="review-action-links">
                    <?php if ($isOwner): ?>
                        <a class="reply-button reply-secondary" href="edit_review.php?id=<?= (int)$review['review_id'] ?>">Edit</a>
                        <a class="reply-button reply-danger" href="delete_review.php?id=<?= (int)$review['review_id'] ?>">Delete</a>
                    <?php else: ?>
                        <a class="reply-button reply-secondary" href="report.php?review=<?= (int)$review['review_id'] ?>">Report</a>
                    <?php endif; ?>
                </div>
                <?= vote_controls($review, null, $currentUser, $pageToken, $pageUrl, $isOwner) ?>
            </div>
            <?= vote_error_html($voteError, null) ?>
        </article>

        <section class="content-card comments-section" id="comments">
            <div class="content-heading">
                <div>
                    <h2>Comments (<?= count($comments) ?>)</h2>
                    <p>Replies from other students.</p>
                </div>
            </div>

            <?php if (!$comments): ?>
                <p class="empty-state">No comments yet. Be the first to reply.</p>
            <?php else: ?>
                <div class="reply-list">
                    <?php show_comments($children, 0, [
                        'review_id' => (int)$review['review_id'],
                        'url' => $pageUrl,
                        'user' => $currentUser,
                        'token' => $pageToken,
                        'reply_page' => $replyPage,
                        'vote_error' => $voteError,
                        'open' => $openThreads,
                    ]); ?>
                </div>
            <?php endif; ?>

            <div class="add-comment">
                <?= reply_box($replyPage, (int)$review['review_id'], null) ?>
            </div>
        </section>
    </main>
    <?php include 'includes/footer.php'; ?>
</body>

</html>
