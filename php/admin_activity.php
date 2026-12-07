<?php
require_once 'config.php';
require_once 'includes/flask.php';

$currentUser = chk_user();
require_admin('admin_activity.php');

$result = flask_api('GET', '/admin/activity');
if (flask_needs_login($result)) {
    header('Location: login.php?next=admin_activity.php', true, 303);
    exit;
}
$changes = $result['data']['changes'] ?? [];
$deleted = $result['data']['deleted'] ?? [];
$error = $result['status'] === 200 ? null : api_errors($result)[0];

function activity_date(?string $iso, string $format = 'M d, Y H:i'): string
{
    $time = $iso ? strtotime($iso) : false;
    return $time ? date($format, $time) : '';
}

function activity_excerpt(string $text): string
{
    return mb_strlen($text) > 160 ? rtrim(mb_substr($text, 0, 157)) . '...' : $text;
}
?>
<!DOCTYPE html>
<html lang="en">

<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Activity Log | CSUB Rate Your Professor</title>
    <link rel="stylesheet" href="<?= htmlspecialchars(stylesheet_url()) ?>">
</head>

<body>
    <?php include 'includes/navbar.php'; ?>
    <main class="page admin-page">
        <div class="directory-head">
            <div><span class="section-kicker">Admin</span>
                <h1>Activity Log</h1>
                <p>Rating changes and deleted posts, saved by database triggers.</p>
            </div>
        </div>

        <?php if ($error !== null): ?>
            <p class="form-error" role="alert"><?= htmlspecialchars($error) ?></p>
        <?php else: ?>
            <section class="report-section">
                <h2>Rating changes (<?= count($changes) ?>)</h2>
                <?php if (!$changes): ?>
                    <p class="empty-state">No review has had its rating or difficulty changed.</p>
                <?php else: ?>
                    <div class="admin-table-wrap">
                        <table class="admin-table">
                            <thead>
                                <tr><th>When</th><th>Review</th><th>Author</th><th>Rating</th>
                                    <th>Difficulty</th><th>Database user</th></tr>
                            </thead>
                            <tbody>
                                <?php foreach ($changes as $h): ?>
                                    <tr>
                                        <td><?= htmlspecialchars(activity_date($h['changed_at'])) ?></td>
                                        <td>
                                            <?php if ($h['last_name'] !== null): ?>
                                                <a href="review.php?id=<?= (int)$h['review_id'] ?>"><?= htmlspecialchars($h['first_name'] . ' ' . $h['last_name']) ?></a>,
                                                <?= htmlspecialchars($h['subject'] . ' ' . $h['course_number']) ?>
                                            <?php else: ?>
                                                Review <?= (int)$h['review_id'] ?> (deleted)
                                            <?php endif; ?>
                                        </td>
                                        <td><?= htmlspecialchars($h['username'] ?? '–') ?></td>
                                        <td><?= (int)$h['old_rating'] ?> → <?= (int)$h['new_rating'] ?></td>
                                        <td><?= (int)$h['old_difficulty'] ?> → <?= (int)$h['new_difficulty'] ?></td>
                                        <td><?= htmlspecialchars($h['changed_by']) ?></td>
                                    </tr>
                                <?php endforeach; ?>
                            </tbody>
                        </table>
                    </div>
                <?php endif; ?>
            </section>

            <section class="report-section">
                <h2>Deleted content (<?= count($deleted) ?>)</h2>
                <?php if (!$deleted): ?>
                    <p class="empty-state">Nothing has been deleted.</p>
                <?php else: ?>
                    <div class="admin-table-wrap">
                        <table class="admin-table">
                            <thead>
                                <tr><th>Deleted</th><th>Type</th><th>Author</th><th>Posted</th>
                                    <th>Text</th><th>Database user</th></tr>
                            </thead>
                            <tbody>
                                <?php foreach ($deleted as $d): ?>
                                    <tr>
                                        <td><?= htmlspecialchars(activity_date($d['deleted_at'])) ?></td>
                                        <td>
                                            <?= htmlspecialchars($d['content_type']) ?>
                                            <?php if ($d['status'] !== 'visible'): ?>(<?= htmlspecialchars($d['status']) ?>)<?php endif; ?>
                                        </td>
                                        <td><?= htmlspecialchars($d['username'] ?? '–') ?></td>
                                        <td><?= htmlspecialchars(activity_date($d['created_at'], 'M d, Y')) ?></td>
                                        <td><?= htmlspecialchars(activity_excerpt($d['body'])) ?></td>
                                        <td><?= htmlspecialchars($d['deleted_by']) ?></td>
                                    </tr>
                                <?php endforeach; ?>
                            </tbody>
                        </table>
                    </div>
                <?php endif; ?>
            </section>
        <?php endif; ?>
    </main>
    <?php include 'includes/footer.php'; ?>
</body>

</html>
