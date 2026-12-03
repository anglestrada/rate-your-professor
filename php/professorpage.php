<?php
error_reporting(E_ALL);
ini_set('display_errors', 1);
require_once 'config.php';
// chk_user();
$id = filter_input(INPUT_GET, 'id', FILTER_VALIDATE_INT);
if (!$id || $id < 1) {
    http_response_code(400);
    exit("Invalid professor id");
}
try {
    $conn = get_pdo_connection();
    $query = $conn->prepare("SELECT p.first_name, p.last_name, p.title, d.dept_name AS department FROM professor AS p JOIN department AS d ON p.dept_id = d.dept_id WHERE p.prof_id = ?");
    $query->execute([$id]);
    $professor = $query->fetch(PDO::FETCH_ASSOC);
    if (!$professor) {
        http_response_code(404);
        exit("Professor Not Found");
    }

    $ratingQuery = $conn->prepare("SELECT AVG(r.rating) AS average_rating, AVG(r.would_retake) * 100 AS retake_percent, AVG(r.difficulty) AS average_difficulty FROM review AS r JOIN teaching AS t ON r.teaching_id = t.teaching_id JOIN content AS c ON r.review_id = c.content_id WHERE t.prof_id = ? AND c.status = 'visible'");
    $ratingQuery->execute([$id]);
    $ratingStats = $ratingQuery->fetch(PDO::FETCH_ASSOC);

    $gradeQuery = $conn->prepare("SELECT r.grade, COUNT(*) AS grade_count FROM review AS r JOIN teaching AS t ON r.teaching_id = t.teaching_id JOIN content AS c ON r.review_id = c.content_id WHERE t.prof_id = ? AND c.status = 'visible' GROUP BY r.grade ORDER BY r.grade");
    $gradeQuery->execute([$id]);
    $gradeStats = $gradeQuery->fetchAll(PDO::FETCH_ASSOC);

    $courseQuery = $conn->prepare("SELECT c.course_id, c.subject, c.course_number, c.title, d.dept_name, GROUP_CONCAT(DISTINCT CONCAT(tt.season, ' ', tt.term_year) ORDER BY tt.term_year ASC, FIELD(tt.season, 'Spring', 'Summer', 'Fall', 'Winter') SEPARATOR ', ') AS terms FROM teaching AS t JOIN course AS c ON t.course_id = c.course_id JOIN department AS d ON c.dept_id = d.dept_id LEFT JOIN term AS tt ON t.term_id = tt.term_id WHERE t.prof_id = ? GROUP BY c.course_id, c.subject, c.course_number, c.title, d.dept_name ORDER BY c.subject, c.course_number");
    $courseQuery->execute([$id]);
    $courses = $courseQuery->fetchAll(PDO::FETCH_ASSOC);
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
    <title><?= htmlspecialchars($professor['first_name'] . ' ' . $professor['last_name']) ?></title>
    <link rel="stylesheet" href="../styles/style.css">
</head>

<body>
    <?php include 'includes/navbar.php'; ?>
    <main class="page profile-page">
        <div class="breadcrumb"><span><a href="index2.php">Home</a><b>/</b></span><span><?= htmlspecialchars($professor['department']) ?></span><b>/</b><span><?= htmlspecialchars($professor['first_name']) ?> <?= htmlspecialchars($professor['last_name']) ?></span></div>

        <section class="profile-header">
            <div class="profile-identity">
                <div class="avatar avatar-large"><?= htmlspecialchars(strtoupper(substr($professor['first_name'], 0, 1) . substr($professor['last_name'], 0, 1))) ?></div>
                <div><span class="section-kicker">Professor</span>
                    <h1><?= htmlspecialchars($professor['first_name']) ?> <?= htmlspecialchars($professor['last_name']) ?></h1>
                    <p><?= htmlspecialchars($professor['title'] ?? '') ?><span>•</span><?= htmlspecialchars($professor['department']) ?></p>
                </div>
            </div>
        </section>

        <?php if ($ratingStats['average_rating'] !== null): ?>
            <section class="stats-grid">
                <div class="stat-card stat-accent"><span class="stat-label">Overall Rating</span><strong><?= number_format($ratingStats['average_rating'], 1) ?> / 5</strong><small>Student rating</small></div>
                <div class="stat-card"><span class="stat-label">Would Retake</span><strong><?= $ratingStats['retake_percent'] !== null ? number_format($ratingStats['retake_percent'], 0) . '%' : 'N/A' ?></strong><small>Would take again</small></div>
                <div class="stat-card"><span class="stat-label">Difficulty</span><strong><?= $ratingStats['average_difficulty'] !== null ? number_format($ratingStats['average_difficulty'], 1) . ' / 5' : 'N/A' ?></strong><small>Average difficulty</small></div>
            </section>
        <?php else: ?><div class="empty-state" style="margin:25px 0 34px;">No reviews yet.</div><?php endif; ?>

        <div class="profile-columns">
            <div class="profile-main">
                <section class="content-card">
                    <div class="content-heading">
                        <div>
                            <h2>Courses Taught</h2>
                            <p>Courses and terms associated with this professor.</p>
                        </div>
                    </div>
                    <?php if (empty($courses)): ?><div class="empty-state">No teaching history available.</div><?php else: ?>
                        <div class="compact-courses">
                            <?php foreach ($courses as $course): ?>
                                <a class="course-card" href="courses2.php?id=<?= urlencode($course['course_id']) ?>" style="border:0;border-bottom:1px solid var(--line);border-radius:0;padding-left:2px;padding-right:2px;box-shadow:none;">
                                    <span class="course-copy"><strong><?= htmlspecialchars($course['subject']) ?> <?= htmlspecialchars($course['course_number']) ?></strong><span><?= htmlspecialchars($course['title']) ?></span><small><?= htmlspecialchars($course['dept_name']) ?></small></span><span class="muted"><?= htmlspecialchars($course['terms'] ?? 'TBA') ?> ›</span>
                                </a>
                            <?php endforeach; ?>
                        </div><?php endif; ?>
                </section>
            </div>

            <aside class="profile-side">
                <section class="content-card">
                    <div class="content-heading">
                        <div>
                            <h2>Grade Distribution</h2>
                            <p>Grades reported in visible reviews.</p>
                        </div>
                    </div>
                    <?php if (empty($gradeStats)): ?><div class="empty-state">No grade information available.</div><?php else: ?>
                        <div class="grade-chart">
                            <?php foreach ($gradeStats as $grade): if ($grade['grade'] !== null && $grade['grade'] !== ''): ?>
                                    <div class="grade-row"><strong><?= htmlspecialchars($grade['grade']) ?></strong>
                                        <div class="grade-track">
                                            <div style="width:100%"></div>
                                        </div><span><?= htmlspecialchars($grade['grade_count']) ?></span>
                                    </div>
                            <?php endif;
                                                                                                                    endforeach; ?>
                        </div>
                        <div class="chart-note"><span></span>Counts are based on submitted reviews.</div>
                    <?php endif; ?>
                </section>
            </aside>
        </div>
    </main>
    <?php include 'includes/footer.php'; ?>
</body>

</html>