<?php
// Pending professor and course requests. Replaces Flask's /admin/submissions.
// Approving opens admin_approve.php; rejecting happens here.
require_once 'config.php';
require_once 'includes/flask.php';

// Who is visiting, checked with Flask's /api/me. require_login() and
// require_admin() reuse this answer instead of asking Flask again.
$currentUser = chk_user();
require_admin('admin_requests.php');

if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    $submissionId = filter_input(INPUT_POST, 'submission_id', FILTER_VALIDATE_INT);
    if (!form_token_valid()) {
        flash_message('Your form expired. Please try again.', 'error');
    } elseif (!$submissionId || $submissionId < 1) {
        flash_message("That request doesn't exist.", 'error');
    } else {
        $result = flask_api('POST', '/admin/submissions/' . $submissionId . '/reject', [
            'reject_reason' => (string)($_POST['reject_reason'] ?? ''),
        ]);
        if (flask_needs_login($result)) {
            header('Location: login.php?next=admin_requests.php', true, 303);
            exit;
        }
        if ($result['status'] === 200) {
            flash_message($result['data']['message'] ?? 'Request rejected.');
        } else {
            flash_message(api_errors($result)[0], 'error');
        }
    }
    header('Location: admin_requests.php', true, 303);
    exit;
}

$result = flask_api('GET', '/admin/submissions');
if (flask_needs_login($result)) {
    header('Location: login.php?next=admin_requests.php', true, 303);
    exit;
}
$pending = $result['data']['pending'] ?? [];
$error = $result['status'] === 200 ? null : api_errors($result)[0];
$flash = take_flash_messages();
$token = form_token();
?>
<!DOCTYPE html>
<html lang="en">

<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Pending Requests | CSUB Rate Your Professor</title>
    <link rel="stylesheet" href="<?= htmlspecialchars(stylesheet_url()) ?>">
</head>

<body>
    <?php include 'includes/navbar.php'; ?>
    <main class="page admin-page">
        <div class="directory-head">
            <div><span class="section-kicker">Admin</span>
                <h1>Pending Requests</h1>
                <p>Professors and courses students asked to add, oldest first.</p>
            </div>
        </div>
        <?= flash_html($flash) ?>

        <?php if ($error !== null): ?>
            <p class="form-error" role="alert"><?= htmlspecialchars($error) ?></p>
        <?php elseif (!$pending): ?>
            <p class="empty-state">No pending requests.</p>
        <?php else: ?>
            <div class="admin-table-wrap">
                <table class="admin-table">
                    <thead>
                        <tr><th>Type</th><th>Requested</th><th>Dept</th><th>From</th><th>Sent</th><th>Action</th></tr>
                    </thead>
                    <tbody>
                        <?php foreach ($pending as $sub): ?>
                            <tr>
                                <td><?= htmlspecialchars(ucfirst($sub['submission_type'])) ?></td>
                                <td>
                                    <strong><?= htmlspecialchars($sub['submitted_prof_name'] ?? $sub['submitted_class_code'] ?? '') ?></strong>
                                    <?php if (!empty($sub['submitted_prof_id'])): ?>
                                        <small class="request-detail">
                                            for <a href="professorpage.php?id=<?= (int)$sub['submitted_prof_id'] ?>"><?= htmlspecialchars($sub['prof_first_name'] . ' ' . $sub['prof_last_name']) ?></a>
                                            <?php if (!empty($sub['terms'])): ?>
                                                · <?= htmlspecialchars($sub['terms']) ?>
                                            <?php endif; ?>
                                        </small>
                                    <?php endif; ?>
                                </td>
                                <td><?= htmlspecialchars($sub['submitted_dept'] ?? '—') ?></td>
                                <td><?= htmlspecialchars($sub['username']) ?></td>
                                <td><?= htmlspecialchars(date('M d, Y', strtotime($sub['created_at']))) ?></td>
                                <td class="admin-row-actions">
                                    <a class="button button-primary" href="admin_approve.php?id=<?= (int)$sub['submission_id'] ?>">Approve…</a>
                                    <form method="POST" action="admin_requests.php" class="inline-form">
                                        <input type="hidden" name="form_token" value="<?= htmlspecialchars($token) ?>">
                                        <input type="hidden" name="submission_id" value="<?= (int)$sub['submission_id'] ?>">
                                        <input name="reject_reason" maxlength="255" required placeholder="Reason for rejecting"
                                               aria-label="Reason for rejecting">
                                        <button type="submit" class="button button-danger">Reject</button>
                                    </form>
                                </td>
                            </tr>
                        <?php endforeach; ?>
                    </tbody>
                </table>
            </div>
        <?php endif; ?>
    </main>
    <?php include 'includes/footer.php'; ?>
</body>

</html>
