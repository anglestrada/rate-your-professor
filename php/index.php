<?php
require_once 'config.php';
require_once 'includes/flask.php';

// Who is visiting (null if not logged in), checked with Flask's /api/me
$currentUser = chk_user();
$leaderboardDept = isset($_GET['leaderboard_dept'])
    && $_GET['leaderboard_dept'] !== ''
    ? filter_input(INPUT_GET, 'leaderboard_dept', FILTER_VALIDATE_INT)
    : null;

if (
    $leaderboardDept === false ||
    ($leaderboardDept !== null && $leaderboardDept < 1)
) {
    http_response_code(400);
    exit('Invalid department ID');
}
try {
    $dbh = get_pdo_connection();
    $search = trim($_GET['search'] ?? '');
    $professors = [];
    $courses = [];
    if ($search !== '') {
        $profQuery = $dbh->prepare("SELECT p.prof_id, p.first_name, p.last_name, p.title, d.dept_name FROM professor AS p JOIN department AS d ON p.dept_id = d.dept_id WHERE p.first_name LIKE ? OR p.last_name LIKE ? OR CONCAT(p.first_name, ' ', p.last_name) LIKE ? ORDER BY p.last_name, p.first_name");
        $searchParam = '%' . $search . '%';
        $profQuery->execute([$searchParam, $searchParam, $searchParam]);
        $professors = $profQuery->fetchAll(PDO::FETCH_ASSOC);

        $courseQuery = $dbh->prepare("SELECT c.course_id, c.subject, c.course_number, c.title, d.dept_name FROM course AS c JOIN department AS d ON c.dept_id = d.dept_id WHERE c.subject LIKE ? OR CAST(c.course_number AS CHAR) LIKE ? OR CONCAT(c.subject, ' ', c.course_number) LIKE ? OR CONCAT(c.subject, c.course_number) LIKE ? ORDER BY c.subject, c.course_number");
        $courseQuery->execute([$searchParam, $searchParam, $searchParam, $searchParam]);
        $courses = $courseQuery->fetchAll(PDO::FETCH_ASSOC);
    }
    $deptQuery = $dbh->query("SELECT dept_id, dept_name FROM department ORDER BY dept_name ASC");
    $departments = $deptQuery->fetchAll(PDO::FETCH_ASSOC);

    $leaderboardSql = "
    SELECT p.prof_id, p.first_name, p.last_name,
           d.dept_name, s.score, s.review_count
    FROM v_professor_score AS s
    JOIN professor AS p ON s.prof_id = p.prof_id
    JOIN department AS d ON p.dept_id = d.dept_id
    WHERE s.score IS NOT NULL
";

    $leaderboardParams = [];

    if ($leaderboardDept !== null) {
        $leaderboardSql .= " AND p.dept_id = ?";
        $leaderboardParams[] = $leaderboardDept;
    }

    $leaderboardSql .= "
        ORDER BY s.score DESC, s.review_count DESC,
                p.last_name, p.first_name, p.prof_id
    ";

    $leaderboardQuery = $dbh->prepare($leaderboardSql);
    $leaderboardQuery->execute($leaderboardParams);
    $leaderboard = $leaderboardQuery->fetchAll(PDO::FETCH_ASSOC);

} catch (PDOException $e) {
    error_log($e->getMessage());
    http_response_code(500);
    exit("Database error");
}
?>
<!DOCTYPE html>
<html lang="en">

<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>CSUB Rate Your Professor</title>
    <link rel="stylesheet" href="<?= htmlspecialchars(stylesheet_url()) ?>">
</head>

<body>
    <?php include 'includes/navbar.php'; ?>
    <main>
        <?php if ($search === ''): ?>
            <section class="hero">
                <div class="hero-grid">
                    <div class="hero-content">
                        <div class="eyebrow"><span>CSUB</span> Student Reviews</div>
                        <h1>Find your next <em>professor</em> at CSUB.</h1>
                        <!-- <p>Search professors and courses using feedback from California State University, Bakersfield students.</p> -->
                        <form method="GET" action="index.php" class="search-box" role="search">
                            <span class="search-icon" aria-hidden="true">
                                <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                    <circle cx="11" cy="11" r="7"></circle>
                                    <path d="m20 20-4-4"></path>
                                </svg>
                            </span>
                            <input type="search" name="search" placeholder="Professor name or CMPS 2010" aria-label="Search professor or course" required>
                            <button class="button button-primary search-button" type="submit">Search</button>
                        </form>
                        <div class="quick-links"><span>Try:</span><button type="button">Jay Manibo</button><span>or</span><button type="button">CMPS 2010</button></div>
                    </div>
                    <div class="hero-art" aria-hidden="true">
                        <div class="sun"></div> <!-- <div class="campus-card"><div class="campus-stars"><span>★★★★★</span><strong>4.8</strong></div><p>Built for Roadrunners.</p><small>Find your next professor.</small></div> -->
                        <div class="arch"><span></span><span></span><span></span></div>
                        <div class="tree tree-one"></div>
                        <div class="tree tree-two"></div>
                    </div>
                </div>
            </section>
        <?php else: ?>
            <section class="page">
                <div class="results-head">
                    <div><span class="section-kicker">Search</span>
                        <h1>Results for “<?= htmlspecialchars($search) ?>”</h1>
                        <p>Professors and courses matching your search.</p>
                    </div>
                    <form method="GET" action="index.php" class="results-search search-box">
                        <span class="search-icon" aria-hidden="true">⌕</span>
                        <input type="search" name="search" value="<?= htmlspecialchars($search) ?>" required>
                        <button class="button button-primary search-button" type="submit">Search</button>
                    </form>
                </div>

                <section class="result-section" id="browse-professors">
                    <div class="result-title">
                        <h2>Professors</h2><span><?= count($professors) ?></span>
                    </div>
                    <?php if (empty($professors)): ?><div class="empty-state">No professors found.</div><?php else: ?>
                        <div class="professor-list">
                            <?php foreach ($professors as $professor): ?>
                                <article class="professor-card">
                                    <div class="avatar"><?= htmlspecialchars(strtoupper(substr($professor['first_name'], 0, 1) . substr($professor['last_name'], 0, 1))) ?></div>
                                    <div class="professor-info">
                                        <a class="card-title" href="professorpage.php?id=<?= urlencode($professor['prof_id']) ?>"><?= htmlspecialchars($professor['first_name']) ?> <?= htmlspecialchars($professor['last_name']) ?></a>
                                        <p><?= htmlspecialchars($professor['title'] ?? '') ?></p>
                                        <p class="muted"><?= htmlspecialchars($professor['dept_name']) ?></p>
                                    </div>
                                    <a class="button button-secondary" href="professorpage.php?id=<?= urlencode($professor['prof_id']) ?>">View Professor</a>
                                </article>
                            <?php endforeach; ?>
                        </div><?php endif; ?>
                </section>

                <section class="result-section">
                    <div class="result-title">
                        <h2>Courses</h2><span><?= count($courses) ?></span>
                    </div>
                    <?php if (empty($courses)): ?><div class="empty-state">No courses found.</div><?php else: ?>
                        <div class="course-grid">
                            <?php foreach ($courses as $course): ?>
                                <a class="course-card" href="courses.php?id=<?= urlencode($course['course_id']) ?>">
                                    <span class="course-icon">▤</span><span class="course-copy"><strong><?= htmlspecialchars($course['subject']) ?> <?= htmlspecialchars($course['course_number']) ?></strong><span><?= htmlspecialchars($course['title']) ?></span><small><?= htmlspecialchars($course['dept_name']) ?></small></span><span>›</span>
                                </a>
                            <?php endforeach; ?>
                        </div><?php endif; ?>
                </section>
            </section>
        <?php endif; ?>

        <section class="section" id="departments">
            <div class="section-heading">
                <div><span class="section-kicker">Explore CSUB</span>
                    <h2>Browse Departments</h2>
                    <p>Find professors by academic department.</p>
                </div>
            </div>
            <div class="department-grid">
                <?php foreach ($departments as $department): ?>
                    <a class="department-card" href="department.php?id=<?= urlencode($department['dept_id']) ?>">
                        <span class="dept-code"><?= htmlspecialchars(strtoupper(substr($department['dept_name'], 0, 3))) ?></span><span><strong><?= htmlspecialchars($department['dept_name']) ?></strong><small>View professors</small></span><span>›</span>
                    </a>
                <?php endforeach; ?>
            </div>
        </section>
        <section class="section" id="leaderboard">
            <div class="section-heading">
                <div>
                    <span class="section-kicker">Student Ratings</span>
                    <h2>Professor Leaderboard</h2>
                    <p>Explore top-scoring professors across CSUB or within a department.</p>
                </div>
            </div>

            <form action="index.php#leaderboard"
                method="get"
                class="leaderboard-filter">

                <?php if ($search !== ''): ?>
                    <input type="hidden"
                        name="search"
                        value="<?= htmlspecialchars($search) ?>">
                <?php endif; ?>

                <label for="leaderboard-department">Department:</label>

                <select name="leaderboard_dept" id="leaderboard-department">
                    <option value="">All departments</option>

                    <?php foreach ($departments as $department): ?>
                        <option
                            value="<?= (int)$department['dept_id'] ?>"
                            <?= $leaderboardDept === (int)$department['dept_id']
                                ? 'selected' : '' ?>
                        >
                            <?= htmlspecialchars($department['dept_name']) ?>
                        </option>
                    <?php endforeach; ?>
                </select>

                <button type="submit" class="button button-primary">
                    Show Ranking
                </button>
            </form>

            <?php if (empty($leaderboard)): ?>
                <p class="empty-state">
                    No scored professors found for this selection.
                </p>
            <?php else: ?>
                <div class="leaderboard-scroll">
                    <table>
                        <caption>
                            <?= $leaderboardDept === null
                                ? 'Overall ranking'
                                : 'Ranking within the selected department' ?>
                        </caption>

                        <thead>
                            <tr>
                                <th scope="col">Position</th>
                                <th scope="col">Professor</th>
                                <th scope="col">Department</th>
                                <th scope="col">Score</th>
                                <th scope="col">Reviews</th>
                            </tr>
                        </thead>

                        <tbody>
                            <?php foreach ($leaderboard as $position => $entry): ?>
                                <tr>
                                    <td><?= $position + 1 ?></td>

                                    <td>
                                        <a class="card-title"
                                        href="professorpage.php?id=<?= (int)$entry['prof_id'] ?>">
                                            <?= htmlspecialchars(
                                                $entry['first_name'] . ' ' .
                                                $entry['last_name']
                                            ) ?>
                                        </a>
                                    </td>

                                    <td>
                                        <?= htmlspecialchars($entry['dept_name']) ?>
                                    </td>

                                    <td class="leaderboard-score">
                                        <?= number_format((float)$entry['score'], 3) ?>
                                    </td>

                                    <td><?= (int)$entry['review_count'] ?></td>
                                </tr>
                            <?php endforeach; ?>
                        </tbody>
                    </table>
                </div>
            <?php endif; ?>
        </section>
        <!--
<section class="roadrunner">
  <div class="road-icon">R</div><div><span class="section-kicker">Built for Roadrunners</span><h2>Make your next class choice with confidence.</h2><p>Explore CSUB professors, courses, ratings, and teaching history in one place.</p></div>
</section>
-->
    </main>
    <?php include 'includes/footer.php'; ?>
</body>

</html>