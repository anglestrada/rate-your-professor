<?php
// Ask for a professor or course to be added. PHP shows the form and collects
// the answers; Flask (flask_app/submissions.py) checks and saves them.
// Admins approve requests on admin_requests.php.
//
// request_professor.php?type=course&prof=N asks for a course for professor N
// (the "No courses listed" popup sends people here when something needs
// fixing). That kind of request also lists the semesters N taught it.
require_once 'config.php';
require_once 'includes/flask.php';

// Who is visiting, checked with Flask's /api/me. require_login() and
// require_admin() reuse this answer instead of asking Flask again.
$currentUser = chk_user();

// The professor a course request is for, if any (?prof=N, or prof_id when posted)
$profId = filter_input(INPUT_POST, 'prof_id', FILTER_VALIDATE_INT)
    ?: filter_input(INPUT_GET, 'prof', FILTER_VALIDATE_INT) ?: null;
$pageUrl = 'request_professor.php' . ($profId ? '?type=course&prof=' . $profId : '');
require_login($pageUrl);

$professor = null;
if ($profId) {
    try {
        $query = get_pdo_connection()->prepare("
            SELECT p.prof_id, p.first_name, p.last_name, d.code AS dept_code
            FROM professor AS p
            JOIN department AS d ON p.dept_id = d.dept_id
            WHERE p.prof_id = ?
        ");
        $query->execute([$profId]);
        $professor = $query->fetch(PDO::FETCH_ASSOC) ?: null;
    } catch (PDOException $e) {
        error_log($e->getMessage());
    }
    if ($professor === null) {
        show_message_page(404, 'Professor not found', "That professor doesn't exist.");
    }
}

// From a professor's page the course must already be on the site; these
// fill the suggestion list. Flask checks again when the request is sent.
$addableCourses = [];
if ($professor) {
    try {
        $query = get_pdo_connection()->prepare("
            SELECT c.subject, c.course_number, c.title
            FROM course AS c
            WHERE NOT EXISTS (
                SELECT 1 FROM teaching AS t
                WHERE t.course_id = c.course_id AND t.prof_id = ?
            )
            ORDER BY c.subject, c.course_number
        ");
        $query->execute([$professor['prof_id']]);
        $addableCourses = $query->fetchAll(PDO::FETCH_ASSOC);
    } catch (PDOException $e) {
        error_log($e->getMessage());
    }
}
$professorName = $professor ? $professor['first_name'] . ' ' . $professor['last_name'] : null;

$token = form_token();
$values = ['submission_type' => 'professor', 'prof_name' => '', 'class_code' => '', 'dept' => ''];
// request_professor.php?type=course (e.g. from the "No courses listed" popup)
// starts with "A course" chosen
if (($_GET['type'] ?? '') === 'course' || $professor) {
    $values['submission_type'] = 'course';
}
if ($professor) {
    $values['dept'] = $professor['dept_code'];
}
$semesters = [];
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
    if ($professor) {
        // A course for this professor, with the semesters they taught it
        $values['submission_type'] = 'course';
        // "Fall 2025, spring 2026" -> one entry per semester; Flask checks each one
        $rawTerms = $_POST['terms'] ?? '';
        $semesters = is_string($rawTerms)
            ? array_values(array_filter(array_map('trim', preg_split('/[,;\n]+/', $rawTerms)), 'strlen'))
            : [];
    }

    if (!form_token_valid()) {
        http_response_code(400);
        $errors = ['Your form expired. Please try again.'];
    } else {
        $request = $values;
        if ($professor) {
            $request['prof_id'] = (int)$professor['prof_id'];
            $request['terms'] = $semesters;
        }
        $result = flask_api('POST', '/submissions', $request);
        if ($result['status'] === 201) {
            if ($professor) {
                flash_message('Request sent. An admin will review it and add the course to '
                    . $professorName . '.');
                header('Location: professorpage.php?id=' . (int)$professor['prof_id'], true, 303);
            } else {
                header('Location: account.php?requested=1#requests', true, 303);
            }
            exit;
        }
        if (flask_needs_login($result)) {
            header('Location: login.php?next=' . urlencode($pageUrl), true, 303);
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
            <?php if ($professor): ?>
                <span class="section-kicker">Request a course</span>
                <h1>Add a course for <?= htmlspecialchars($professorName) ?></h1>
                <p class="muted form-intro">Tell us the course and the semesters <?= htmlspecialchars($professorName) ?>
                    taught it. An admin will review your request.</p>
            <?php else: ?>
                <span class="section-kicker">Missing someone?</span>
                <h1>Request a professor or course</h1>
                <p class="muted form-intro">Can't find who or what you're looking for? Ask for it to be added.
                    An admin will review your request.</p>
            <?php endif; ?>

            <?php foreach ($errors as $error): ?>
                <p class="form-error" role="alert"><?= htmlspecialchars($error) ?></p>
            <?php endforeach; ?>

            <form method="POST" action="<?= htmlspecialchars($pageUrl) ?>" class="stack-form">
                <input type="hidden" name="form_token" value="<?= htmlspecialchars($token) ?>">

                <?php if ($professor): ?>
                    <input type="hidden" name="prof_id" value="<?= (int)$professor['prof_id'] ?>">
                    <input type="hidden" name="submission_type" value="course">
                <?php else: ?>
                <fieldset class="choice-group">
                    <legend>What are you requesting?</legend>
                    <label><input type="radio" name="submission_type" value="professor"
                        <?= $values['submission_type'] !== 'course' ? 'checked' : '' ?>> A professor</label>
                    <label><input type="radio" name="submission_type" value="course"
                        <?= $values['submission_type'] === 'course' ? 'checked' : '' ?>> A course</label>
                </fieldset>
                <?php endif; ?>

                <div id="prof-field" class="stack-form"<?= $professor ? ' hidden' : '' ?>>
                    <label for="prof_name">Professor's full name</label>
                    <input id="prof_name" name="prof_name" maxlength="100" placeholder="Melissa Danforth"
                           value="<?= htmlspecialchars($values['prof_name']) ?>">
                </div>

                <div id="course-field" class="stack-form">
                    <label for="class_code">Course code</label>
                    <input id="class_code" name="class_code" maxlength="20" placeholder="CMPS 3420"
                           aria-describedby="class-code-hint"
                           <?= $professor ? 'list="addable-courses" autocomplete="off" required' : '' ?>
                           value="<?= htmlspecialchars($values['class_code']) ?>">
                    <?php if ($professor): ?>
                        <datalist id="addable-courses">
                            <?php foreach ($addableCourses as $course): ?>
                                <option value="<?= htmlspecialchars($course['subject'] . ' ' . $course['course_number']) ?>">
                                    <?= htmlspecialchars($course['title']) ?>
                                </option>
                            <?php endforeach; ?>
                        </datalist>
                        <small id="class-code-hint" class="field-hint">Choose a course that's already on the site.</small>
                    <?php else: ?>
                        <small id="class-code-hint" class="field-hint">Only for courses that aren't on the site yet.
                            To add an existing course to a professor, open their page and choose
                            <strong>Add a Course</strong>.</small>
                    <?php endif; ?>
                    <?php if ($professor): ?>
                        <label for="request-terms">Semesters taught</label>
                        <input id="request-terms" name="terms" maxlength="400" required autocomplete="off"
                               placeholder="Fall 2025, Spring 2026" aria-describedby="request-terms-hint"
                               value="<?= htmlspecialchars(implode(', ', $semesters)) ?>">
                        <small id="request-terms-hint" class="field-hint">Separate semesters with commas, like
                            <em>Fall 2025, Spring 2026</em>.</small>
                    <?php endif; ?>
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
            const chosen = document.querySelector('input[name="submission_type"]:checked, input[type="hidden"][name="submission_type"]');
            const kind = chosen ? chosen.value : 'professor';
            document.getElementById('prof-field').hidden = kind !== 'professor';
            document.getElementById('course-field').hidden = kind !== 'course';
        }
        radios.forEach(r => r.addEventListener('change', update));
        update();
    </script>
</body>

</html>
