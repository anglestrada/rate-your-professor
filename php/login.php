<?php
require_once 'config.php';
require_once 'includes/flask.php';

$next = safe_return_page($_POST['next'] ?? $_GET['next'] ?? null);
$token = form_token();
$username = '';
$error = null;
$notice = isset($_GET['registered']) ? 'Account created. You can log in now.' : null;

if (chk_user() !== null && $_SERVER['REQUEST_METHOD'] !== 'POST') {
    header('Location: ' . $next);
    exit;
}

if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    $username = trim((string)($_POST['username'] ?? ''));
    $password = (string)($_POST['password'] ?? '');

    if (!form_token_valid()) {
        http_response_code(400);
        $error = 'Your form expired. Please try again.';
    } else {
        $result = flask_api('POST', '/login', [
            'username' => $username,
            'password' => $password,
        ]);
        if ($result['status'] === 200) {
            clear_old_flask_cookie();
            session_regenerate_id(true);
            header('Location: ' . $next, true, 303);
            exit;
        }
        http_response_code($result['status'] === 0 ? 503 : 401);
        $error = $result['status'] === 0
            ? FLASK_OFFLINE
            : ($result['data']['error'] ?? 'Login failed. Please try again.');
    }
}
?>
<!DOCTYPE html>
<html lang="en">

<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Log In | CSUB Rate Your Professor</title>
    <link rel="stylesheet" href="<?= htmlspecialchars(stylesheet_url()) ?>">
</head>

<body>
    <?php include 'includes/navbar.php'; ?>
    <main class="page auth-page">
        <section class="auth-card">
            <span class="section-kicker">Welcome back</span>
            <h1>Log in</h1>

            <?php if ($notice): ?>
                <p class="form-notice"><?= htmlspecialchars($notice) ?></p>
            <?php endif; ?>
            <?php if ($error): ?>
                <p class="form-error" role="alert"><?= htmlspecialchars($error) ?></p>
            <?php endif; ?>

            <form method="POST" action="login.php" class="auth-form">
                <input type="hidden" name="form_token" value="<?= htmlspecialchars($token) ?>">
                <input type="hidden" name="next" value="<?= htmlspecialchars($next) ?>">

                <label for="username">Username</label>
                <input id="username" name="username" required autofocus autocomplete="username"
                       value="<?= htmlspecialchars($username) ?>">

                <label for="password">Password</label>
                <input id="password" name="password" type="password" required autocomplete="current-password">

                <button type="submit" class="button button-primary">Log In</button>
            </form>

            <p class="auth-switch">No account yet? <a href="register.php">Sign up</a></p>
        </section>
    </main>
    <?php include 'includes/footer.php'; ?>
</body>

</html>
