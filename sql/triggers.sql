-- Triggers for csubryp. Safe to run again.

DROP TRIGGER IF EXISTS trg_review_before_insert;
DROP TRIGGER IF EXISTS trg_review_before_update;
DROP TRIGGER IF EXISTS trg_comment_before_insert;
DROP TRIGGER IF EXISTS trg_review_after_update;
DROP TRIGGER IF EXISTS trg_content_after_delete;

DELIMITER //

-- one review per user per section, and review_id must be a 'review' content row
CREATE TRIGGER trg_review_before_insert
BEFORE INSERT ON review
FOR EACH ROW
BEGIN
  DECLARE v_user INT UNSIGNED DEFAULT NULL;
  DECLARE v_type VARCHAR(10)  DEFAULT NULL;
  DECLARE v_section INT UNSIGNED DEFAULT NULL;

  SELECT user_id, content_type INTO v_user, v_type
  FROM content WHERE content_id = NEW.review_id;

  IF v_type IS NULL OR v_type <> 'review' THEN
    SIGNAL SQLSTATE '45000'
      SET MESSAGE_TEXT = 'review_id must point to content with content_type = review';
  END IF;

  -- Serialize checks for the destination section and read the latest rows.
  SELECT teaching_id INTO v_section FROM teaching
    WHERE teaching_id = NEW.teaching_id FOR UPDATE;

  IF EXISTS (SELECT 1
             FROM review r
             JOIN content c ON c.content_id = r.review_id
             WHERE r.teaching_id = NEW.teaching_id
               AND c.user_id = v_user LOCK IN SHARE MODE) THEN
    SIGNAL SQLSTATE '45000'
      SET MESSAGE_TEXT = 'This user already reviewed this section';
  END IF;
END //

CREATE TRIGGER trg_review_before_update
BEFORE UPDATE ON review
FOR EACH ROW
BEGIN
  DECLARE v_user INT UNSIGNED DEFAULT NULL;
  DECLARE v_section INT UNSIGNED DEFAULT NULL;

  -- Allow edits within the same section, including to older seeded reviews.
  IF OLD.teaching_id <> NEW.teaching_id THEN
    SELECT user_id INTO v_user FROM content WHERE content_id = NEW.review_id;
    SELECT teaching_id INTO v_section FROM teaching
      WHERE teaching_id = NEW.teaching_id FOR UPDATE;

    IF EXISTS (SELECT 1
               FROM review r
               JOIN content c ON c.content_id = r.review_id
               WHERE r.teaching_id = NEW.teaching_id
                 AND c.user_id = v_user
                 AND r.review_id <> OLD.review_id LOCK IN SHARE MODE) THEN
      SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'This user already reviewed this section';
    END IF;
  END IF;
END //

CREATE TRIGGER trg_comment_before_insert
BEFORE INSERT ON comment
FOR EACH ROW
BEGIN
  DECLARE v_type VARCHAR(10) DEFAULT NULL;

  SELECT content_type INTO v_type FROM content WHERE content_id = NEW.comment_id;

  IF v_type IS NULL OR v_type <> 'comment' THEN
    SIGNAL SQLSTATE '45000'
      SET MESSAGE_TEXT = 'comment_id must point to content with content_type = comment';
  END IF;
END //

-- keeps the old rating and difficulty when a review is edited
CREATE TRIGGER trg_review_after_update
AFTER UPDATE ON review
FOR EACH ROW
BEGIN
  IF NOT (OLD.rating <=> NEW.rating AND OLD.difficulty <=> NEW.difficulty) THEN
    INSERT INTO review_history
      (review_id, old_rating, old_difficulty, new_rating, new_difficulty, changed_by)
    VALUES
      (OLD.review_id, OLD.rating, OLD.difficulty, NEW.rating, NEW.difficulty, CURRENT_USER());
  END IF;
END //

-- keeps a copy of every deleted review and comment
CREATE TRIGGER trg_content_after_delete
AFTER DELETE ON content
FOR EACH ROW
BEGIN
  INSERT INTO deleted_content
    (content_id, user_id, content_type, body, created_at, status, deleted_by)
  VALUES
    (OLD.content_id, OLD.user_id, OLD.content_type, OLD.body, OLD.created_at,
     OLD.status, CURRENT_USER());
END //

DELIMITER ;
