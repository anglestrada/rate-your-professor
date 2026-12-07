<?php
// Tabs at the top of every admin page
$adminPage = basename($_SERVER['PHP_SELF']);
$adminTabs = [
    'admin.php' => 'Dashboard',
    'admin_requests.php' => 'Requests',
    'admin_reports.php' => 'Moderation Queue',
    'admin_users.php' => 'Users',
];
if ($adminPage === 'admin_approve.php') {
    $adminPage = 'admin_requests.php';
}
?>
<nav class="admin-tabs" aria-label="Admin">
    <?php foreach ($adminTabs as $file => $label): ?>
        <a href="<?= $file ?>" class="<?= $adminPage === $file ? 'active' : '' ?>"
           <?= $adminPage === $file ? 'aria-current="page"' : '' ?>><?= $label ?></a>
    <?php endforeach; ?>
</nav>
