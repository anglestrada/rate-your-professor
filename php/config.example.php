<?php
// Copy this file to config.php and fill in your own MariaDB login.
// config.php is gitignored, so your password never gets committed.
// Your MariaDB password is in ~/.my.cnf on Artemis.

define("DB_HOST", "localhost");
define("DB_NAME", "csubryp");
define("DB_USER", "your_artemis_username");
define("DB_PASSWORD", "your_mariadb_password");

// Port that run_flask.sh starts Flask on. Only change it if 5134 is taken.
// define("FLASK_PORT", 5134);

function get_pdo_connection() {
    $dsn = "mysql:host=" . DB_HOST . ";dbname=" . DB_NAME . ";charset=utf8mb4";
    return new PDO($dsn, DB_USER, DB_PASSWORD, [
        PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION,
        PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC,
    ]);
}
