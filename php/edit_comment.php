<?php
require_once 'config.php';
require_once 'includes/flask.php';

$currentUser = chk_user();
$commentId = filter_input(INPUT_GET, 'id', FILTER_VALIDATE_INT);
$pageUrl = 'edit_comment.php?id=' . (int)$commentId;
require_login($pageUrl);

$result = flask_api('GET', '/account');
if (flask_needs_login($result)) {
    header('Location: login.php?next=' . urlencode($pageUrl), true, 303);
    exit;
}
$comment = null;
foreach ($result['data']['comments'] ?? [] as $row) {
    if ((int)$row['comment_id'] === (int)$commentId) {
        $comment = $row;
    }
}
if ($comment === null) {
    show_message_page(404, 'Comment not found', "That comment doesn't exist or isn't yours.");
}

$body = $comment['body'];
$errors = [];
if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    $body = (string)($_POST['body'] ?? '');
    if (!form_token_valid()) {
        $errors[] = 'Your form expired. Please try again.';
    } else {
        $saved = flask_api('PUT', '/comments/' . (int)$commentId, ['body' => $body]);
        if (flask_needs_login($saved)) {
            header('Location: login.php?next=' . urlencode($pageUrl), true, 303);
            exit;
        }
        if ($saved['status'] === 200) {
            flash_message('Comment updated.');
            header('Location: account.php', true, 303);
            exit;
        }
        $errors = api_errors($saved);
    }
}
$token = form_token();
?>
<!DOCTYPE html>
<html lang="en">

<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Edit Comment | CSUB Rate Your Professor</title>
    <link rel="stylesheet" href="<?= htmlspecialchars(stylesheet_url()) ?>">
</head>

<body>
    <?php include 'includes/navbar.php'; ?>
    <main class="page auth-page">
        <section class="auth-card">
            <span class="section-kicker">My Account</span>
            <h1>Edit comment</h1>
            <p class="muted">On a review of <?= htmlspecialchars($comment['first_name'] . ' ' . $comment['last_name']) ?></p>

            <?php foreach ($errors as $error): ?>
                <p class="form-error" role="alert"><?= htmlspecialchars($error) ?></p>
            <?php endforeach; ?>

            <form method="POST" action="<?= htmlspecialchars($pageUrl) ?>" class="stack-form">
                <input type="hidden" name="form_token" value="<?= htmlspecialchars($token) ?>">

                <label for="body">Comment</label>
                <textarea id="body" name="body" rows="5" required><?= htmlspecialchars($body) ?></textarea>

                <button type="submit" class="button button-primary">Save</button>
            </form>
            <p class="auth-switch"><a href="account.php">Back to my account</a></p>
        </section>
    </main>
    <?php include 'includes/footer.php'; ?>
</body>

</html>
