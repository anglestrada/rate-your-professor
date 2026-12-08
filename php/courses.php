<?php
require_once 'config.php';
require_once 'includes/flask.php';

// Who is visiting (null if not logged in), checked with Flask's /api/me
$currentUser = chk_user();
$course_id = filter_input(INPUT_GET, 'id', FILTER_VALIDATE_INT) ?? -1;

// Pagination for the course directory
const COURSES_PER_PAGE = 20;
$page = filter_input(INPUT_GET, 'page', FILTER_VALIDATE_INT) ?: 1;
try {
    $dbh = get_pdo_connection();
    if ($course_id != -1) {
        $query = $dbh->prepare("SELECT c.title, c.course_number, c.dept_id, c.course_id, c.subject, d.dept_name, p.first_name, p.last_name, p.prof_id, t.teaching_id, t.term_id, GROUP_CONCAT(DISTINCT CONCAT(tt.season, ' ', tt.term_year, ' ', t.modality) ORDER BY tt.term_year ASC, FIELD(tt.season, 'Spring', 'Summer', 'Fall', 'Winter') SEPARATOR ', ') AS terms FROM course AS c JOIN department AS d ON c.dept_id = d.dept_id LEFT JOIN teaching AS t ON c.course_id = t.course_id LEFT JOIN professor AS p ON t.prof_id = p.prof_id LEFT JOIN term AS tt ON t.term_id = tt.term_id WHERE c.course_id = ? GROUP BY c.course_id, c.title, c.course_number, c.dept_id, c.subject, d.dept_name, p.prof_id, p.first_name, p.last_name ORDER BY p.last_name ASC");
        $query->execute([$course_id]);
        $courses = $query->fetchAll(PDO::FETCH_ASSOC);
        if (empty($courses)) {
            show_message_page(404, 'Course not found', "That course isn't on the site.");
        }
    } else {
        /*
         * Course directory, one page at a time: courses.php?page=N
         * LIMIT is how many to show, OFFSET how many to skip first.
         */
        $countQuery = $dbh->prepare("SELECT COUNT(*) FROM course");
        $countQuery->execute();
        $totalCourses = (int)$countQuery->fetchColumn();
        $totalPages = max(1, (int)ceil($totalCourses / COURSES_PER_PAGE));

        // Out-of-range pages show the nearest real page
        $page = min(max(1, $page), $totalPages);
        $offset = ($page - 1) * COURSES_PER_PAGE;

        $query = $dbh->prepare("SELECT c.title, c.course_number, c.dept_id, c.course_id, c.subject, d.dept_name FROM course AS c JOIN department AS d ON c.dept_id = d.dept_id ORDER BY c.course_number ASC, c.subject ASC, c.course_id ASC LIMIT ? OFFSET ?");
        // Bound as integers: as text, MariaDB would reject LIMIT '20'
        $query->bindValue(1, COURSES_PER_PAGE, PDO::PARAM_INT);
        $query->bindValue(2, $offset, PDO::PARAM_INT);
        $query->execute();
        $courses = $query->fetchAll(PDO::FETCH_ASSOC);
    }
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
    <title><?= $course_id != -1 ? 'Course Details' : 'All Courses' ?></title>
    <link rel="stylesheet" href="<?= htmlspecialchars(stylesheet_url()) ?>">
</head>

<body>
    <?php include 'includes/navbar.php'; ?>
    <main class="page">
        <?php if ($course_id != -1): $course = $courses[0]; ?>
            <div class="breadcrumb"><span><a href="index.php">Home</a><b>/</b></span><span><a href="courses.php">Courses</a><b>/</b></span><span><?= htmlspecialchars($course['subject']) ?> <?= htmlspecialchars($course['course_number']) ?></span></div>
            <section class="course-header">
                <div class="course-icon big">▤</div>
                <div><span class="section-kicker"><?= htmlspecialchars($course['dept_name']) ?></span>
                    <h1><?= htmlspecialchars($course['subject']) ?> <?= htmlspecialchars($course['course_number']) ?></h1>
                    <h2><?= htmlspecialchars($course['title']) ?></h2>
                </div>
            </section>
            <div class="content-heading">
                <div>
                    <h2>Professors Who Teach This Course</h2>
                    <p>Teaching history and available terms.</p>
                </div>
            </div>
            <div class="course-detail-list">
                <?php foreach ($courses as $course): ?>
                    <article class="course-professor-card">
                        <div>
                            <?php if ($course['prof_id'] !== null): ?>
                                <h3><a class="card-title" href="professorpage.php?id=<?= urlencode($course['prof_id']) ?>"><?= htmlspecialchars($course['first_name']) ?> <?= htmlspecialchars($course['last_name']) ?></a></h3>
                            <?php else: ?><h3>TBA</h3><?php endif; ?>
                            <p>Department: <?= htmlspecialchars($course['dept_name']) ?></p>
                            <p>Terms: <?= htmlspecialchars($course['terms'] ?? 'TBA') ?></p>
                        </div>
                        <?php if ($course['prof_id'] !== null): ?><a class="button button-secondary" href="professorpage.php?id=<?= urlencode($course['prof_id']) ?>">View Professor</a><?php endif; ?>
                    </article>
                <?php endforeach; ?>
            </div>
        <?php else: ?>
            <div class="directory-head">
                <div><span class="section-kicker">Course Directory</span>
                    <h1>Courses</h1>
                    <p>Browse courses offered at CSUB.</p>
                </div>
            </div>
            <div class="course-grid directory">
                <?php foreach ($courses as $course): ?>
                    <a class="course-card" href="courses.php?id=<?= urlencode($course['course_id']) ?>"><span class="course-icon">▤</span><span class="course-copy"><strong><?= htmlspecialchars($course['subject']) ?> <?= htmlspecialchars($course['course_number']) ?></strong><span><?= htmlspecialchars($course['title']) ?></span><small><?= htmlspecialchars($course['dept_name']) ?></small></span><span>›</span></a>
                <?php endforeach; ?>
            </div>

            <?php if ($totalPages > 1): ?>
                <?php
                // Page numbers near the current page, plus the first and last
                $pageNumbers = array_unique(array_merge(
                    [1],
                    range(max(1, $page - 2), min($totalPages, $page + 2)),
                    [$totalPages]
                ));
                ?>
                <nav class="pagination" aria-label="Course pages">
                    <p class="pagination-summary">
                        Showing <?= $offset + 1 ?>–<?= $offset + count($courses) ?> of <?= $totalCourses ?> courses
                    </p>
                    <div class="pagination-links">
                        <?php if ($page > 1): ?>
                            <a class="page-link" href="courses.php?page=<?= $page - 1 ?>" rel="prev">‹ Previous</a>
                        <?php else: ?>
                            <span class="page-link is-disabled">‹ Previous</span>
                        <?php endif; ?>

                        <?php $previous = 0; ?>
                        <?php foreach ($pageNumbers as $number): ?>
                            <?php if ($number > $previous + 1): ?>
                                <span class="page-gap">…</span>
                            <?php endif; ?>
                            <?php if ($number === $page): ?>
                                <span class="page-link is-current" aria-current="page"><?= $number ?></span>
                            <?php else: ?>
                                <a class="page-link" href="courses.php?page=<?= $number ?>"><?= $number ?></a>
                            <?php endif; ?>
                            <?php $previous = $number; ?>
                        <?php endforeach; ?>

                        <?php if ($page < $totalPages): ?>
                            <a class="page-link" href="courses.php?page=<?= $page + 1 ?>" rel="next">Next ›</a>
                        <?php else: ?>
                            <span class="page-link is-disabled">Next ›</span>
                        <?php endif; ?>
                    </div>
                </nav>
            <?php endif; ?>
        <?php endif; ?>
    </main>
    <?php include 'includes/footer.php'; ?>
</body>

</html>