<?php
// Ask for a professor or course to be added. PHP shows the form and collects
// the answers; Flask (flask_app/submissions.py) checks and saves them.
// Admins still approve requests on the Flask admin pages.
require_once 'config.php';
require_once 'includes/flask.php';

// Who is visiting, checked with Flask's /api/me. require_login() and
// require_admin() reuse this answer instead of asking Flask again.
$currentUser = chk_user();
require_login('request_professor.php');

$token = form_token();
$values = ['submission_type' => 'professor', 'prof_name' => '', 'class_code' => '', 'dept' => ''];
// request_professor.php?type=course (e.g. from the "No courses listed" popup)
// starts with "A course" chosen
if (($_GET['type'] ?? '') === 'course') {
    $values['submission_type'] = 'course';
}
$errors = [];

$options = flask_api('GET', '/submissions/options');
$departments = $options['data']['departments'] ?? [];
if ($options['status'] !== 200) {
    $errors = api_errors($options);
}

if ($_SERVER['REQUEST_METHOD'] === 'POST' && !$errors) {
    foreach ($values as $key => $_) {
        $value = $_POST[$key] ?? '';
        $values[$key] = is_string($value) ? trim($value) : '';
    }

    if (!form_token_valid()) {
        http_response_code(400);
        $errors = ['Your form expired. Please try again.'];
    } else {
        $result = flask_api('POST', '/submissions', $values);
        if ($result['status'] === 201) {
            header('Location: account.php?requested=1#requests', true, 303);
            exit;
        }
        if (flask_needs_login($result)) {
            header('Location: login.php?next=request_professor.php', true, 303);
            exit;
        }
        http_response_code($result['status'] === 0 ? 503 : 400);
        $errors = api_errors($result, "We couldn't send your request. Please try again.");
    }
}
?>
<!DOCTYPE html>
<html lang="en">

<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Request a Professor or Course | CSUB Rate Your Professor</title>
    <link rel="stylesheet" href="<?= htmlspecialchars(stylesheet_url()) ?>">
</head>

<body>
    <?php include 'includes/navbar.php'; ?>
    <main class="page auth-page">
        <section class="auth-card">
            <span class="section-kicker">Missing someone?</span>
            <h1>Request a professor or course</h1>
            <p class="muted form-intro">Can't find who or what you're looking for? Ask for it to be added.
                An admin will review your request.</p>

            <?php foreach ($errors as $error): ?>
                <p class="form-error" role="alert"><?= htmlspecialchars($error) ?></p>
            <?php endforeach; ?>

            <form method="POST" action="request_professor.php" class="stack-form">
                <input type="hidden" name="form_token" value="<?= htmlspecialchars($token) ?>">

                <fieldset class="choice-group">
                    <legend>What are you requesting?</legend>
                    <label><input type="radio" name="submission_type" value="professor"
                        <?= $values['submission_type'] !== 'course' ? 'checked' : '' ?>> A professor</label>
                    <label><input type="radio" name="submission_type" value="course"
                        <?= $values['submission_type'] === 'course' ? 'checked' : '' ?>> A course</label>
                </fieldset>

                <div id="prof-field" class="stack-form">
                    <label for="prof_name">Professor's full name</label>
                    <input id="prof_name" name="prof_name" maxlength="100" placeholder="Melissa Danforth"
                           value="<?= htmlspecialchars($values['prof_name']) ?>">
                </div>

                <div id="course-field" class="stack-form">
                    <label for="class_code">Course code</label>
                    <input id="class_code" name="class_code" maxlength="20" placeholder="CMPS 3420"
                           value="<?= htmlspecialchars($values['class_code']) ?>">
                </div>

                <label for="dept">Department</label>
                <select id="dept" name="dept">
                    <option value="">Not sure</option>
                    <?php foreach ($departments as $dept): ?>
                        <option value="<?= htmlspecialchars($dept['code']) ?>"
                            <?= $values['dept'] === $dept['code'] ? 'selected' : '' ?>>
                            <?= htmlspecialchars($dept['code'] . ' – ' . $dept['name']) ?>
                        </option>
                    <?php endforeach; ?>
                </select>

                <button type="submit" class="button button-primary">Send Request</button>
            </form>
        </section>
    </main>
    <?php include 'includes/footer.php'; ?>

    <script>
        // Show only the field for the chosen type. Without JavaScript both show,
        // and Flask ignores the one that doesn't apply.
        const radios = document.querySelectorAll('input[name="submission_type"]');
        function update() {
            const kind = document.querySelector('input[name="submission_type"]:checked').value;
            document.getElementById('prof-field').hidden = kind !== 'professor';
            document.getElementById('course-field').hidden = kind !== 'course';
        }
        radios.forEach(r => r.addEventListener('change', update));
        update();
    </script>
</body>

</html>
