<?php
// Edit your own review: edit_review.php?id=N
// Replaces Flask's /review/N/edit. Flask loads the review (only for its
// author) and saves the changes with the same checks as a new review.
require_once 'config.php';
require_once 'includes/flask.php';
require_once 'includes/review_form.php';

$reviewId = filter_input(INPUT_GET, 'id', FILTER_VALIDATE_INT);
if (!$reviewId || $reviewId < 1) {
    show_message_page(404, 'Review not found', "That review doesn't exist.");
}
$pageUrl = 'edit_review.php?id=' . $reviewId;
// Who is visiting, checked with Flask's /api/me. require_login() and
// require_admin() reuse this answer instead of asking Flask again.
$currentUser = chk_user();
$reviewUser = require_login($pageUrl);

$result = flask_api('GET', '/reviews/' . $reviewId . '/edit');
if (flask_needs_login($result)) {
    header('Location: login.php?next=' . urlencode($pageUrl), true, 303);
    exit;
}
if ($result['status'] === 403) {
    show_message_page(403, 'Not your review', 'You can only edit reviews you wrote.');
}
if ($result['status'] === 404) {
    show_message_page(404, 'Review not found', "That review doesn't exist.");
}
if ($result['status'] !== 200) {
    show_message_page(503, 'Review unavailable', api_errors($result)[0]);
}

$saved = $result['data']['review'];
$teachingOptions = $result['data']['teaching_options'] ?? [];
$grades = $result['data']['grades'] ?? [];
$isVisible = $saved['status'] === 'visible';

// What review_form_view.php needs
$id = (int)$saved['prof_id'];
$professor = ['first_name' => $saved['first_name'], 'last_name' => $saved['last_name']];
$optionalYesNo = fn($value) => $value === null ? '' : (string)(int)$value;
$reviewValues = [
    'course_id' => (string)$saved['course_id'],
    'teaching_id' => (string)$saved['teaching_id'],
    'body' => $saved['body'],
    'rating' => (string)$saved['rating'],
    'difficulty' => (string)$saved['difficulty'],
    'grade' => $saved['grade'] ?? '',
    'attendance' => $optionalYesNo($saved['attendance']),
    'textbook' => $optionalYesNo($saved['textbook']),
    'would_retake' => (string)(int)$saved['would_retake'],
    'tags' => array_map('intval', $saved['tags'] ?? []),
];
$reviewErrors = [];

if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    [$reviewValues, $reviewErrors, $payload] = collect_review_answers($teachingOptions);
    if (!$reviewErrors) {
        $update = flask_api('PUT', '/reviews/' . $reviewId, $payload);
        if ($update['status'] === 200) {
            flash_message('Your review was updated.');
            // Hidden or removed reviews stay off public pages, so come back here
            header('Location: ' . ($isVisible ? 'review.php?id=' . $reviewId : $pageUrl), true, 303);
            exit;
        }
        if (flask_needs_login($update)) {
            header('Location: login.php?next=' . urlencode($pageUrl), true, 303);
            exit;
        }
        $reviewErrors = api_errors($update, "We couldn't update your review. Please try again.");
    }
}

$flash = take_flash_messages();
$reviewToken = form_token();
$reviewChoices = review_form_choices($reviewValues['tags'], $grades);
$writeMode = true;
$reviewForm = [
    'kicker' => 'Edit your review',
    'heading' => 'Your review of ' . $saved['first_name'] . ' ' . $saved['last_name'],
    'intro' => 'Change any answer, then save.',
    'action' => $pageUrl,
    'submit' => 'Save Changes',
    'cancel' => $isVisible ? 'review.php?id=' . $reviewId : 'account.php',
    'note' => $isVisible ? null
        : 'This review is ' . $saved['status'] . ' by a moderator. Saving changes keeps it off public pages.',
];
?>
<!DOCTYPE html>
<html lang="en">

<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Edit Your Review | CSUB Rate Your Professor</title>
    <link rel="stylesheet" href="<?= htmlspecialchars(stylesheet_url()) ?>">
</head>

<body>
    <?php include 'includes/navbar.php'; ?>
    <main class="page">
        <div class="breadcrumb">
            <span><a href="index.php">Home</a><b>/</b></span>
            <span><a href="professorpage.php?id=<?= $id ?>"><?= htmlspecialchars($professor['first_name'] . ' ' . $professor['last_name']) ?></a><b>/</b></span>
            <span>Edit review</span>
        </div>

        <?= flash_html($flash) ?>

        <?php include 'includes/review_form_view.php'; ?>

        <p class="danger-link">
            Want to remove it instead?
            <a href="delete_review.php?id=<?= (int)$reviewId ?>">Delete this review</a>
        </p>
    </main>
    <?php include 'includes/footer.php'; ?>
</body>

</html>
