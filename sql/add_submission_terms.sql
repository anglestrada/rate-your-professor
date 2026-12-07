-- One-time change for an existing database (csubryp or your personal one).
-- Adds what course requests need to name a professor and the semesters
-- they taught it. tables.sql already has these for new databases.
--
--   mariadb csubryp < add_submission_terms.sql
--
-- Safe to run twice: it skips what's already there.

ALTER TABLE submission
    ADD COLUMN IF NOT EXISTS submitted_prof_id INT UNSIGNED NULL AFTER submitted_class_code;

-- The foreign key, only if it isn't there yet
SET @has_fk = (
    SELECT COUNT(*) FROM information_schema.TABLE_CONSTRAINTS
    WHERE CONSTRAINT_SCHEMA = DATABASE() AND TABLE_NAME = 'submission'
      AND CONSTRAINT_NAME = 'fk_submission_prof'
);
SET @sql = IF(@has_fk = 0,
    'ALTER TABLE submission ADD CONSTRAINT fk_submission_prof FOREIGN KEY (submitted_prof_id) REFERENCES professor (prof_id) ON DELETE SET NULL',
    'DO 0');
PREPARE add_fk FROM @sql;
EXECUTE add_fk;
DEALLOCATE PREPARE add_fk;

CREATE TABLE IF NOT EXISTS submission_term (
    submission_id  INT UNSIGNED NOT NULL,
    season         ENUM('Spring','Summer','Fall','Winter') NOT NULL,
    term_year      SMALLINT UNSIGNED NOT NULL,
    PRIMARY KEY (submission_id, season, term_year),
    CONSTRAINT fk_submission_term FOREIGN KEY (submission_id)
        REFERENCES submission (submission_id) ON DELETE CASCADE,
    CONSTRAINT chk_submission_term_year CHECK (term_year BETWEEN 1970 AND 2100)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
