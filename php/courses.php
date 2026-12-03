<?php
require_once 'config.php';
//chk_user();
$course_id = filter_input(INPUT_GET, 'id', FILTER_VALIDATE_INT) ?? -1;
try {
    $dbh = get_pdo_connection();
    if ($course_id != -1) {
        $query = $dbh->prepare("SELECT c.title, c.course_number, c.dept_id, c.course_id, c.subject, d.dept_name, p.first_name, p.last_name, p.prof_id, t.teaching_id, t.term_id, GROUP_CONCAT(DISTINCT CONCAT(tt.season, ' ', tt.term_year, ' ', t.modality) ORDER BY tt.term_year ASC, FIELD(tt.season, 'Spring', 'Summer', 'Fall', 'Winter') SEPARATOR ', ') AS terms FROM course AS c JOIN department AS d ON c.dept_id = d.dept_id LEFT JOIN teaching AS t ON c.course_id = t.course_id LEFT JOIN professor AS p ON t.prof_id = p.prof_id LEFT JOIN term AS tt ON t.term_id = tt.term_id WHERE c.course_id = ? GROUP BY c.course_id, c.title, c.course_number, c.dept_id, c.subject, d.dept_name, p.prof_id, p.first_name, p.last_name ORDER BY p.last_name ASC");
        $query->execute([$course_id]);
        $courses = $query->fetchAll(PDO::FETCH_ASSOC);
        if (empty($courses)) {
            http_response_code(404);
            exit("Course not found");
        }
    } else {
        $query = $dbh->prepare("SELECT c.title, c.course_number, c.dept_id, c.course_id, c.subject, d.dept_name FROM course AS c JOIN department AS d ON c.dept_id = d.dept_id ORDER BY c.course_number ASC");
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
    <link rel="stylesheet" href="../styles/style.css">
</head>

<body>
    <?php include 'includes/navbar.php'; ?>
    <main class="page">
        <?php if ($course_id != -1): $course = $courses[0]; ?>
            <div class="breadcrumb"><span><a href="index2.php">Home</a><b>/</b></span><span><a href="courses2.php">Courses</a><b>/</b></span><span><?= htmlspecialchars($course['subject']) ?> <?= htmlspecialchars($course['course_number']) ?></span></div>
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
                                <h3><a class="card-title" href="professorpage2.php?id=<?= urlencode($course['prof_id']) ?>"><?= htmlspecialchars($course['first_name']) ?> <?= htmlspecialchars($course['last_name']) ?></a></h3>
                            <?php else: ?><h3>TBA</h3><?php endif; ?>
                            <p>Department: <?= htmlspecialchars($course['dept_name']) ?></p>
                            <p>Terms: <?= htmlspecialchars($course['terms'] ?? 'TBA') ?></p>
                        </div>
                        <?php if ($course['prof_id'] !== null): ?><a class="button button-secondary" href="professorpage2.php?id=<?= urlencode($course['prof_id']) ?>">View Professor</a><?php endif; ?>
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
        <?php endif; ?>
    </main>
    <?php include 'includes/footer.php'; ?>
</body>

</html>