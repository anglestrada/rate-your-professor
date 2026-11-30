-- Ranking views, shared by the PHP and Flask pages (they can SELECT from them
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
