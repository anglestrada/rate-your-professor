<?php
require_once 'config.php';
//chk_user();
$dept_id = filter_input(INPUT_GET, 'id', FILTER_VALIDATE_INT);
if (!$dept_id || $dept_id < 1) {
    http_response_code(400);
    exit("Invalid department id");
}
try {
    $dbh = get_pdo_connection();
    $query = $dbh->prepare("SELECT p.first_name, p.last_name, p.title, p.prof_id FROM professor AS p WHERE p.dept_id = ?");
} catch (PDOException $e) {
    echo "Connection failed: " . $e->getMessage();
    exit();
}
$query->execute([$dept_id]);
$professors = $query->fetchAll(PDO::FETCH_ASSOC);
if (!$professors) {
    http_response_code(404);
    exit("No professors found for this department");
}
?>
<!DOCTYPE html>
<html lang="en">

<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Professors</title>
    <link rel="stylesheet" href="../styles/style.css">
</head>

<body>
    <?php include 'includes/navbar.php'; ?>
    <main class="page">
        <div class="breadcrumb"><span><a href="index.php">Home</a><b>/</b></span><span>Department</span></div>
        <section class="department-banner">
            <div class="dept-monogram">CSUB</div>
            <div><span class="section-kicker">Academic Department</span>
                <h1>Department Professors</h1>
                <p>Browse faculty members in this department.</p>
            </div>
        </section>
        <div class="result-title">
            <h2>Professors</h2><span><?= count($professors) ?></span>
        </div>
        <div class="professor-list">
            <?php foreach ($professors as $professor): ?>
                <article class="professor-card">
                    <div class="avatar"><?= htmlspecialchars(strtoupper(substr($professor['first_name'], 0, 1) . substr($professor['last_name'], 0, 1))) ?></div>
                    <div class="professor-info"><a class="card-title" href="professorpage2.php?id=<?= htmlspecialchars($professor['prof_id']) ?>"><?= htmlspecialchars($professor['first_name']) ?> <?= htmlspecialchars($professor['last_name']) ?></a>
                        <p class="muted"><?= htmlspecialchars($professor['title'] ?? '') ?></p>
                    </div>
                    <a class="button button-secondary" href="professorpage2.php?id=<?= htmlspecialchars($professor['prof_id']) ?>">View Professor</a>
                </article>
            <?php endforeach; ?>
        </div>
    </main>
    <?php include 'includes/footer.php'; ?>
</body>

</html>