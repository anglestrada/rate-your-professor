<?php
// Moderation queue. Replaces Flask's /admin/reports. Flask lists the open
// reports and applies each action in one transaction.
require_once 'config.php';
require_once 'includes/flask.php';

// Who is visiting, checked with Flask's /api/me. require_login() and
// require_admin() reuse this answer instead of asking Flask again.
$moderatedPage = filter_input(INPUT_GET, 'moderated_page', FILTER_VALIDATE_INT,
    ['options' => ['min_range' => 1]]) ?: 1;
$moderatedPageUrl = 'admin_reports.php?moderated_page=' . $moderatedPage;
$restorePageUrl = $moderatedPageUrl . '#moderated';

$currentUser = chk_user();
require_admin($moderatedPageUrl);

if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    $reportId = filter_input(INPUT_POST, 'report_id', FILTER_VALIDATE_INT);
    $restoreId = filter_input(INPUT_POST, 'restore_id', FILTER_VALIDATE_INT);
    if (!form_token_valid()) {
        flash_message('Your form expired. Please try again.', 'error');
    } elseif ($restoreId && $restoreId > 0) {
        $result = flask_api('POST', '/admin/content/' . $restoreId . '/restore', []);
        if (flask_needs_login($result)) {
            header('Location: login.php?next=' . urlencode($moderatedPageUrl), true, 303);
            exit;
        }
        if ($result['status'] === 200) {
            flash_message($result['data']['message'] ?? 'Saved.');
        } else {
            flash_message(api_errors($result)[0], 'error');
        }
    } elseif (!$reportId || $reportId < 1) {
        flash_message("That report doesn't exist.", 'error');
    } else {
        $result = flask_api('POST', '/admin/reports/' . $reportId . '/resolve', [
            'action' => (string)($_POST['action'] ?? ''),
        ]);
        if (flask_needs_login($result)) {
            header('Location: login.php?next=' . urlencode($moderatedPageUrl), true, 303);
            exit;
        }
        if ($result['status'] === 200) {
            flash_message($result['data']['message'] ?? 'Saved.');
        } else {
            flash_message(api_errors($result)[0], 'error');
        }
    }
    header('Location: ' . ($restoreId ? $restorePageUrl : 'admin_reports.php'), true, 303);
    exit;
}

$result = flask_api('GET', '/admin/reports?moderated_page=' . $moderatedPage);
if (flask_needs_login($result)) {
    header('Location: login.php?next=' . urlencode($moderatedPageUrl), true, 303);
    exit;
}
$reports = $result['data']['reports'] ?? [];
$moderated = $result['data']['moderated'] ?? [];
$pagination = $result['data']['moderated_pagination'] ?? ['page' => 1, 'pages' => 1, 'total' => count($moderated)];
$moderatedPage = (int)$pagination['page'];
$restorePageUrl = 'admin_reports.php?moderated_page=' . $moderatedPage . '#moderated';
$reasons = $result['data']['reasons'] ?? [];
$error = $result['status'] === 200 ? null : api_errors($result)[0];
$flash = take_flash_messages();
$token = form_token();

function admin_datetime(?string $iso): string
{
    $time = $iso ? strtotime($iso) : false;
    return $time ? date('M d, Y g:i A', $time) : '';
}
?>
<!DOCTYPE html>
<html lang="en">

<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Moderation Queue | CSUB Rate Your Professor</title>
    <link rel="stylesheet" href="<?= htmlspecialchars(stylesheet_url()) ?>">
</head>

<body>
    <?php include 'includes/navbar.php'; ?>
    <main class="page admin-page">
        <div class="directory-head">
            <div><span class="section-kicker">Admin</span>
                <h1>Moderation Queue</h1>
                <p>Unresolved reports, oldest first. Hidden and removed posts are listed below and can be restored.</p>
            </div>
        </div>
        <?= flash_html($flash) ?>

        <?php if ($error !== null): ?>
            <p class="form-error" role="alert"><?= htmlspecialchars($error) ?></p>
        <?php elseif (!$reports): ?>
            <p class="empty-state">No unresolved reports.</p>
        <?php else: ?>
            <div class="admin-list">
                <?php foreach ($reports as $report): ?>
                    <?php
                    $kind = $report['parent_comment_id'] ? 'Reply' : ucfirst($report['content_type']);
                    ?>
                    <article class="content-card admin-item" id="report-<?= (int)$report['report_id'] ?>">
                        <div class="admin-item-grid">
                            <div>
                                <h2>Report #<?= (int)$report['report_id'] ?></h2>
                                <p class="muted">Reported by <strong><?= htmlspecialchars($report['reporter']) ?></strong>
                                    on <?= htmlspecialchars(admin_datetime($report['created_at'])) ?></p>
                                <p><strong>Reason:</strong> <?= htmlspecialchars($reasons[$report['reason']] ?? $report['reason']) ?></p>
                                <p><strong>Summary:</strong> <?= htmlspecialchars($report['summary'] ?? 'Not provided') ?></p>
                            </div>
                            <div>
                                <p><strong><?= htmlspecialchars($kind) ?> #<?= (int)$report['content_id'] ?></strong>
                                    by <?= htmlspecialchars($report['author']) ?>
                                    · <span class="status-<?= htmlspecialchars($report['status']) ?>"><?= htmlspecialchars($report['status']) ?></span></p>
                                <blockquote class="quoted-content"><?= nl2br(htmlspecialchars($report['body'])) ?></blockquote>
                                <?php if ($report['content_type'] === 'review' && $report['status'] === 'visible'): ?>
                                    <p><a href="review.php?id=<?= (int)$report['content_id'] ?>">Open the review</a></p>
                                <?php endif; ?>
                            </div>
                        </div>
                        <form method="POST" action="admin_reports.php" class="admin-actions">
                            <input type="hidden" name="form_token" value="<?= htmlspecialchars($token) ?>">
                            <input type="hidden" name="report_id" value="<?= (int)$report['report_id'] ?>">
                            <button type="submit" name="action" value="hide" class="button button-secondary">Hide and Resolve Reports</button>
                            <button type="submit" name="action" value="remove" class="button button-danger">Remove and Resolve Reports</button>
                            <button type="submit" name="action" value="resolve" class="button button-ghost">Resolve This Report Only</button>
                        </form>
                    </article>
                <?php endforeach; ?>
            </div>
        <?php endif; ?>

        <?php if ($error === null): ?>
            <section class="report-section" id="moderated">
                <h2>Hidden and removed posts (<?= (int)$pagination['total'] ?>)</h2>
                <?php if ($moderated): ?>
                <div class="admin-list">
                    <?php foreach ($moderated as $post): ?>
                        <?php $kind = $post['parent_comment_id'] ? 'Reply' : ucfirst($post['content_type']); ?>
                        <article class="content-card admin-item">
                            <p><strong><?= htmlspecialchars($kind) ?> #<?= (int)$post['content_id'] ?></strong>
                                by <?= htmlspecialchars($post['author']) ?>
                                · <span class="status-<?= htmlspecialchars($post['status']) ?>"><?= htmlspecialchars($post['status']) ?></span>
                                · posted <?= htmlspecialchars(admin_datetime($post['created_at'])) ?></p>
                            <blockquote class="quoted-content"><?= nl2br(htmlspecialchars($post['body'])) ?></blockquote>
                            <form method="POST" action="<?= htmlspecialchars($restorePageUrl) ?>" class="admin-actions">
                                <input type="hidden" name="form_token" value="<?= htmlspecialchars($token) ?>">
                                <input type="hidden" name="restore_id" value="<?= (int)$post['content_id'] ?>">
                                <button type="submit" class="button button-secondary">Restore</button>
                            </form>
                        </article>
                    <?php endforeach; ?>
                </div>
                <?php else: ?>
                    <p class="empty-state">No hidden or removed posts.</p>
                <?php endif; ?>
                <?php if ($pagination['pages'] > 1): ?>
                    <nav class="pagination" aria-label="Hidden and removed posts pages">
                        <p class="pagination-summary">Page <?= $moderatedPage ?> of <?= (int)$pagination['pages'] ?></p>
                        <div class="pagination-links">
                            <?php if ($moderatedPage > 1): ?>
                                <a class="page-link" rel="prev" href="admin_reports.php?moderated_page=<?= $moderatedPage - 1 ?>#moderated">Previous</a>
                            <?php endif; ?>
                            <?php if ($moderatedPage < $pagination['pages']): ?>
                                <a class="page-link" rel="next" href="admin_reports.php?moderated_page=<?= $moderatedPage + 1 ?>#moderated">Next</a>
                            <?php endif; ?>
                        </div>
                    </nav>
                <?php endif; ?>
            </section>
        <?php endif; ?>
    </main>
    <?php include 'includes/footer.php'; ?>
</body>

</html>
