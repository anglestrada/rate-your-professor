<?php
require_once __DIR__ . '/flask.php';

$currentPage = basename($_SERVER['PHP_SELF']);
$isHome = $currentPage === 'index.php';
$navUser = chk_user();
$navIsAdmin = $navUser !== null && $navUser['user_type'] === 'admin';
$navReturnTo = in_array($currentPage, ['login.php', 'register.php'], true)
    ? 'index.php' : this_page();
?>
<?php ob_start(); // the same account links are shown in the mobile and desktop menus 
?>
<?php if ($navUser): ?>
    <span class="nav-user">Hi, <?= htmlspecialchars($navUser['username']) ?></span>
    <a class="login-link" href="account.php">My Account</a>
    <form class="nav-logout" method="POST" action="logout.php">
        <input type="hidden" name="login_token" value="<?= htmlspecialchars(login_token()) ?>">
        <input type="hidden" name="next" value="<?= htmlspecialchars($navReturnTo) ?>">
        <button type="submit" class="button button-secondary">Log Out</button>
    </form>
<?php else: ?>
    <a class="login-link" href="login.php?next=<?= urlencode($navReturnTo) ?>">Log In</a>
    <a class="button button-primary" href="register.php">Sign Up</a>
<?php endif; ?>
<?php $navAccountLinks = ob_get_clean(); ?>
<header class="navbar<?= $navIsAdmin ? ' has-admin-bar' : '' ?>">
    <div class="nav-inner">
        <a class="brand" href="index.php" aria-label="CSUB Rate home">
            <img class="brand-logo" src="images/roadrunner.png" alt="">
            <span class="brand-copy"><strong>CSUB Rate</strong><small>Your Professor</small></span>
        </a>

        <input class="nav-toggle" type="checkbox" id="nav-toggle" aria-hidden="true">

        <nav class="nav-links" aria-label="Primary navigation">
            <a class="<?= $isHome ? 'active' : '' ?>" href="index.php">Home</a>
            <a class="<? //= $currentPage === 'professorpage.php' ? 'active' : '' 
                        ?>" href="professorpage.php">Professors</a>
            <a class="<?= $currentPage === 'courses.php' ? 'active' : '' ?>" href="courses.php">Courses</a>
            <a class="<? //= $currentPage === 'department.php' ? 'active' : '' 
                        ?>" href="department.php">Departments</a>
            <a class="<?= $currentPage === 'request_professor.php' ? 'active' : '' ?>" href="request_professor.php">Request a Professor</a>
            <div class="mobile-auth">
                <?= $navAccountLinks ?>
            </div>
        </nav>

        <?php if (!$isHome): ?>
            <div class="nav-search">
                <form class="search-box search-box-compact" action="index.php" method="GET" role="search">
                    <span class="search-icon" aria-hidden="true">
                        <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                            <circle cx="11" cy="11" r="7"></circle>
                            <path d="m20 20-4-4"></path>
                        </svg>
                    </span>
                    <input type="search" name="search" aria-label="Search professors or courses" placeholder="Search professors or courses">
                    <button type="submit" class="button button-primary search-button" aria-label="Submit search">Search</button>
                </form>
            </div>
        <?php endif; ?>

        <div class="desktop-auth">
            <?= $navAccountLinks ?>
        </div>

        <label class="nav-toggle-label" for="nav-toggle" aria-label="Toggle navigation">
            <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M4 7h16M4 12h16M4 17h16"></path>
            </svg>
        </label>
    </div>

    <?php if ($navIsAdmin): ?>
        <?php
        // Admin menu, only for admins. Flask checks the role again on every
        // admin request, so hiding these links isn't the only protection.
        $adminTabs = [
            'admin.php' => 'Dashboard',
            'admin_requests.php' => 'Requests',
            'admin_reports.php' => 'Moderation Queue',
            'admin_users.php' => 'Users',
            'admin_statistics.php' => 'Site Report',
            'admin_activity.php' => 'Activity Log',
        ];
        $adminCurrent = $currentPage === 'admin_approve.php' ? 'admin_requests.php' : $currentPage;
        ?>
        <nav class="admin-bar" aria-label="Admin">
            <div class="admin-bar-inner">
                <span class="admin-bar-label">Admin</span>
                <?php foreach ($adminTabs as $file => $label): ?>
                    <a href="<?= $file ?>" class="<?= $adminCurrent === $file ? 'active' : '' ?>"
                        <?= $adminCurrent === $file ? 'aria-current="page"' : '' ?>><?= $label ?></a>
                <?php endforeach; ?>
            </div>
        </nav>
    <?php endif; ?>
</header>