<?php
// "Reply" on professorpage.php?id=N.
//
// Replying to a review saves a comment with no parent_comment_id. Replying
// to a comment saves one whose parent_comment_id is that comment. PHP shows
// the form and collects the text; Flask (POST /api/reviews/<id>/comments in
// flask_app/review.py) checks it and saves it with the logged-in user's ID.
//
// Needs includes/flask.php.

// Send a submitted reply to Flask and redirect to it on success.
// $pageUrl is the page the form is on, e.g. professorpage.php?id=4 or
// review.php?id=12. Returns the reply's state so the form can be shown
// again with its error.
function submit_reply_form(string $pageUrl, array $reviewIdsOnPage): array
{
    require_login($pageUrl);

    $reviewId = filter_input(INPUT_POST, 'review_id', FILTER_VALIDATE_INT);
    $parentId = filter_input(INPUT_POST, 'parent_comment_id', FILTER_VALIDATE_INT);
    $body = $_POST['body'] ?? '';
    $state = [
        'review_id' => $reviewId ?: null,
        'parent_comment_id' => $parentId ?: null,
        'body' => is_string($body) ? $body : '',
        'errors' => [],
    ];

    if (!form_token_valid()) {
        $state['errors'] = ['Your form expired. Please try again.'];
        return $state;
    }
    if (!in_array($state['review_id'], $reviewIdsOnPage, true)) {
        $state['errors'] = ["That review isn't on this page."];
        return $state;
    }

    $result = flask_api('POST', '/reviews/' . $state['review_id'] . '/comments', [
        'body' => $state['body'],
        'parent_comment_id' => $state['parent_comment_id'],
    ]);
    if ($result['status'] === 201) {
        $commentId = (int)($result['data']['comment_id'] ?? 0);
        header('Location: ' . $pageUrl
            . '&replied=' . $commentId . '&review=' . $state['review_id']
            . '#comment-' . $commentId, true, 303);
        exit;
    }
    if (flask_needs_login($result)) {
        header('Location: login.php?next=' . urlencode($pageUrl), true, 303);
        exit;
    }
    $state['errors'] = api_errors($result, "We couldn't post your reply. Please try again.");
    return $state;
}

// The Reply button and its form, for a review ($parentId null) or a comment.
// $page holds url (the page the form is on), user, token and reply (the
// state from submit_reply_form()). $extra is more HTML for the same row,
// like the Report link.
function reply_box(array $page, int $reviewId, ?int $parentId, string $extra = ''): string
{
    if ($page['user'] === null) {
        $login = 'login.php?next=' . urlencode($page['url']);
        return '<div class="reply-actions">' . $extra . '<a class="reply-button" href="'
            . htmlspecialchars($login) . '">Reply</a></div>';
    }

    $reply = $page['reply'];
    $isThis = $reply !== null
        && $reply['review_id'] === $reviewId
        && $reply['parent_comment_id'] === $parentId;
    $target = $parentId === null ? 'review-' . $reviewId : 'comment-' . $parentId;
    $fieldId = 'reply-' . $target;

    $html = '<details class="reply-box"' . ($isThis ? ' open' : '') . '>';
    $html .= '<summary class="reply-button">Reply</summary>';
    $html .= '<form method="POST" action="' . htmlspecialchars($page['url'])
        . '#' . $target . '" class="stack-form reply-form">';
    $html .= '<input type="hidden" name="action" value="reply">';
    $html .= '<input type="hidden" name="form_token" value="' . htmlspecialchars($page['token']) . '">';
    $html .= '<input type="hidden" name="review_id" value="' . $reviewId . '">';
    if ($parentId !== null) {
        $html .= '<input type="hidden" name="parent_comment_id" value="' . $parentId . '">';
    }
    if ($isThis) {
        foreach ($reply['errors'] as $error) {
            $html .= '<p class="form-error" role="alert">' . htmlspecialchars($error) . '</p>';
        }
    }
    $html .= '<label for="' . $fieldId . '">'
        . ($parentId === null ? 'Reply to this review' : 'Reply to this comment') . '</label>';
    $html .= '<textarea id="' . $fieldId . '" name="body" rows="3" maxlength="65535" required>'
        . ($isThis ? htmlspecialchars($reply['body']) : '') . '</textarea>';
    $html .= '<button type="submit" class="button button-primary">Post Reply</button>';
    $html .= '</form></details>';
    return '<div class="reply-actions">' . $extra . $html . '</div>';
}
