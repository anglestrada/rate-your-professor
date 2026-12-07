<?php
require_once 'config.php';
require_once 'includes/flask.php';

if (chk_user() !== null) {
    header('Location: index.php');
    exit;
}

$token = form_token();
$values = ['username' => '', 'email' => '', 'class_year' => ''];
$error = null;

// Flask owns the list so it always matches the users.class_year ENUM
$options = flask_api('GET', '/register/options');
$classYears = $options['data']['class_years'] ?? [];
if ($options['status'] !== 200) {
    $error = FLASK_OFFLINE;
}

if ($_SERVER['REQUEST_METHOD'] === 'POST' && $error === null) {
    foreach ($values as $key => $_) {
        $values[$key] = trim((string)($_POST[$key] ?? ''));
    }

    if (!form_token_valid()) {
        http_response_code(400);
        $error = 'Your form expired. Please try again.';
    } else {
        $result = flask_api('POST', '/register', $values + [
            'password' => (string)($_POST['password'] ?? ''),
            'confirm_password' => (string)($_POST['confirm_password'] ?? ''),
        ]);
        if ($result['status'] === 201) {
            header('Location: login.php?registered=1', true, 303);
            exit;
        }
        http_response_code($result['status'] === 0 ? 503 : 400);
        $error = $result['status'] === 0
            ? FLASK_OFFLINE
            : ($result['data']['error'] ?? 'Sign-up failed. Please try again.');
    }
}
?>
<!DOCTYPE html>
<html lang="en">

<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Sign Up | CSUB Rate Your Professor</title>
    <link rel="stylesheet" href="<?= htmlspecialchars(stylesheet_url()) ?>">
</head>

<body>
    <?php include 'includes/navbar.php'; ?>
    <main class="page auth-page">
        <section class="auth-card">
            <span class="section-kicker">Join CSUB Rate</span>
            <h1>Create an account</h1>

            <?php if ($error): ?>
                <p class="form-error" role="alert"><?= htmlspecialchars($error) ?></p>
            <?php endif; ?>

            <form method="POST" action="register.php" class="auth-form">
                <input type="hidden" name="form_token" value="<?= htmlspecialchars($token) ?>">

                <label for="username">Username</label>
                <input id="username" name="username" maxlength="30" required autocomplete="username"
                       value="<?= htmlspecialchars($values['username']) ?>">

                <label for="email">Email</label>
                <!-- Flask (registration_error() in flask_app/auth.py) makes the final check;
                     pattern only gives a quick hint in the browser -->
                <input id="email" name="email" type="email" required autocomplete="email"
                       placeholder="you@csub.edu"
                       pattern="[^@\s]+@[cC][sS][uU][bB]\.[eE][dD][uU]"
                       title="Use your CSUB email address, ending in @csub.edu"
                       aria-describedby="email-hint"
                       value="<?= htmlspecialchars($values['email']) ?>">
                <small id="email-hint" class="field-hint">Use your CSUB email address (ending in @csub.edu).</small>

                <label for="password">Password</label>
                <input id="password" name="password" type="password" minlength="12" required autocomplete="new-password">

                <label for="confirm_password">Confirm password</label>
                <input id="confirm_password" name="confirm_password" type="password" required autocomplete="new-password">

                <ul id="pw-rules" class="pw-rules">
                    <li data-rule="length">At least 12 characters</li>
                    <li data-rule="upper">An uppercase letter</li>
                    <li data-rule="digit">A number</li>
                    <li data-rule="special">A special character</li>
                    <li data-rule="match">Passwords match</li>
                </ul>

                <label for="class_year">Class year (optional)</label>
                <select id="class_year" name="class_year">
                    <option value="">Prefer not to say</option>
                    <?php foreach ($classYears as $year): ?>
                        <option value="<?= htmlspecialchars($year) ?>"
                            <?= $values['class_year'] === $year ? 'selected' : '' ?>><?= htmlspecialchars($year) ?></option>
                    <?php endforeach; ?>
                </select>

                <button type="submit" class="button button-primary">Sign Up</button>
            </form>

            <p class="auth-switch">Already have an account? <a href="login.php">Log in</a></p>
        </section>
    </main>
    <?php include 'includes/footer.php'; ?>

    <script>
        const pw = document.getElementById("password");
        const confirmPw = document.getElementById("confirm_password");

        // Same rules as registration_error() in flask_app/auth.py. Change both together.
        const rules = {
            length:  p => p.length >= 12,
            upper:   p => /[A-Z]/.test(p),
            digit:   p => /[0-9]/.test(p),
            special: p => /[!-\/:-@\[-`{-~]/.test(p),  // same characters as Python's string.punctuation
            match:   p => p !== "" && p === confirmPw.value,
        };

        function update() {
            for (const li of document.querySelectorAll("#pw-rules li")) {
                li.classList.toggle("ok", rules[li.dataset.rule](pw.value));
            }
        }

        pw.addEventListener("input", update);
        confirmPw.addEventListener("input", update);
    </script>
</body>

</html>
