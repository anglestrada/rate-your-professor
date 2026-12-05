<?php
error_reporting(E_ALL);
ini_set('display_errors', 1);

require_once 'config.php';

// chk_user();

$id = filter_input(INPUT_GET, 'id', FILTER_VALIDATE_INT);

/*
 * If there is no valid professor ID, display the professor directory.
 * If an ID exists, display that professor's profile.
 */
$showDirectory = !$id || $id < 1;

try {
    $conn = get_pdo_connection();

    /*
     * ------------------------------------------------------------
     * PROFESSOR DIRECTORY
     * ------------------------------------------------------------
     */
    if ($showDirectory) {

        $directoryQuery = $conn->prepare("
            SELECT
                p.prof_id,
                p.first_name,
                p.last_name,
                p.title,
                d.dept_name AS department
            FROM professor AS p
            JOIN department AS d
                ON p.dept_id = d.dept_id
            ORDER BY
                p.last_name ASC,
                p.first_name ASC
        ");

        $directoryQuery->execute();

        $professors = $directoryQuery->fetchAll(PDO::FETCH_ASSOC);

        /*
     * ------------------------------------------------------------
     * INDIVIDUAL PROFESSOR
     * ------------------------------------------------------------
     */
    } else {

        $query = $conn->prepare("
            SELECT
                p.first_name,
                p.last_name,
                p.title,
                d.dept_name AS department
            FROM professor AS p
            JOIN department AS d
                ON p.dept_id = d.dept_id
            WHERE p.prof_id = ?
        ");

        $query->execute([$id]);

        $professor = $query->fetch(PDO::FETCH_ASSOC);

        if (!$professor) {
            http_response_code(404);
            exit("Professor Not Found");
        }


        /*
         * Professor rating statistics
         */
        $ratingQuery = $conn->prepare("
            SELECT
                AVG(r.rating) AS average_rating,
                AVG(r.would_retake) * 100 AS retake_percent,
                AVG(r.difficulty) AS average_difficulty
            FROM review AS r
            JOIN teaching AS t
                ON r.teaching_id = t.teaching_id
            JOIN content AS c
                ON r.review_id = c.content_id
            WHERE t.prof_id = ?
              AND c.status = 'visible'
        ");

        $ratingQuery->execute([$id]);

        $ratingStats = $ratingQuery->fetch(PDO::FETCH_ASSOC);


        /*
         * Grade distribution
         */
        $gradeQuery = $conn->prepare("
            SELECT
                r.grade,
                COUNT(*) AS grade_count
            FROM review AS r
            JOIN teaching AS t
                ON r.teaching_id = t.teaching_id
            JOIN content AS c
                ON r.review_id = c.content_id
            WHERE t.prof_id = ?
              AND c.status = 'visible'
            GROUP BY r.grade
            ORDER BY r.grade
        ");

        $gradeQuery->execute([$id]);

        $gradeStats = $gradeQuery->fetchAll(PDO::FETCH_ASSOC);


        /*
         * Courses taught
         */
        $courseQuery = $conn->prepare("
            SELECT
                c.course_id,
                c.subject,
                c.course_number,
                c.title,
                d.dept_name,

                GROUP_CONCAT(
                    DISTINCT CONCAT(
                        tt.season,
                        ' ',
                        tt.term_year
                    )
                    ORDER BY
                        tt.term_year ASC,
                        FIELD(
                            tt.season,
                            'Spring',
                            'Summer',
                            'Fall',
                            'Winter'
                        )
                    SEPARATOR ', '
                ) AS terms

            FROM teaching AS t

            JOIN course AS c
                ON t.course_id = c.course_id

            JOIN department AS d
                ON c.dept_id = d.dept_id

            LEFT JOIN term AS tt
                ON t.term_id = tt.term_id

            WHERE t.prof_id = ?

            GROUP BY
                c.course_id,
                c.subject,
                c.course_number,
                c.title,
                d.dept_name

            ORDER BY
                c.subject,
                c.course_number
        ");

        $courseQuery->execute([$id]);

        $courses = $courseQuery->fetchAll(PDO::FETCH_ASSOC);


        /*
         * Student reviews
         */
        $reviewQuery = $conn->prepare("
            SELECT
                r.review_id,
                r.rating,
                r.difficulty,
                r.would_retake,
                r.grade,
                c.body,
                c.created_at,
                co.subject,
                co.course_number,
                co.title AS course_title
            FROM review AS r

            JOIN teaching AS t
                ON r.teaching_id = t.teaching_id

            JOIN course AS co
                ON t.course_id = co.course_id

            JOIN content AS c
                ON r.review_id = c.content_id

            WHERE t.prof_id = ?
              AND c.status = 'visible'

            ORDER BY c.created_at DESC
        ");

        $reviewQuery->execute([$id]);

        $reviews = $reviewQuery->fetchAll(PDO::FETCH_ASSOC);


        /*
         * Comments belonging to individual reviews
         */
        $commentQuery = $conn->prepare("
            SELECT
                cm.comment_id,
                cm.parent_comment_id,
                c.body,
                c.created_at
            FROM comment AS cm

            JOIN content AS c
                ON cm.comment_id = c.content_id

            WHERE cm.review_id = ?
              AND c.status = 'visible'

            ORDER BY
                c.created_at,
                cm.comment_id
        ");
    }
} catch (PDOException $e) {

    error_log($e->getMessage());

    http_response_code(500);

    exit("Database error");
}


/*
 * Recursively display replies to a review/comment.
 */
function displayReplies($commentsByParent, $parentId = 0)
{
    if (empty($commentsByParent[$parentId])) {
        return;
    }

    echo '<details class="review-replies">';

    echo '<summary>Show replies</summary>';

    echo '<div class="reply-list">';

    foreach ($commentsByParent[$parentId] as $comment) {

        echo '<div class="review-comment">';

        echo '<div class="comment-header">';
        echo '<span class="comment-avatar">S</span>';
        echo '<strong>Student</strong>';
        echo '</div>';

        echo '<p>'
            . nl2br(htmlspecialchars($comment['body']))
            . '</p>';

        displayReplies(
            $commentsByParent,
            $comment['comment_id']
        );

        echo '</div>';
    }

    echo '</div>';

    echo '</details>';
}
?>

<!DOCTYPE html>

<html lang="en">

<head>

    <meta charset="UTF-8">

    <meta
        name="viewport"
        content="width=device-width, initial-scale=1.0">

    <title>
        <?php if ($showDirectory): ?>
            Professors
        <?php else: ?>
            <?= htmlspecialchars(
                $professor['first_name']
                    . ' '
                    . $professor['last_name']
            ) ?>
        <?php endif; ?>
    </title>

    <link
        rel="stylesheet"
        href="../styles/style.css">

</head>

<body>

    <?php include 'includes/navbar.php'; ?>


    <?php if ($showDirectory): ?>

        <!-- ============================================================
     PROFESSOR DIRECTORY
     ============================================================ -->

        <main class="page professor-directory-page">

            <div class="breadcrumb">

                <span>
                    <a href="index.php">Home</a>
                    <b>/</b>
                </span>

                <span>Professors</span>

            </div>


            <section class="directory-header">

                <span class="section-kicker">
                    CSUB Faculty
                </span>

                <h1>
                    Find a Professor
                </h1>

                <p>
                    Browse CSUB professors alphabetically and select
                    a professor to view ratings, courses, grades,
                    and student reviews.
                </p>

            </section>


            <?php if (empty($professors)): ?>

                <div class="empty-state">
                    No professors are currently available.
                </div>

            <?php else: ?>

                <section class="professor-directory-grid">

                    <?php foreach ($professors as $directoryProfessor): ?>

                        <a
                            class="professor-directory-card"
                            href="professorpage.php?id=<?= urlencode(
                                                            $directoryProfessor['prof_id']
                                                        ) ?>">

                            <div class="avatar">

                                <?= htmlspecialchars(
                                    strtoupper(
                                        substr(
                                            $directoryProfessor['first_name'],
                                            0,
                                            1
                                        )
                                            .
                                            substr(
                                                $directoryProfessor['last_name'],
                                                0,
                                                1
                                            )
                                    )
                                ) ?>

                            </div>

                            <div class="professor-directory-copy">

                                <strong>

                                    <?= htmlspecialchars(
                                        $directoryProfessor['first_name']
                                    ) ?>

                                    <?= htmlspecialchars(
                                        $directoryProfessor['last_name']
                                    ) ?>

                                </strong>

                                <?php if (!empty($directoryProfessor['title'])): ?>

                                    <span>
                                        <?= htmlspecialchars(
                                            $directoryProfessor['title']
                                        ) ?>
                                    </span>

                                <?php endif; ?>

                                <small>

                                    <?= htmlspecialchars(
                                        $directoryProfessor['department']
                                    ) ?>

                                </small>

                            </div>

                            <span class="directory-arrow">
                                ›
                            </span>

                        </a>

                    <?php endforeach; ?>

                </section>

            <?php endif; ?>

        </main>


    <?php else: ?>

        <!-- ============================================================
     PROFESSOR PROFILE
     ============================================================ -->

        <main class="page profile-page">

            <div class="breadcrumb">

                <span>
                    <a href="index.php">Home</a>
                    <b>/</b>
                </span>

                <span>
                    <?= htmlspecialchars(
                        $professor['department']
                    ) ?>
                </span>

                <b>/</b>

                <span>

                    <?= htmlspecialchars(
                        $professor['first_name']
                    ) ?>

                    <?= htmlspecialchars(
                        $professor['last_name']
                    ) ?>

                </span>

            </div>


            <!-- Professor header -->

            <section class="profile-header">

                <div class="profile-identity">

                    <div class="avatar avatar-large">

                        <?= htmlspecialchars(
                            strtoupper(
                                substr(
                                    $professor['first_name'],
                                    0,
                                    1
                                )
                                    .
                                    substr(
                                        $professor['last_name'],
                                        0,
                                        1
                                    )
                            )
                        ) ?>

                    </div>


                    <div>

                        <span class="section-kicker">
                            Professor
                        </span>

                        <h1>

                            <?= htmlspecialchars(
                                $professor['first_name']
                            ) ?>

                            <?= htmlspecialchars(
                                $professor['last_name']
                            ) ?>

                        </h1>

                        <p>

                            <?= htmlspecialchars(
                                $professor['title'] ?? ''
                            ) ?>

                            <span>•</span>

                            <?= htmlspecialchars(
                                $professor['department']
                            ) ?>

                        </p>

                    </div>

                </div>

            </section>


            <!-- Rating statistics -->

            <?php if ($ratingStats['average_rating'] !== null): ?>

                <section class="stats-grid">

                    <div class="stat-card stat-accent">

                        <span class="stat-label">
                            Overall Rating
                        </span>

                        <strong>

                            <?= number_format(
                                $ratingStats['average_rating'],
                                1
                            ) ?>

                            / 5

                        </strong>

                        <small>
                            Student rating
                        </small>

                    </div>


                    <div class="stat-card">

                        <span class="stat-label">
                            Would Retake
                        </span>

                        <strong>

                            <?= $ratingStats['retake_percent'] !== null
                                ? number_format(
                                    $ratingStats['retake_percent'],
                                    0
                                ) . '%'
                                : 'N/A'
                            ?>

                        </strong>

                        <small>
                            Would take again
                        </small>

                    </div>


                    <div class="stat-card">

                        <span class="stat-label">
                            Difficulty
                        </span>

                        <strong>

                            <?= $ratingStats['average_difficulty'] !== null
                                ? number_format(
                                    $ratingStats['average_difficulty'],
                                    1
                                ) . ' / 5'
                                : 'N/A'
                            ?>

                        </strong>

                        <small>
                            Average difficulty
                        </small>

                    </div>

                </section>

            <?php else: ?>

                <div
                    class="empty-state"
                    style="margin:25px 0 34px;">
                    No reviews yet.
                </div>

            <?php endif; ?>


            <!-- Courses + grade distribution -->

            <div class="profile-columns">

                <div class="profile-main">

                    <section class="content-card">

                        <div class="content-heading">

                            <div>

                                <h2>
                                    Courses Taught
                                </h2>

                                <p>
                                    Courses and terms associated
                                    with this professor.
                                </p>

                            </div>

                        </div>


                        <?php if (empty($courses)): ?>

                            <div class="empty-state">
                                No teaching history available.
                            </div>

                        <?php else: ?>

                            <div class="compact-courses">

                                <?php foreach ($courses as $course): ?>

                                    <a
                                        class="course-card compact-course-card"
                                        href="courses.php?id=<?= urlencode(
                                                                    $course['course_id']
                                                                ) ?>">

                                        <span class="course-copy">

                                            <strong>

                                                <?= htmlspecialchars(
                                                    $course['subject']
                                                ) ?>

                                                <?= htmlspecialchars(
                                                    $course['course_number']
                                                ) ?>

                                            </strong>

                                            <span>

                                                <?= htmlspecialchars(
                                                    $course['title']
                                                ) ?>

                                            </span>

                                            <small>

                                                <?= htmlspecialchars(
                                                    $course['dept_name']
                                                ) ?>

                                            </small>

                                        </span>

                                        <span class="muted">

                                            <?= htmlspecialchars(
                                                $course['terms'] ?? 'TBA'
                                            ) ?>

                                            ›

                                        </span>

                                    </a>

                                <?php endforeach; ?>

                            </div>

                        <?php endif; ?>

                    </section>

                </div>


                <aside class="profile-side">

                    <section class="content-card">

                        <div class="content-heading">

                            <div>

                                <h2>
                                    Grade Distribution
                                </h2>

                                <p>
                                    Grades reported in visible reviews.
                                </p>

                            </div>

                        </div>


                        <?php if (empty($gradeStats)): ?>

                            <div class="empty-state">
                                No grade information available.
                            </div>

                        <?php else: ?>

                            <div class="grade-chart">

                                <?php
                                $maxGradeCount = max(
                                    array_column(
                                        $gradeStats,
                                        'grade_count'
                                    )
                                );
                                ?>

                                <?php foreach ($gradeStats as $grade): ?>

                                    <?php
                                    if (
                                        $grade['grade'] !== null &&
                                        $grade['grade'] !== ''
                                    ):

                                        $barWidth =
                                            ($grade['grade_count']
                                                / $maxGradeCount)
                                            * 100;
                                    ?>

                                        <div class="grade-row">

                                            <strong>
                                                <?= htmlspecialchars(
                                                    $grade['grade']
                                                ) ?>
                                            </strong>

                                            <div class="grade-track">

                                                <div
                                                    style="width:<?= $barWidth ?>%"></div>

                                            </div>

                                            <span>

                                                <?= htmlspecialchars(
                                                    $grade['grade_count']
                                                ) ?>

                                            </span>

                                        </div>

                                    <?php endif; ?>

                                <?php endforeach; ?>

                            </div>


                            <div class="chart-note">

                                <span></span>

                                Counts are based on submitted reviews.

                            </div>

                        <?php endif; ?>

                    </section>

                </aside>

            </div>


            <!-- ========================================================
         STUDENT REVIEWS
         ======================================================== -->

            <section class="reviews-section">

                <div class="content-heading reviews-heading">

                    <div>

                        <span class="section-kicker">
                            Student Feedback
                        </span>

                        <h2>
                            Student Reviews
                        </h2>

                        <p>
                            Experiences shared by students who
                            have taken this professor.
                        </p>

                    </div>

                </div>


                <?php if (empty($reviews)): ?>

                    <div class="empty-state">
                        No student reviews yet.
                    </div>

                <?php else: ?>

                    <div class="review-list">

                        <?php foreach ($reviews as $review): ?>

                            <article class="review-card">

                                <!-- Review header -->

                                <div class="review-card-header">

                                    <div>

                                        <span class="review-course">

                                            <?= htmlspecialchars(
                                                $review['subject']
                                            ) ?>

                                            <?= htmlspecialchars(
                                                $review['course_number']
                                            ) ?>

                                        </span>

                                        <small>

                                            <?= htmlspecialchars(
                                                $review['course_title']
                                            ) ?>

                                        </small>

                                    </div>


                                    <div class="review-rating">

                                        <strong>

                                            <?= number_format(
                                                $review['rating'],
                                                1
                                            ) ?>

                                        </strong>

                                        <span>/ 5</span>

                                    </div>

                                </div>


                                <!-- Review statistics -->

                                <div class="review-meta">

                                    <div>

                                        <span>
                                            Difficulty
                                        </span>

                                        <strong>

                                            <?= $review['difficulty'] !== null
                                                ? htmlspecialchars(
                                                    $review['difficulty']
                                                ) . ' / 5'
                                                : 'N/A'
                                            ?>

                                        </strong>

                                    </div>


                                    <div>

                                        <span>
                                            Would Retake
                                        </span>

                                        <strong>

                                            <?php
                                            if ($review['would_retake'] === null) {
                                                echo 'N/A';
                                            } else {
                                                echo $review['would_retake']
                                                    ? 'Yes'
                                                    : 'No';
                                            }
                                            ?>

                                        </strong>

                                    </div>


                                    <div>

                                        <span>
                                            Grade
                                        </span>

                                        <strong>

                                            <?= !empty($review['grade'])
                                                ? htmlspecialchars(
                                                    $review['grade']
                                                )
                                                : 'N/A'
                                            ?>

                                        </strong>

                                    </div>

                                </div>


                                <!-- Review body -->

                                <div class="review-body">

                                    <p>

                                        <?= nl2br(
                                            htmlspecialchars(
                                                $review['body']
                                            )
                                        ) ?>

                                    </p>

                                </div>


                                <!-- Comments -->

                                <?php

                                $commentQuery->execute([
                                    $review['review_id']
                                ]);

                                $comments =
                                    $commentQuery->fetchAll(
                                        PDO::FETCH_ASSOC
                                    );

                                $commentsByParent = [];

                                foreach ($comments as $comment) {

                                    $parentId =
                                        $comment['parent_comment_id']
                                        ?? 0;

                                    $commentsByParent[$parentId][] =
                                        $comment;
                                }

                                displayReplies(
                                    $commentsByParent
                                );

                                ?>

                            </article>

                        <?php endforeach; ?>

                    </div>

                <?php endif; ?>

            </section>

        </main>

    <?php endif; ?>


    <?php include 'includes/footer.php'; ?>

</body>

</html>