-- Stored procedures for csubryp. Safe to run again.

DROP PROCEDURE IF EXISTS sp_add_comment;
DROP PROCEDURE IF EXISTS sp_update_comment;
DROP PROCEDURE IF EXISTS sp_delete_comment;
DROP PROCEDURE IF EXISTS sp_avg_reviews_per_user;

DELIMITER //

CREATE PROCEDURE sp_add_comment(
    IN  p_user_id            INT UNSIGNED,
    IN  p_review_id          INT UNSIGNED,
    IN  p_parent_comment_id  INT UNSIGNED,
    IN  p_body               TEXT,
    OUT p_comment_id         INT UNSIGNED)
BEGIN
  DECLARE v_status         VARCHAR(10)  DEFAULT NULL;
  DECLARE v_parent_review  INT UNSIGNED DEFAULT NULL;
  DECLARE EXIT HANDLER FOR SQLEXCEPTION
  BEGIN
    ROLLBACK;
    RESIGNAL;
  END;

  SELECT user_status INTO v_status FROM users WHERE user_id = p_user_id;
  IF v_status IS NULL OR v_status <> 'active' THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Only active users can comment';
  END IF;

  IF NOT EXISTS (SELECT 1 FROM review WHERE review_id = p_review_id) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Review not found';
  END IF;

  IF p_body IS NULL OR TRIM(p_body) = '' THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Comment cannot be empty';
  END IF;

  IF p_parent_comment_id IS NOT NULL THEN
    SELECT review_id INTO v_parent_review
    FROM comment WHERE comment_id = p_parent_comment_id;
    IF v_parent_review IS NULL OR v_parent_review <> p_review_id THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Parent comment is not part of this review';
    END IF;
  END IF;

  START TRANSACTION;
  INSERT INTO content (user_id, content_type, body)
  VALUES (p_user_id, 'comment', p_body);
  SET p_comment_id = LAST_INSERT_ID();
  INSERT INTO comment (comment_id, review_id, parent_comment_id)
  VALUES (p_comment_id, p_review_id, p_parent_comment_id);
  COMMIT;
END //

CREATE PROCEDURE sp_update_comment(
    IN p_comment_id  INT UNSIGNED,
    IN p_user_id     INT UNSIGNED,
    IN p_new_body    TEXT)
BEGIN
  DECLARE v_owner INT UNSIGNED DEFAULT NULL;
  DECLARE EXIT HANDLER FOR SQLEXCEPTION
  BEGIN
    ROLLBACK;
    RESIGNAL;
  END;

  SELECT user_id INTO v_owner
  FROM content WHERE content_id = p_comment_id AND content_type = 'comment';
  IF v_owner IS NULL THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Comment not found';
  END IF;

  IF v_owner <> p_user_id THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Only the author can edit this comment';
  END IF;

  IF p_new_body IS NULL OR TRIM(p_new_body) = '' THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Comment cannot be empty';
  END IF;

  START TRANSACTION;
  UPDATE content SET body = p_new_body WHERE content_id = p_comment_id;
  COMMIT;

  SELECT content_id, user_id, body, created_at, status
  FROM content WHERE content_id = p_comment_id;
END //

-- replies to the deleted comment move up to its parent
CREATE PROCEDURE sp_delete_comment(
    IN p_comment_id  INT UNSIGNED,
    IN p_user_id     INT UNSIGNED)
BEGIN
  DECLARE v_owner      INT UNSIGNED DEFAULT NULL;
  DECLARE v_parent     INT UNSIGNED DEFAULT NULL;
  DECLARE v_user_type  VARCHAR(10)  DEFAULT NULL;
  DECLARE EXIT HANDLER FOR SQLEXCEPTION
  BEGIN
    ROLLBACK;
    RESIGNAL;
  END;

  SELECT user_id INTO v_owner
  FROM content WHERE content_id = p_comment_id AND content_type = 'comment';
  IF v_owner IS NULL THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Comment not found';
  END IF;

  SELECT user_type INTO v_user_type FROM users WHERE user_id = p_user_id;
  IF v_owner <> p_user_id AND (v_user_type IS NULL OR v_user_type <> 'admin') THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Only the author or an admin can delete this comment';
  END IF;

  SELECT parent_comment_id INTO v_parent FROM comment WHERE comment_id = p_comment_id;

  START TRANSACTION;
  UPDATE comment SET parent_comment_id = v_parent WHERE parent_comment_id = p_comment_id;
  DELETE FROM content WHERE content_id = p_comment_id;
  COMMIT;
END //

CREATE PROCEDURE sp_avg_reviews_per_user(IN p_year SMALLINT UNSIGNED)
BEGIN
  DECLARE v_start DATE;
  DECLARE v_end   DATE;
  SET v_start = MAKEDATE(p_year, 1);
  SET v_end   = MAKEDATE(p_year + 1, 1);

  SELECT p_year AS calendar_year,
         COUNT(*) AS total_reviews,
         COUNT(DISTINCT c.user_id) AS active_reviewers,
         ROUND(COUNT(*) / COUNT(DISTINCT c.user_id), 2) AS avg_per_reviewer,
         ROUND(COUNT(*) / (SELECT COUNT(*) FROM users WHERE created_at < v_end), 2) AS avg_per_account
  FROM content c
  WHERE c.content_type = 'review'
    AND c.created_at >= v_start
    AND c.created_at <  v_end;
END //

DELIMITER ;
