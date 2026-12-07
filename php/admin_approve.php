<?php
// Approve a request: admin_approve.php?id=N. Replaces Flask's
// /admin/submissions/N/approve. The admin checks the details; Flask adds the
// professor or course and marks the request approved together.
require_once 'config.php';
require_once 'includes/flask.php';

$submissionId = filter_input(INPUT_GET, 'id', FILTER_VALIDATE_INT);
$pageUrl = 'admin_approve.php?id=' . (int)$submissionId;
// Who is visiting, checked with Flask's /api/me. require_login() and
// require_admin() reuse this answer instead of asking Flask again.
$currentUser = chk_user();
require_admin($pageUrl);
if (!$submissionId || $submissionId < 1) {
    show_message_page(404, 'Request not found', "That request doesn't exist.");
}

$result = flask_api('GET', '/admin/submissions/' . $submissionId);
if (flask_needs_login($result)) {
    header('Location: login.php?next=' . urlencode($pageUrl), true, 303);
    exit;
}
if ($result['status'] === 409) {
    flash_message('That request was already handled.');
    header('Location: admin_requests.php', true, 303);
    exit;
}
if ($result['status'] === 404) {
    show_message_page(404, 'Request not found', "That request doesn't exist.");
}
if ($result['status'] !== 200) {
    show_message_page(503, 'Requests unavailable', api_errors($result)[0]);
}
$sub = $result['data']['submission'];
$departments = $result['data']['departments'] ?? [];
$values = $result['data']['values'] + ['first_name' => '', 'last_name' => '', 'title' => '',
                                        'subject' => '', 'course_number' => '', 'dept_id' => null];
$isProfessor = $sub['submission_type'] === 'professor';
// For a course request that names a professor: who, which semesters, and
// whether the course exists / the professor already teaches it
$plan = $result['data']['plan'] ?? null;
$error = null;

if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    foreach (['first_name', 'last_name', 'title', 'subject', 'course_number', 'dept_id'] as $key) {
        $value = $_POST[$key] ?? '';
        $values[$key] = is_string($value) ? trim($value) : '';
    }
    if (!form_token_valid()) {
        $error = 'Your form expired. Please try again.';
    } else {
        $approve = flask_api('POST', '/admin/submissions/' . $submissionId . '/approve', $values);
        if (flask_needs_login($approve)) {
            header('Location: login.php?next=' . urlencode($pageUrl), true, 303);
            exit;
        }
        if ($approve['status'] === 200) {
            flash_message($approve['data']['message'] ?? 'Request approved and added.');
            header('Location: admin_requests.php', true, 303);
            exit;
        }
        if ($approve['status'] === 409 && empty($approve['data']['values'])) {
            flash_message('That request was already handled.');
            header('Location: admin_requests.php', true, 303);
            exit;
        }
        $error = api_errors($approve)[0];
        // Flask upper-cases the subject and number, so show its version
        $values = array_merge($values, $approve['data']['values'] ?? []);
    }
}

$token = form_token();
$requested = $sub['submitted_prof_name'] ?? $sub['submitted_class_code'] ?? '';
?>
<!DOCTYPE html>
<html lang="en">

<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Approve Request | CSUB Rate Your Professor</title>
    <link rel="stylesheet" href="<?= htmlspecialchars(stylesheet_url()) ?>">
</head>

<body>
    <?php include 'includes/navbar.php'; ?>
    <main class="page admin-page">
        <section class="auth-card admin-form-card">
            <span class="section-kicker">Approve request</span>
            <h1><?= htmlspecialchars($requested) ?></h1>
            <p class="muted form-intro">
                Requested as a <?= htmlspecialchars($sub['submission_type']) ?><?= $sub['submitted_dept'] ? ' in ' . htmlspecialchars($sub['submitted_dept']) : '' ?>.
                Check the details below; this is what gets saved.
            </p>

            <?php if ($error !== null): ?>
                <p class="form-error" role="alert"><?= htmlspecialchars($error) ?></p>
            <?php endif; ?>

            <?php if ($plan): ?>
                <div class="approval-plan">
                    <p><strong>Professor:</strong> <?= htmlspecialchars($plan['professor']) ?></p>
                    <p><strong>Semesters taught:</strong> <?= htmlspecialchars(implode(', ', $plan['terms']) ?: 'None given') ?></p>
                    <p class="approval-outcome">
                        <?php if ($plan['already_teaches']): ?>
                            <?= htmlspecialchars($plan['professor']) ?> already teaches this course, so approving changes nothing.
                        <?php elseif ($plan['course_exists']): ?>
                            This course already exists. Approving links it to <?= htmlspecialchars($plan['professor']) ?> for these semesters.
                        <?php else: ?>
                            Approving adds the course and links it to <?= htmlspecialchars($plan['professor']) ?> for these semesters.
                        <?php endif; ?>
                    </p>
                </div>
            <?php endif; ?>

            <form method="POST" action="<?= htmlspecialchars($pageUrl) ?>" class="stack-form">
                <input type="hidden" name="form_token" value="<?= htmlspecialchars($token) ?>">

                <?php if ($isProfessor): ?>
                    <label for="first_name">First name</label>
                    <input id="first_name" name="first_name" maxlength="50" required value="<?= htmlspecialchars((string)$values['first_name']) ?>">
                    <label for="last_name">Last name</label>
                    <input id="last_name" name="last_name" maxlength="50" required value="<?= htmlspecialchars((string)$values['last_name']) ?>">
                    <label for="title">Title (optional)</label>
                    <input id="title" name="title" maxlength="50" placeholder="Associate Professor" value="<?= htmlspecialchars((string)$values['title']) ?>">
                <?php else: ?>
                    <label for="subject">Subject</label>
                    <input id="subject" name="subject" maxlength="10" required value="<?= htmlspecialchars((string)$values['subject']) ?>">
                    <label for="course_number">Course number</label>
                    <input id="course_number" name="course_number" maxlength="10" required value="<?= htmlspecialchars((string)$values['course_number']) ?>">
                    <label for="title">Course title</label>
                    <input id="title" name="title" maxlength="150" required placeholder="Database Systems" value="<?= htmlspecialchars((string)$values['title']) ?>">
                <?php endif; ?>

                <label for="dept_id">Department</label>
                <select id="dept_id" name="dept_id" required>
                    <option value="">Choose…</option>
                    <?php foreach ($departments as $dept): ?>
                        <option value="<?= (int)$dept['dept_id'] ?>" <?= (string)$values['dept_id'] === (string)$dept['dept_id'] ? 'selected' : '' ?>>
                            <?= htmlspecialchars($dept['code'] . ' – ' . $dept['name']) ?>
                        </option>
                    <?php endforeach; ?>
                </select>

                <button type="submit" class="button button-primary">Approve and Add</button>
            </form>
            <p class="auth-switch"><a href="admin_requests.php">Back to pending requests</a></p>
        </section>
    </main>
    <?php include 'includes/footer.php'; ?>
</body>

</html>
