<?php
// A simple full page for errors like "Admins only" or "Review not found".
// Uses $title and, if set, $message.
$message ??= 'You need an admin account to see this page.';
?>
<!DOCTYPE html>
<html lang="en">

<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title><?= htmlspecialchars($title) ?> | CSUB Rate Your Professor</title>
    <link rel="stylesheet" href="<?= htmlspecialchars(stylesheet_url()) ?>">
</head>

<body>
    <?php include __DIR__ . '/navbar.php'; ?>
    <main class="page auth-page">
        <section class="auth-card">
            <h1><?= htmlspecialchars($title) ?></h1>
            <p class="muted"><?= htmlspecialchars($message) ?></p>
            <p class="auth-switch"><a href="index.php">Back to home</a></p>
        </section>
    </main>
    <?php include __DIR__ . '/footer.php'; ?>
</body>

</html>
