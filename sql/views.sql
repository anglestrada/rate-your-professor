-- Shared views for the PHP and Flask pages. Safe to run again.
-- Only visible reviews count.

-- score = (C*m + sum of ratings) / (C + n), C = 5
-- m = campus average rating, n = this professor's review count.
-- Pulls professors with few reviews toward the campus average.
CREATE OR REPLACE VIEW v_professor_score AS
WITH visible_review AS (
    SELECT t.prof_id, r.rating, r.difficulty
    FROM review   AS r
    JOIN content  AS c ON c.content_id  = r.review_id
    JOIN teaching AS t ON t.teaching_id = r.teaching_id
    WHERE c.status = 'visible'
),
campus AS (
    SELECT AVG(rating) AS m
    FROM visible_review
),
per_prof AS (
    SELECT p.prof_id,
           COUNT(vr.rating)   AS n,
           SUM(vr.rating)     AS rating_sum,
           AVG(vr.rating)     AS avg_rating,
           AVG(vr.difficulty) AS avg_difficulty
    FROM professor AS p
    LEFT JOIN visible_review AS vr ON vr.prof_id = p.prof_id
    GROUP BY p.prof_id
)
SELECT pp.prof_id,
       pp.n                        AS review_count,
       ROUND(pp.avg_rating, 2)     AS avg_rating,
       ROUND(pp.avg_difficulty, 2) AS avg_difficulty,
       ROUND((5 * campus.m + COALESCE(pp.rating_sum, 0)) / (5 + pp.n), 3) AS score
FROM per_prof AS pp
CROSS JOIN campus;

-- cosine similarity of tag counts: a.b / (|a| |b|), 0 to 1.
-- Pairs with no shared tags are left out.
CREATE OR REPLACE VIEW v_professor_similarity AS
WITH tag_count AS (
    SELECT t.prof_id, rt.tag_id, COUNT(*) AS cnt
    FROM review_tag AS rt
    JOIN review     AS r ON r.review_id   = rt.review_id
    JOIN content    AS c ON c.content_id  = r.review_id
    JOIN teaching   AS t ON t.teaching_id = r.teaching_id
    WHERE c.status = 'visible'
    GROUP BY t.prof_id, rt.tag_id
),
norm AS (
    SELECT prof_id, SQRT(SUM(cnt * cnt)) AS len
    FROM tag_count
    GROUP BY prof_id
),
dot AS (
    SELECT a.prof_id, b.prof_id AS other_prof_id, SUM(a.cnt * b.cnt) AS ab
    FROM tag_count AS a
    JOIN tag_count AS b ON b.tag_id = a.tag_id AND b.prof_id <> a.prof_id
    GROUP BY a.prof_id, b.prof_id
)
SELECT d.prof_id,
       d.other_prof_id,
       ROUND(d.ab / (na.len * nb.len), 3) AS similarity
FROM dot  AS d
JOIN norm AS na ON na.prof_id = d.prof_id
JOIN norm AS nb ON nb.prof_id = d.other_prof_id;

-- one row per professor: department, visible review count and averages
CREATE OR REPLACE VIEW professor_rating_summary AS
SELECT p.prof_id,
       CONCAT(p.first_name, ' ', p.last_name) AS professor,
       d.code AS dept,
       COUNT(c.content_id) AS num_reviews,
       ROUND(AVG(r.rating), 2) AS avg_rating,
       ROUND(AVG(r.difficulty), 2) AS avg_difficulty,
       ROUND(100 * AVG(r.would_retake), 0) AS pct_would_retake
FROM professor p
JOIN department d    ON d.dept_id = p.dept_id
LEFT JOIN teaching t ON t.prof_id = p.prof_id
LEFT JOIN (review r
           JOIN content c ON c.content_id = r.review_id
                         AND c.status = 'visible')
       ON r.teaching_id = t.teaching_id
GROUP BY p.prof_id, p.first_name, p.last_name, d.code;

-- one row per visible review with everything a review card shows
CREATE OR REPLACE VIEW visible_review_detail AS
SELECT r.review_id,
       t.prof_id,
       CONCAT(p.first_name, ' ', p.last_name) AS professor,
       CONCAT(co.subject, ' ', co.course_number) AS course,
       CONCAT(te.season, ' ', te.term_year) AS term,
       u.username AS author,
       r.rating,
       r.difficulty,
       r.grade,
       r.would_retake,
       c.body,
       c.created_at,
       (SELECT COALESCE(SUM(v.value), 0)
          FROM vote v WHERE v.content_id = c.content_id) AS net_votes,
       (SELECT GROUP_CONCAT(tg.label ORDER BY tg.label SEPARATOR ', ')
          FROM review_tag rt JOIN tag tg ON tg.tag_id = rt.tag_id
         WHERE rt.review_id = r.review_id) AS tags
FROM review r
JOIN content c   ON c.content_id = r.review_id
JOIN users u     ON u.user_id = c.user_id
JOIN teaching t  ON t.teaching_id = r.teaching_id
JOIN professor p ON p.prof_id = t.prof_id
JOIN course co   ON co.course_id = t.course_id
JOIN term te     ON te.term_id = t.term_id
WHERE c.status = 'visible';

-- one row per piece of content with unresolved reports
CREATE OR REPLACE VIEW open_report_queue AS
SELECT c.content_id,
       c.content_type,
       c.status,
       u.username AS author,
       c.body,
       COUNT(rp.report_id) AS open_reports,
       GROUP_CONCAT(DISTINCT rp.reason ORDER BY rp.reason SEPARATOR ', ') AS reasons,
       MIN(rp.created_at) AS first_reported
FROM report rp
JOIN content c ON c.content_id = rp.content_id
JOIN users u   ON u.user_id = c.user_id
WHERE rp.resolved_at IS NULL
GROUP BY c.content_id, c.content_type, c.status, u.username, c.body;

-- one row per department: professors, visible review count and averages
CREATE OR REPLACE VIEW v_department_rating AS
SELECT d.dept_id,
       d.code,
       d.dept_name,
       COUNT(DISTINCT p.prof_id) AS professors,
       COUNT(c.content_id) AS num_reviews,
       ROUND(AVG(r.rating), 2) AS avg_rating,
       ROUND(AVG(r.difficulty), 2) AS avg_difficulty,
       ROUND(100 * AVG(r.would_retake), 0) AS pct_would_retake
FROM department d
LEFT JOIN professor p ON p.dept_id = d.dept_id
LEFT JOIN teaching t  ON t.prof_id = p.prof_id
LEFT JOIN (review r
           JOIN content c ON c.content_id = r.review_id
                         AND c.status = 'visible')
       ON r.teaching_id = t.teaching_id
GROUP BY d.dept_id, d.code, d.dept_name;
