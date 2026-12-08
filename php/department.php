<?php
require_once 'config.php';
require_once 'includes/flask.php';

// Who is visiting (null if not logged in), checked with Flask's /api/me
$currentUser = chk_user();

$dept_id = filter_input(INPUT_GET, 'id', FILTER_VALIDATE_INT);

$showDirectory = !$dept_id || $dept_id < 1;

try {
    $dbh = get_pdo_connection();

    /*
     No department ID: Get all departments for the department directory.
     */
    if ($showDirectory) {

        $query = $dbh->prepare("
            SELECT
                d.dept_id,
                d.dept_name,
                COUNT(p.prof_id) AS professor_count
            FROM department AS d
            LEFT JOIN professor AS p
                ON d.dept_id = p.dept_id
            GROUP BY
                d.dept_id,
                d.dept_name
            ORDER BY
                d.dept_name ASC
        ");

        $query->execute();

        $departments = $query->fetchAll(PDO::FETCH_ASSOC);

        /*
     Department ID exists: Keep your existing behavior.
     */
    } else {

        $query = $dbh->prepare("
            SELECT
                p.first_name,
                p.last_name,
                p.title,
                p.prof_id
            FROM professor AS p
            WHERE p.dept_id = ?
            ORDER BY
                p.last_name ASC,
                p.first_name ASC
        ");

        $query->execute([$dept_id]);

        $professors = $query->fetchAll(PDO::FETCH_ASSOC);

        if (!$professors) {
            show_message_page(404, 'Department not found', 'No professors are listed for that department.');
        }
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

    <title>
        <?= $showDirectory ? 'Departments' : 'Professors' ?>
    </title>

    <link rel="stylesheet" href="<?= htmlspecialchars(stylesheet_url()) ?>">
</head>

<body>

    <?php include 'includes/navbar.php'; ?>


    <?php if ($showDirectory): ?>

        <!-- ALL DEPARTMENTS -->

        <main class="page">

            <div class="breadcrumb">
                <span>
                    <a href="index.php">Home</a>
                    <b>/</b>
                </span>

                <span>Departments</span>
            </div>


            <section class="directory-header">

                <span class="section-kicker">
                    Academic Departments
                </span>

                <h1>Browse Departments</h1>

                <p>
                    Explore CSUB departments and find professors
                    in your area of study.
                </p>

            </section>


            <div class="result-title">
                <h2>Departments</h2>

                <span>
                    <?= count($departments) ?>
                </span>
            </div>


            <?php if (empty($departments)): ?>

                <div class="empty-state">
                    No departments are currently available.
                </div>

            <?php else: ?>

                <div class="department-directory">

                    <?php foreach ($departments as $department): ?>

                        <!-- The whole card is the link to the department -->
                        <a
                            class="department-directory-card"
                            href="department.php?id=<?= urlencode($department['dept_id']) ?>">

                            <div class="dept-monogram department-icon">
                                <?= htmlspecialchars(
                                    strtoupper(substr($department['dept_name'], 0, 2))
                                ) ?>
                            </div>

                            <div class="department-directory-info">

                                <span class="card-title">
                                    <?= htmlspecialchars($department['dept_name']) ?>
                                </span>
                                <!--
                <p class="muted">
                    <? //= htmlspecialchars($department['professor_count']) 
                    ?>
                    <? //= $department['professor_count'] == 1
                        //? 'Professor'
                        //: 'Professors'
                    ?>
                </p>
-->

                            </div>

                            <span class="directory-arrow" aria-hidden="true">›</span>

                        </a>

                    <?php endforeach; ?>

                </div>
            <?php endif; ?>

        </main>


    <?php else: ?>

        <!-- EXISTING INDIVIDUAL DEPARTMENT PAGE -->

        <main class="page">

            <div class="breadcrumb">

                <span>
                    <a href="index.php">Home</a>
                    <b>/</b>
                </span>

                <span>Department</span>

            </div>


            <section class="department-banner">

                <div class="dept-monogram">
                    CSUB
                </div>

                <div>

                    <span class="section-kicker">
                        Academic Department
                    </span>

                    <h1>
                        Department Professors
                    </h1>

                    <p>
                        Browse faculty members in this department.
                    </p>

                </div>

            </section>


            <div class="result-title">

                <h2>Professors</h2>

                <span>
                    <?= count($professors) ?>
                </span>

            </div>


            <div class="professor-list">

                <?php foreach ($professors as $professor): ?>

                    <article class="professor-card">

                        <div class="avatar">

                            <?= htmlspecialchars(
                                strtoupper(
                                    substr($professor['first_name'], 0, 1)
                                        .
                                        substr($professor['last_name'], 0, 1)
                                )
                            ) ?>

                        </div>


                        <div class="professor-info">

                            <a
                                class="card-title"
                                href="professorpage.php?id=<?= htmlspecialchars(
                                                                $professor['prof_id']
                                                            ) ?>">

                                <?= htmlspecialchars(
                                    $professor['first_name']
                                ) ?>

                                <?= htmlspecialchars(
                                    $professor['last_name']
                                ) ?>

                            </a>

                            <p class="muted">

                                <?= htmlspecialchars(
                                    $professor['title'] ?? ''
                                ) ?>

                            </p>

                        </div>


                        <a
                            class="button button-secondary"
                            href="professorpage.php?id=<?= htmlspecialchars(
                                                            $professor['prof_id']
                                                        ) ?>">
                            View Professor
                        </a>

                    </article>

                <?php endforeach; ?>

            </div>

        </main>

    <?php endif; ?>


    <?php include 'includes/footer.php'; ?>

</body>

</html>