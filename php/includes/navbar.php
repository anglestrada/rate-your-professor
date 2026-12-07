<?php
<<<<<<< HEAD
$currentPage = basename($_SERVER['PHP_SELF']);
$isHome = $currentPage === 'index.php';
?>
=======
require_once __DIR__ . '/flask.php';

$currentPage = basename($_SERVER['PHP_SELF']);
$isHome = $currentPage === 'index.php';
$navUser = current_user();
$navReturnTo = in_array($currentPage, ['login.php', 'register.php'], true)
    ? 'index.php' : this_page();
?>
<?php ob_start(); // the same account links are shown in the mobile and desktop menus ?>
<?php if ($navUser): ?>
    <span class="nav-user">Hi, <?= htmlspecialchars($navUser['username']) ?></span>
    <a class="login-link" href="account.php">My Account</a>
    <?php if ($navUser['user_type'] === 'admin'): ?>
        <a class="login-link" href="app.php/admin">Admin</a>
    <?php endif; ?>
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
>>>>>>> local-updated
<header class="navbar">
    <div class="nav-inner">
        <a class="brand" href="index.php" aria-label="CSUB Rate home">
            <span class="brand-mark">R</span>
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
<<<<<<< HEAD
            <div class="mobile-auth">
                <a href="app.php/login">Log In</a>
                <a class="button button-primary" href="app.php/register">Sign Up</a>
=======
            <a class="<?= $currentPage === 'request_professor.php' ? 'active' : '' ?>" href="request_professor.php">Request a Professor</a>
            <div class="mobile-auth">
                <?= $navAccountLinks ?>
>>>>>>> local-updated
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
<<<<<<< HEAD
            <a class="login-link" href="app.php/login">Log In</a>
            <a class="button button-primary" href="app.php/register">Sign Up</a>
=======
            <?= $navAccountLinks ?>
>>>>>>> local-updated
        </div>

        <label class="nav-toggle-label" for="nav-toggle" aria-label="Toggle navigation">
            <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M4 7h16M4 12h16M4 17h16"></path>
            </svg>
        </label>
    </div>
<<<<<<< HEAD
</header>
=======
</header>
>>>>>>> local-updated
