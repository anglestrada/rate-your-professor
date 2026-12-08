<?php
require_once 'config.php';
require_once 'includes/flask.php';
?>
<!DOCTYPE html>
<html lang="en">

<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Community Guidelines | CSUB Rate Your Professor</title>
    <link rel="stylesheet" href="<?= htmlspecialchars(stylesheet_url()) ?>">
</head>

<body>
    <?php include 'includes/navbar.php'; ?>
    <main class="page account-page">
        <section class="content-card guidelines">
            <span class="section-kicker">Before you post</span>
            <h1>Community Guidelines</h1>
            <p class="muted">Reviews are for helping other students choose a class. Keep them honest and about the course.</p>

            <h2>What to write</h2>
            <ul>
                <li>Only review a class you took with that professor.</li>
                <li>Talk about the teaching, workload, exams and grading.</li>
                <li>Say what worked for you and what didn't.</li>
            </ul>

            <h2>What gets removed</h2>
            <ul>
                <li>False information</li>
                <li>Harassment or personal attacks</li>
                <li>Off-topic posts and spam</li>
                <li>Private details about a professor or another student</li>
            </ul>

            <h2>Reporting</h2>
            <p>Use <strong>Report</strong> on any review or comment that breaks these rules. An admin looks at every report and can hide or remove the post. Accounts that keep breaking the rules can be suspended or banned.</p>
        </section>
    </main>
    <?php include 'includes/footer.php'; ?>
</body>

</html>
