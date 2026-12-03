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
