-- Views shared by the PHP and Flask pages (they can SELECT from them
-- like tables). Load after tables.sql and data.sql. Safe to run again.
--
-- Only reviews whose content.status is 'visible' count, so hidden or removed
-- reviews never affect a professor's numbers.


-- v_professor_score: one row per professor, including those with no reviews.
--
--   score = (C*m + sum of ratings) / (C + n)
--
--   m  campus-wide average rating (all visible reviews)
--   n  this professor's number of visible reviews
--   C  prior weight: how many "average" reviews every professor starts with
--
-- With few reviews the score stays close to the campus average; as reviews
-- add up it moves toward the professor's own average. So one 5-star review
-- can't outrank forty 4.8s. This is the scalar Bayesian (Kalman) update: a
-- prior fused with n equally noisy measurements, where C is the ratio of the
-- measurement variance to the prior variance.
--
-- A professor with no visible reviews gets score = m, and NULL averages.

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
       -- C = 5. Change both 5s together to tune it.
       ROUND((5 * campus.m + COALESCE(pp.rating_sum, 0)) / (5 + pp.n), 3) AS score
FROM per_prof AS pp
CROSS JOIN campus;


-- v_professor_similarity: how alike two professors are, based on the tags
-- reviewers gave them. One row per ordered pair (A,B and B,A both appear).
--
-- Each professor is a vector with one entry per tag: how many visible
-- reviews applied that tag. Similarity is the cosine of the angle between
-- two vectors:
--
--   similarity = a.b / (|a| |b|)
--
-- Counts are never negative, so it is always between 0 and 1. 1 means the
-- same mix of tags; 0 means no tags in common. Cosine looks at the mix, not
-- the totals, so a professor with 40 reviews can still match one with 4.
--
-- Pairs with no tags in common (similarity 0) are left out, and so are
-- professors with no tags. A professor is never listed as similar to
-- themselves.
--
-- Top 3 matches for one professor:
--   SELECT other_prof_id, similarity FROM v_professor_similarity
--   WHERE prof_id = ? ORDER BY similarity DESC LIMIT 3;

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
