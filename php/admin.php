<?php
// Admin dashboard. Replaces Flask's /admin; counts come from /api/admin/summary.
require_once 'config.php';
require_once 'includes/flask.php';

// Who is visiting, checked with Flask's /api/me. require_login() and
// require_admin() reuse this answer instead of asking Flask again.
$currentUser = chk_user();
require_admin('admin.php');

$result = flask_api('GET', '/admin/summary');
if (flask_needs_login($result)) {
    header('Location: login.php?next=admin.php', true, 303);
    exit;
}
$counts = $result['data']['counts'] ?? null;
$error = $result['status'] === 200 ? null : api_errors($result)[0];
$flash = take_flash_messages();
?>
<!DOCTYPE html>
<html lang="en">

<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Admin | CSUB Rate Your Professor</title>
    <link rel="stylesheet" href="<?= htmlspecialchars(stylesheet_url()) ?>">
</head>

<body>
    <?php include 'includes/navbar.php'; ?>
    <main class="page admin-page">
        <div class="directory-head">
            <div><span class="section-kicker">Admin</span>
                <h1>Dashboard</h1>
                <p>Requests, reports and accounts that need attention.</p>
            </div>
        </div>
        <?= flash_html($flash) ?>

        <?php if ($error !== null): ?>
            <p class="form-error" role="alert"><?= htmlspecialchars($error) ?></p>
        <?php else: ?>
            <div class="admin-cards">
                <a class="admin-card" href="admin_requests.php">
                    <span class="stat-label">Requests</span>
                    <strong><?= (int)$counts['requests'] ?></strong>
                    <small>pending professor and course requests</small>
                </a>
                <a class="admin-card" href="admin_reports.php">
                    <span class="stat-label">Moderation Queue</span>
                    <strong><?= (int)$counts['reports'] ?></strong>
                    <small>open reports on <?= (int)$counts['reported'] ?> posts</small>
                </a>
                <div class="admin-card">
                    <span class="stat-label"><a href="admin_users.php">Users</a></span>
                    <strong><?= (int)$counts['users'] ?></strong>
                    <small>
                        <a href="admin_users.php?status=suspended"><?= (int)$counts['suspended'] ?> suspended</a>,
                        <a href="admin_users.php?status=banned"><?= (int)$counts['banned'] ?> banned</a>
                    </small>
                </div>
                <a class="admin-card" href="admin_statistics.php">
                    <span class="stat-label">Site Report</span>
                    <strong>4</strong>
                    <small>tables: departments, professors, terms and years</small>
                </a>
                <a class="admin-card" href="admin_activity.php">
                    <span class="stat-label">Activity Log</span>
                    <strong><?= (int)$counts['rating_changes'] + (int)$counts['deleted'] ?></strong>
                    <small><?= (int)$counts['rating_changes'] ?> rating changes, <?= (int)$counts['deleted'] ?> deleted posts</small>
                </a>
            </div>
        <?php endif; ?>
    </main>
    <?php include 'includes/footer.php'; ?>
</body>

</html>
