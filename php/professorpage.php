<?php
error_reporting(E_ALL);
ini_set('display_errors', 1);

require_once 'config.php';
require_once 'includes/flask.php';
require_once 'includes/review_form.php';
require_once 'includes/reply_form.php';

// Who is visiting (null if not logged in), checked with Flask's /api/me
$currentUser = chk_user();

$id = filter_input(INPUT_GET, 'id', FILTER_VALIDATE_INT);

/*
 * If there is no valid professor ID, display the professor directory.
 * If an ID exists, display that professor's profile.
 */
$showDirectory = !$id || $id < 1;

/*
 * The directory loads PROFESSORS_PER_BATCH professors at a time, in
 * alphabetical order by last name. Scrolling near the bottom asks for
 * the next batch with professorpage.php?offset=N&partial=1.
 */
const PROFESSORS_PER_BATCH = 15;

$directoryOffset = max(0, filter_input(INPUT_GET, 'offset', FILTER_VALIDATE_INT) ?: 0);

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
                p.first_name ASC,
                p.prof_id ASC
            LIMIT ? OFFSET ?
        ");

        // One more than a batch, to tell whether another batch follows.
        // Bound as integers: as text, MariaDB would reject LIMIT '16'.
        $directoryQuery->bindValue(1, PROFESSORS_PER_BATCH + 1, PDO::PARAM_INT);
        $directoryQuery->bindValue(2, $directoryOffset, PDO::PARAM_INT);

        $directoryQuery->execute();

        $professors = $directoryQuery->fetchAll(PDO::FETCH_ASSOC);

        $nextOffset = count($professors) > PROFESSORS_PER_BATCH
            ? $directoryOffset + PROFESSORS_PER_BATCH
            : null;

        $professors = array_slice($professors, 0, PROFESSORS_PER_BATCH);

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
            show_message_page(404, 'Professor not found', "That professor isn't on the site.");
        }


        /*
         * Add a Course popup: courses already on the site that this
         * professor isn't listed for yet. Students pick one; Flask checks it
         * again and an admin links it to the professor.
         */
        $addableCourses = [];

        if ($currentUser !== null) {

            $addableQuery = $conn->prepare("
                SELECT
                    c.subject,
                    c.course_number,
                    c.title
                FROM course AS c
                WHERE NOT EXISTS (
                    SELECT 1
                    FROM teaching AS t
                    WHERE t.course_id = c.course_id
                      AND t.prof_id = ?
                )
                ORDER BY
                    c.subject,
                    c.course_number
            ");

            $addableQuery->execute([$id]);

            $addableCourses = $addableQuery->fetchAll(PDO::FETCH_ASSOC);
        }


        /*
         * Write a review: the course and term choices.
         * "Courses taught" below joins each course's terms into one string,
         * so this lists every course/term pair separately, with the
         * teaching_id Flask needs to save the review.
         */
        $writeMode = isset($_GET['write'])
            || ($_SERVER['REQUEST_METHOD'] === 'POST'
                && ($_POST['action'] ?? 'review') === 'review');

        $teachingOptions = [];

        if ($writeMode) {

            $teachingQuery = $conn->prepare("
                SELECT
                    t.teaching_id,
                    t.course_id,
                    c.subject,
                    c.course_number,
                    c.title,
                    tt.season,
                    tt.term_year
                FROM teaching AS t
                JOIN course AS c
                    ON t.course_id = c.course_id
                JOIN term AS tt
                    ON t.term_id = tt.term_id
                WHERE t.prof_id = ?
                ORDER BY
                    c.subject,
                    c.course_number,
                    tt.term_year DESC,
                    FIELD(tt.season, 'Spring', 'Summer', 'Fall', 'Winter') DESC
            ");

            $teachingQuery->execute([$id]);

            $teachingOptions = $teachingQuery->fetchAll(PDO::FETCH_ASSOC);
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
                u.username,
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

            -- content.user_id is the author of every review and comment
            JOIN users AS u
                ON c.user_id = u.user_id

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
                c.created_at,
                u.username
            FROM comment AS cm

            JOIN content AS c
                ON cm.comment_id = c.content_id

            JOIN users AS u
                ON c.user_id = u.user_id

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
 * Write a review. PHP collects the answers; Flask checks and saves them.
 * Runs before any HTML so it can redirect after a successful post.
 */
$reviewPosted = false;

// One-time messages, like "Your review was deleted." from delete_review.php
$flash = take_flash_messages();

if (!$showDirectory) {

    $reviewPosted = isset($_GET['posted']);

    $reviewUser = $currentUser;

    $reviewValues = review_form_defaults();

    $reviewErrors = [];

    $replyState = null;

    $reviewIdsOnPage = array_map('intval', array_column($reviews, 'review_id'));

    if ($_SERVER['REQUEST_METHOD'] === 'POST') {
        if (($_POST['action'] ?? 'review') === 'reply') {
            $replyState = submit_reply_form('professorpage.php?id=' . $id, $reviewIdsOnPage);
        } else {
            [$reviewValues, $reviewErrors] = submit_review_form($id, $teachingOptions);
        }
    }

    // One form token serves the review form and every Reply form
    $pageToken = $currentUser !== null ? form_token() : '';

    if ($writeMode && $reviewUser !== null && !empty($teachingOptions)) {
        $reviewToken = $pageToken;
        $reviewChoices = review_form_choices($reviewValues['tags']);
    }

    // Open the replies of the review that was just replied to, or whose
    // reply form has an error, so the new reply or the error is visible.
    $openRepliesFor = $replyState['review_id']
        ?? filter_input(INPUT_GET, 'review', FILTER_VALIDATE_INT);

    $replyPage = [
        'url' => 'professorpage.php?id=' . $id,
        'user' => $currentUser,
        'token' => $pageToken,
        'reply' => $replyState,
    ];

    $addCourseLink = $currentUser === null
        ? 'login.php?next=' . urlencode('professorpage.php?id=' . $id . '&add_course=1')
        : 'request_professor.php?type=course&prof=' . $id;

    // Open the popup by itself when there's nothing to review yet, or when
    // coming back from logging in to add a course
    $openAddCourse = $currentUser !== null
        && (isset($_GET['add_course']) || ($writeMode && empty($teachingOptions)));

    $writeReviewLink = $reviewUser === null
        ? 'login.php?next=' . urlencode('professorpage.php?id=' . $id . '&write=1')
        : 'professorpage.php?id=' . $id . '&write=1#write-review';
}


/*
 * One card in the professor directory.
 */
function directory_card(array $professor): string
{
    $initials = strtoupper(
        substr($professor['first_name'], 0, 1) . substr($professor['last_name'], 0, 1)
    );
    $html = '<a class="professor-directory-card" href="professorpage.php?id='
        . urlencode($professor['prof_id']) . '">';
    $html .= '<div class="avatar">' . htmlspecialchars($initials) . '</div>';
    $html .= '<div class="professor-directory-copy">';
    $html .= '<strong>' . htmlspecialchars($professor['first_name'] . ' ' . $professor['last_name']) . '</strong>';
    if (!empty($professor['title'])) {
        $html .= '<span>' . htmlspecialchars($professor['title']) . '</span>';
    }
    $html .= '<small>' . htmlspecialchars($professor['department']) . '</small>';
    $html .= '</div>';
    $html .= '<span class="directory-arrow">›</span>';
    return $html . '</a>';
}


/*
 * Infinite scroll asks for the next batch of cards as JSON:
 * {"html": "<a ...>...</a>...", "next": 30} ("next" is null after the last batch).
 */
if ($showDirectory && isset($_GET['partial'])) {
    header('Content-Type: application/json');
    header('Cache-Control: no-store');
    echo json_encode([
        'html' => implode('', array_map('directory_card', $professors)),
        'next' => $nextOffset,
    ]);
    exit;
}


/*
 * Recursively display replies to a review/comment.
 * $replyPage and $reviewId are for each comment's Reply button.
 * $open shows the replies already expanded.
 */
function displayReplies($commentsByParent, $parentId = 0, array $replyPage = [], int $reviewId = 0, bool $open = false)
{
    if (empty($commentsByParent[$parentId])) {
        return;
    }

    echo '<details class="review-replies"' . ($open ? ' open' : '') . '>';

    echo '<summary>Show replies</summary>';

    echo '<div class="reply-list">';

    foreach ($commentsByParent[$parentId] as $comment) {

        $username = $comment['username'];

        echo '<div class="review-comment" id="comment-' . (int)$comment['comment_id'] . '">';

        echo '<div class="comment-header">';
        echo '<span class="comment-avatar">'
            . htmlspecialchars(strtoupper(mb_substr($username, 0, 1)))
            . '</span>';
        echo '<strong>' . htmlspecialchars($username) . '</strong>';
        echo '</div>';

        echo '<p>'
            . nl2br(htmlspecialchars($comment['body']))
            . '</p>';

        if ($replyPage) {
            echo reply_box($replyPage, $reviewId, (int)$comment['comment_id']);
        }

        displayReplies(
            $commentsByParent,
            $comment['comment_id'],
            $replyPage,
            $reviewId,
            $open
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
        href="<?= htmlspecialchars(stylesheet_url()) ?>">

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

                <?php if ($directoryOffset > 0): ?>
                    <p class="directory-restart"><a href="professorpage.php">‹ Back to the start of the list</a></p>
                <?php endif; ?>

                <section class="professor-directory-grid">

                    <?php foreach ($professors as $directoryProfessor): ?>
                        <?= directory_card($directoryProfessor) ?>
                    <?php endforeach; ?>

                </section>

                <?php if ($nextOffset !== null): ?>
                    <!-- Infinite scroll: the script below loads the next batch when this
                         link comes near the screen. Without JavaScript it's a normal link. -->
                    <div class="directory-more">
                        <a
                            class="button button-secondary"
                            id="load-more-professors"
                            href="professorpage.php?offset=<?= (int)$nextOffset ?>"
                            data-next="<?= (int)$nextOffset ?>">
                            Show more professors
                        </a>
                    </div>
                <?php endif; ?>

            <?php endif; ?>

        </main>

        <script>
            (function () {
                const more = document.getElementById("load-more-professors");
                const grid = document.querySelector(".professor-directory-grid");
                if (!more || !grid || !("IntersectionObserver" in window)) return;

                let loading = false;

                async function loadNext() {
                    if (loading || !more.dataset.next) return;
                    loading = true;
                    more.textContent = "Loading…";
                    try {
                        const response = await fetch(
                            "professorpage.php?partial=1&offset=" + encodeURIComponent(more.dataset.next)
                        );
                        if (!response.ok) throw new Error("HTTP " + response.status);
                        const data = await response.json();
                        grid.insertAdjacentHTML("beforeend", data.html);
                        if (data.next === null) {
                            observer.disconnect();
                            more.parentElement.remove();
                            return;
                        }
                        more.dataset.next = data.next;
                        more.href = "professorpage.php?offset=" + data.next;
                        more.textContent = "Show more professors";
                    } catch (error) {
                        // Leave the link as a fallback the user can click
                        more.textContent = "Show more professors";
                    } finally {
                        loading = false;
                    }
                }

                more.addEventListener("click", function (event) {
                    event.preventDefault();
                    loadNext();
                });

                // Start loading a little before the link scrolls into view
                const observer = new IntersectionObserver(function (entries) {
                    if (entries.some(entry => entry.isIntersecting)) loadNext();
                }, { rootMargin: "400px 0px" });
                observer.observe(more);
            })();
        </script>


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

                <!-- Write a Review, with the gold Add a Course button under it -->
                <div class="profile-actions">

                    <a
                        class="button button-primary"
                        href="<?= htmlspecialchars($writeReviewLink) ?>">
                        Write a Review
                    </a>

                    <!-- Opens the Add a Course popup; without JavaScript, or when
                         logged out, it's a normal link -->
                    <a
                        class="button button-gold"
                        href="<?= htmlspecialchars($addCourseLink) ?>"
                        <?= $currentUser !== null ? 'data-open-add-course' : '' ?>>
                        Add a Course
                    </a>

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

            <?php if ($writeMode) {
                include 'includes/review_form_view.php';
            } ?>

            <section class="reviews-section" id="reviews">

                <?= flash_html($flash) ?>

                <?php if ($reviewPosted): ?>
                    <p class="form-notice">Your review was posted.</p>
                <?php endif; ?>

                <?php if (isset($_GET['replied'])): ?>
                    <p class="form-notice">Your reply was posted.</p>
                <?php endif; ?>

                <?php
                // Reply errors for a review that isn't shown here have no
                // Reply form to appear in, so show them at the top instead.
                if (
                    $replyState !== null
                    && !in_array($replyState['review_id'], $reviewIdsOnPage, true)
                ):
                    foreach ($replyState['errors'] as $error):
                ?>
                        <p class="form-error" role="alert"><?= htmlspecialchars($error) ?></p>
                <?php
                    endforeach;
                endif;
                ?>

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

                            <article
                                class="review-card"
                                id="review-<?= (int)$review['review_id'] ?>">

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

                                        <small class="review-author">

                                            Reviewed by

                                            <strong>
                                                <?= htmlspecialchars(
                                                    $review['username']
                                                ) ?>
                                            </strong>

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
                                    $commentsByParent,
                                    0,
                                    $replyPage,
                                    (int)$review['review_id'],
                                    $openRepliesFor === (int)$review['review_id']
                                );

                                ?>

                                <!-- Reply to the review itself (comment with no parent) -->

                                <div class="review-reply">
                                    <?= reply_box(
                                        $replyPage,
                                        (int)$review['review_id'],
                                        null,
                                        '<a class="reply-button reply-secondary" href="review.php?id='
                                            . (int)$review['review_id'] . '">Open review</a>'
                                    ) ?>
                                </div>

                            </article>

                        <?php endforeach; ?>

                    </div>

                <?php endif; ?>

            </section>

        </main>

        <?php if ($currentUser !== null): ?>
            <?php $noCourses = $writeMode && empty($teachingOptions); ?>
            <!-- Add a Course popup: an existing course this professor taught,
                 and the semesters. Sent to request_professor.php; Flask
                 (flask_app/submissions.py) checks it and an admin approves it. -->
            <dialog class="notice-dialog" id="add-course-dialog" <?= $openAddCourse ? 'open data-auto-open' : '' ?>
                aria-labelledby="add-course-title" aria-describedby="add-course-text">
                <h2 id="add-course-title">
                    <?= $noCourses ? 'No courses listed yet' : 'Add a course' ?>
                </h2>
                <p id="add-course-text">
                    <?php if ($noCourses): ?>
                        <?= htmlspecialchars($professor['first_name'] . ' ' . $professor['last_name']) ?>
                        doesn't have any courses on the site yet, so there's nothing to review.
                        Tell us the course you took and when they taught it, and an admin will add it.
                    <?php else: ?>
                        Did <?= htmlspecialchars($professor['first_name'] . ' ' . $professor['last_name']) ?>
                        teach a course that isn't listed here? Choose it and the semesters they taught it,
                        and an admin will add it.
                    <?php endif; ?>
                </p>

                <?php if (empty($addableCourses)): ?>
                    <p class="empty-state">
                        Every course on the site is already listed for this professor.
                        If the course is missing from the site, <a href="request_professor.php?type=course">request it first</a>.
                    </p>
                    <div class="notice-dialog-actions">
                        <button type="button" class="button button-secondary" data-close-dialog>Close</button>
                    </div>
                <?php else: ?>
                    <form method="POST" action="request_professor.php?type=course&amp;prof=<?= (int)$id ?>" class="stack-form notice-dialog-form">
                        <input type="hidden" name="form_token" value="<?= htmlspecialchars($pageToken) ?>">
                        <input type="hidden" name="submission_type" value="course">
                        <input type="hidden" name="prof_id" value="<?= (int)$id ?>">

                        <label for="popup-class-code">Course</label>
                        <input id="popup-class-code" name="class_code" maxlength="20" required
                            list="addable-courses" autocomplete="off" placeholder="Start typing, like CMPS 3420"
                            aria-describedby="popup-class-code-hint">
                        <datalist id="addable-courses">
                            <?php foreach ($addableCourses as $course): ?>
                                <option value="<?= htmlspecialchars($course['subject'] . ' ' . $course['course_number']) ?>">
                                    <?= htmlspecialchars($course['title']) ?>
                                </option>
                            <?php endforeach; ?>
                        </datalist>
                        <small id="popup-class-code-hint" class="field-hint">
                            Only courses already on the site. A course that's missing entirely can be
                            requested from the <a href="request_professor.php?type=course">Request</a> page.
                        </small>

                        <!-- Semesters taught: type "fall 2025" and press Enter or a comma.
                             Without JavaScript it's a plain box: "Fall 2025, Spring 2026". -->
                        <div class="semester-picker" data-semester-picker>
                            <label for="popup-terms">Semesters taught</label>
                            <input id="popup-terms" name="terms" class="semester-text" maxlength="400" autocomplete="off"
                                required placeholder="Fall 2025, Spring 2026" aria-describedby="popup-terms-hint">
                            <small id="popup-terms-hint" class="field-hint">Add every semester they taught it, like
                                <em>Fall 2025</em>. Press Enter or type a comma after each one.</small>
                            <p class="form-error semester-error" role="alert" hidden></p>
                        </div>

                        <div class="notice-dialog-actions">
                            <button type="submit" class="button button-primary">Request Course</button>
                            <button type="button" class="button button-secondary" data-close-dialog>Not Now</button>
                        </div>
                    </form>
                <?php endif; ?>
            </dialog>

        <script>
        (function () {
            const SEASONS = ["Spring", "Summer", "Fall", "Winter"];  // same spelling as the term.season ENUM
            const PATTERN = /^\s*(?:([A-Za-z]+)\s*[-\/,]?\s*(\d{4})|(\d{4})\s*[-\/,]?\s*([A-Za-z]+))\s*$/;

            // "fAll 2025" -> "Fall 2025"; throws a message for anything else.
            // Same rules as parse_terms() in flask_app/submissions.py.
            function normalize(text) {
                const match = PATTERN.exec(text);
                if (!match) throw text.trim() + " isn't a semester. Use a season and year, like Fall 2025.";
                const word = (match[1] || match[4]).toUpperCase();
                const year = Number(match[2] || match[3]);
                const season = SEASONS.find(s => s.toUpperCase() === word);
                if (!season) throw text.trim() + " isn't a semester. The season must be Spring, Summer, Fall or Winter.";
                if (year < 1970 || year > 2100) throw text.trim() + " has a year outside 1970 to 2100.";
                return season + " " + year;
            }

            document.querySelectorAll("[data-semester-picker]").forEach(function (picker) {
                const field = picker.querySelector(".semester-text");
                const error = picker.querySelector(".semester-error");
                const required = field.required;
                const terms = [];

                // The real field becomes hidden and holds the list; a new box takes the typing
                const hidden = document.createElement("input");
                hidden.type = "hidden";
                hidden.name = field.name;
                field.removeAttribute("name");
                field.required = false;
                picker.append(hidden);

                const chips = document.createElement("div");
                chips.className = "semester-chips";
                field.before(chips);

                function sync() {
                    hidden.value = terms.join(", ");
                    chips.replaceChildren(...terms.map(function (term, i) {
                        const chip = document.createElement("span");
                        chip.className = "tag-chip semester-chip";
                        chip.textContent = term;
                        const remove = document.createElement("button");
                        remove.type = "button";
                        remove.textContent = "×";
                        remove.setAttribute("aria-label", "Remove " + term);
                        remove.addEventListener("click", function () { terms.splice(i, 1); sync(); field.focus(); });
                        chip.append(remove);
                        return chip;
                    }));
                    field.setCustomValidity(required && terms.length === 0 ? "Add at least one semester." : "");
                }

                // Returns false if something typed couldn't be added
                function addTyped() {
                    const parts = field.value.split(/[,;\n]+/).map(p => p.trim()).filter(Boolean);
                    const left = [];
                    let message = "";
                    for (const part of parts) {
                        try {
                            const term = normalize(part);
                            if (!terms.includes(term)) terms.push(term);
                        } catch (problem) {
                            left.push(part);
                            message = message || problem;
                        }
                    }
                    field.value = left.join(", ");
                    error.textContent = message;
                    error.hidden = message === "";
                    sync();
                    return message === "";
                }

                field.addEventListener("keydown", function (event) {
                    if (event.key === "Enter" || event.key === ",") {
                        event.preventDefault();
                        addTyped();
                    } else if (event.key === "Backspace" && field.value === "" && terms.length) {
                        terms.pop();
                        sync();
                    }
                });
                field.addEventListener("blur", addTyped);
                picker.closest("form").addEventListener("submit", function (event) {
                    if (!addTyped() || (required && terms.length === 0)) {
                        event.preventDefault();
                        if (!error.textContent) {
                            error.textContent = "Add at least one semester.";
                            error.hidden = false;
                        }
                        field.focus();
                    }
                });

                addTyped();  // turn anything already filled in into tags
            });
        })();
        </script>
            <script>
                (function () {
                    const dialog = document.getElementById("add-course-dialog");
                    const canPopUp = typeof dialog.showModal === "function";
                    function open() {
                        if (!canPopUp) return false;
                        if (dialog.open) dialog.close();
                        dialog.showModal();  // dims the page and keeps focus in the popup
                        return true;
                    }
                    // "Add a Course" button and links: open the popup instead of leaving the page
                    document.querySelectorAll("[data-open-add-course]").forEach(function (link) {
                        link.addEventListener("click", function (event) {
                            if (open()) event.preventDefault();
                        });
                    });
                    dialog.querySelectorAll("[data-close-dialog]").forEach(function (button) {
                        button.addEventListener("click", () => dialog.close());
                    });
                    if (dialog.hasAttribute("data-auto-open")) open();
                })();
            </script>
        <?php endif; ?>

    <?php endif; ?>


    <?php include 'includes/footer.php'; ?>

</body>

</html>