<?php
$currentPage = basename($_SERVER['PHP_SELF']);
$isHome = $currentPage === 'index.php';
?>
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
            <div class="mobile-auth">
                <a href="app.php/login">Log In</a>
                <a class="button button-primary" href="app.php/register">Sign Up</a>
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
            <a class="login-link" href="app.php/login">Log In</a>
            <a class="button button-primary" href="app.php/register">Sign Up</a>
        </div>

        <label class="nav-toggle-label" for="nav-toggle" aria-label="Toggle navigation">
            <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M4 7h16M4 12h16M4 17h16"></path>
            </svg>
        </label>
    </div>
</header>