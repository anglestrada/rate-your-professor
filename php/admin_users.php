<?php
// Manage users: search, filter and suspend, ban or reactivate accounts.
// Replaces Flask's /admin/users. Admin accounts and your own can't be changed.
require_once 'config.php';
require_once 'includes/flask.php';

// Who is visiting, checked with Flask's /api/me. require_login() and
// require_admin() reuse this answer instead of asking Flask again.
$currentUser = chk_user();
require_admin('admin_users.php');

$q = trim((string)($_GET['q'] ?? ''));
$status = (string)($_GET['status'] ?? '');
$listUrl = 'admin_users.php' . (($q !== '' || $status !== '')
    ? '?' . http_build_query(array_filter(['q' => $q, 'status' => $status], 'strlen')) : '');

if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    $userId = filter_input(INPUT_POST, 'user_id', FILTER_VALIDATE_INT);
    if (!form_token_valid()) {
        flash_message('Your form expired. Please try again.', 'error');
    } elseif (!$userId || $userId < 1) {
        flash_message("That user doesn't exist.", 'error');
    } else {
        $result = flask_api('POST', '/admin/users/' . $userId . '/status', [
            'user_status' => (string)($_POST['user_status'] ?? ''),
        ]);
        if (flask_needs_login($result)) {
            header('Location: login.php?next=admin_users.php', true, 303);
            exit;
        }
        if ($result['status'] === 200) {
            flash_message($result['data']['message'] ?? 'Saved.');
        } else {
            flash_message(api_errors($result)[0], 'error');
        }
    }
    header('Location: ' . $listUrl, true, 303);
    exit;
}

$result = flask_api('GET', '/admin/users?' . http_build_query(['q' => $q, 'status' => $status]));
if (flask_needs_login($result)) {
    header('Location: login.php?next=admin_users.php', true, 303);
    exit;
}
$users = $result['data']['users'] ?? [];
$statuses = $result['data']['statuses'] ?? ['active', 'suspended', 'banned'];
$status = $result['data']['status'] ?? '';
$me = $result['data']['me'] ?? null;
$error = $result['status'] === 200 ? null : api_errors($result)[0];
$flash = take_flash_messages();
$token = form_token();

function user_date(?string $iso, string $none = '—'): string
{
    $time = $iso ? strtotime($iso) : false;
    return $time ? date('M d, Y', $time) : $none;
}
?>
<!DOCTYPE html>
<html lang="en">

<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Manage Users | CSUB Rate Your Professor</title>
    <link rel="stylesheet" href="<?= htmlspecialchars(stylesheet_url()) ?>">
</head>

<body>
    <?php include 'includes/navbar.php'; ?>
    <main class="page admin-page">
        <div class="directory-head">
            <div><span class="section-kicker">Admin</span>
                <h1>Manage Users</h1>
                <p>Suspend, ban or reactivate student accounts.</p>
            </div>
        </div>
        <?= flash_html($flash) ?>

        <form method="GET" action="admin_users.php" class="admin-filter">
            <input name="q" value="<?= htmlspecialchars($q) ?>" placeholder="Username or email" aria-label="Username or email">
            <select name="status" aria-label="Status">
                <option value="">Any status</option>
                <?php foreach ($statuses as $s): ?>
                    <option value="<?= htmlspecialchars($s) ?>" <?= $s === $status ? 'selected' : '' ?>><?= htmlspecialchars(ucfirst($s)) ?></option>
                <?php endforeach; ?>
            </select>
            <button type="submit" class="button button-primary">Filter</button>
        </form>

        <?php if ($error !== null): ?>
            <p class="form-error" role="alert"><?= htmlspecialchars($error) ?></p>
        <?php elseif (!$users): ?>
            <p class="empty-state">No users match.</p>
        <?php else: ?>
            <div class="admin-table-wrap">
                <table class="admin-table">
                    <thead>
                        <tr><th>Username</th><th>Email</th><th>Year</th><th>Type</th>
                            <th>Joined</th><th>Last login</th><th>Status</th></tr>
                    </thead>
                    <tbody>
                        <?php foreach ($users as $u): ?>
                            <tr>
                                <td><strong><?= htmlspecialchars($u['username']) ?></strong></td>
                                <td><?= htmlspecialchars($u['email']) ?></td>
                                <td><?= htmlspecialchars($u['class_year'] ?? '—') ?></td>
                                <td><?= htmlspecialchars($u['user_type']) ?></td>
                                <td><?= htmlspecialchars(user_date($u['created_at'])) ?></td>
                                <td><?= htmlspecialchars(user_date($u['last_login'], 'never')) ?></td>
                                <td>
                                    <?php if ($u['user_type'] === 'admin' || $u['user_id'] === $me): ?>
                                        <span class="status-<?= htmlspecialchars($u['user_status']) ?>"><?= htmlspecialchars($u['user_status']) ?></span>
                                    <?php else: ?>
                                        <form method="POST" action="<?= htmlspecialchars($listUrl) ?>" class="inline-form">
                                            <input type="hidden" name="form_token" value="<?= htmlspecialchars($token) ?>">
                                            <input type="hidden" name="user_id" value="<?= (int)$u['user_id'] ?>">
                                            <select name="user_status" aria-label="Status for <?= htmlspecialchars($u['username']) ?>">
                                                <?php foreach ($statuses as $s): ?>
                                                    <option value="<?= htmlspecialchars($s) ?>" <?= $s === $u['user_status'] ? 'selected' : '' ?>><?= htmlspecialchars($s) ?></option>
                                                <?php endforeach; ?>
                                            </select>
                                            <button type="submit" class="button button-secondary">Save</button>
                                        </form>
                                    <?php endif; ?>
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
