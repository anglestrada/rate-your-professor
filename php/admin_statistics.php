<?php
require_once 'config.php';
require_once 'includes/flask.php';

$currentUser = chk_user();
require_admin('admin_statistics.php');

$result = flask_api('GET', '/admin/statistics');
if (flask_needs_login($result)) {
    header('Location: login.php?next=admin_statistics.php', true, 303);
    exit;
}
$reports = $result['data']['reports'] ?? [];
$error = $result['status'] === 200 ? null : api_errors($result)[0];

$csv = (string)($_GET['csv'] ?? '');
if ($csv !== '' && $error === null) {
    foreach ($reports as $report) {
        if ($report['name'] === $csv) {
            $filename = 'ryp-' . $report['name'] . '-' . date('Y-m-d') . '.csv';
            header('Content-Type: text/csv; charset=utf-8');
            header('Content-Disposition: attachment; filename="' . $filename . '"');
            $out = fopen('php://output', 'w');
            fputcsv($out, $report['headers'], ',', '"', '');
            foreach ($report['rows'] as $row) {
                fputcsv($out, $row, ',', '"', '');
            }
            fclose($out);
            exit;
        }
    }
    show_message_page(404, 'Report not found', 'There is no report with that name.');
}
?>
<!DOCTYPE html>
<html lang="en">

<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Site Report | CSUB Rate Your Professor</title>
    <link rel="stylesheet" href="<?= htmlspecialchars(stylesheet_url()) ?>">
</head>

<body>
    <?php include 'includes/navbar.php'; ?>
    <main class="page admin-page">
        <div class="directory-head">
            <div><span class="section-kicker">Admin</span>
                <h1>Site Report</h1>
                <p>CSUB Rate Your Professor · <?= date('F d, Y') ?> · visible reviews only</p>
            </div>
        </div>

        <?php if ($error !== null): ?>
            <p class="form-error" role="alert"><?= htmlspecialchars($error) ?></p>
        <?php else: ?>
            <div class="report-tools no-print">
                <button type="button" class="button button-primary" id="print-report">Print or save as PDF</button>
                <input type="search" id="report-filter" placeholder="Filter rows" aria-label="Filter rows">
            </div>
            <p class="empty-state" id="report-empty" hidden>No rows match.</p>

            <?php foreach ($reports as $report): ?>
                <section class="report-section">
                    <h2><?= htmlspecialchars($report['title']) ?></h2>
                    <?php if (!$report['rows']): ?>
                        <p class="empty-state">No data yet.</p>
                    <?php else: ?>
                        <div class="admin-table-wrap">
                            <table class="admin-table sortable">
                                <thead>
                                    <tr>
                                        <?php foreach ($report['headers'] as $i => $header): ?>
                                            <th<?= is_numeric($report['rows'][0][$i]) ? ' class="num"' : '' ?>><?= htmlspecialchars($header) ?></th>
                                        <?php endforeach; ?>
                                    </tr>
                                </thead>
                                <tbody>
                                    <?php foreach ($report['rows'] as $row): ?>
                                        <tr>
                                            <?php foreach ($row as $i => $cell): ?>
                                                <?php if ($cell === null): ?>
                                                    <td class="num">–</td>
                                                <?php elseif (is_numeric($cell)): ?>
                                                    <td class="num">
                                                        <?= htmlspecialchars((string)$cell) ?>
                                                        <?php if ($report['headers'][$i] === 'Avg rating'): ?>
                                                            <span class="rating-track"><span class="rating-bar" style="width: <?= (float)$cell * 20 ?>%"></span></span>
                                                        <?php endif; ?>
                                                    </td>
                                                <?php else: ?>
                                                    <td><?= htmlspecialchars((string)$cell) ?></td>
                                                <?php endif; ?>
                                            <?php endforeach; ?>
                                        </tr>
                                    <?php endforeach; ?>
                                </tbody>
                            </table>
                        </div>
                        <p class="no-print"><a href="admin_statistics.php?csv=<?= urlencode($report['name']) ?>">Download CSV</a></p>
                    <?php endif; ?>
                </section>
            <?php endforeach; ?>
        <?php endif; ?>
    </main>
    <?php include 'includes/footer.php'; ?>

    <script>
        var printButton = document.getElementById("print-report");
        if (printButton) {
            printButton.addEventListener("click", function () {
                window.print();
            });

            document.getElementById("report-filter").addEventListener("input", function () {
                var text = this.value.toLowerCase();
                var shown = 0;
                document.querySelectorAll(".report-section").forEach(function (section) {
                    var rows = section.querySelectorAll(".sortable tbody tr");
                    var matches = 0;
                    rows.forEach(function (row) {
                        row.hidden = row.textContent.toLowerCase().indexOf(text) === -1;
                        if (!row.hidden) { matches++; }
                    });
                    section.hidden = rows.length > 0 && matches === 0;
                    shown += matches;
                });
                document.getElementById("report-empty").hidden = shown > 0;
            });

            document.querySelectorAll(".sortable th").forEach(function (th) {
                th.addEventListener("click", function () {
                    var body = th.closest("table").tBodies[0];
                    var column = th.cellIndex;
                    var down = th.dataset.dir ? th.dataset.dir !== "down" : th.classList.contains("num");
                    var rows = Array.from(body.rows);
                    rows.sort(function (a, b) {
                        var x = a.cells[column].textContent.trim();
                        var y = b.cells[column].textContent.trim();
                        var nx = parseFloat(x), ny = parseFloat(y);
                        var order = isNaN(nx) || isNaN(ny) ? x.localeCompare(y) : nx - ny;
                        return down ? -order : order;
                    });
                    th.parentNode.querySelectorAll("th").forEach(function (other) {
                        delete other.dataset.dir;
                    });
                    th.dataset.dir = down ? "down" : "up";
                    rows.forEach(function (row) { body.appendChild(row); });
                });
            });
        }
    </script>
</body>

</html>
