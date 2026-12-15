CREATE TABLE users (
	id INTEGER NOT NULL, 
	net_id VARCHAR(8), 
	student_id VARCHAR(16), 
	email VARCHAR(254), 
	first_name VARCHAR(100), 
	last_name VARCHAR(100), 
	role VARCHAR(16) DEFAULT 'guest' NOT NULL, 
	created_at DATETIME NOT NULL, 
	last_login_at DATETIME, 
	CONSTRAINT pk_users PRIMARY KEY (id), 
	CONSTRAINT ck_users_has_identifier CHECK (net_id IS NOT NULL OR email IS NOT NULL OR student_id IS NOT NULL), 
	CONSTRAINT ck_users_net_id_format CHECK (net_id IS NULL OR net_id GLOB '[a-z][a-z][a-z][0-9][0-9][0-9][0-9][0-9]'), 
	CONSTRAINT ck_users_logged_in_has_net_id CHECK (last_login_at IS NULL OR net_id IS NOT NULL), 
	CONSTRAINT ck_users_role CHECK (role IN ('admin', 'instructor', 'ta', 'student', 'guest')), 
	CONSTRAINT ck_users_email_lower CHECK (email IS NULL OR email = lower(email)), 
	CONSTRAINT uq_users_net_id UNIQUE (net_id), 
	CONSTRAINT uq_users_student_id UNIQUE (student_id), 
	CONSTRAINT uq_users_email UNIQUE (email)
);

CREATE TABLE courses (
	id INTEGER NOT NULL, 
	term VARCHAR(32) NOT NULL, 
	subject VARCHAR(16) NOT NULL, 
	catalog VARCHAR(16) NOT NULL, 
	title VARCHAR(200) NOT NULL, 
	join_code VARCHAR(16), 
	points_participation FLOAT NOT NULL, 
	created_by INTEGER, 
	created_at DATETIME NOT NULL, 
	archived_at DATETIME, 
	text_size INTEGER DEFAULT '100' NOT NULL, 
	CONSTRAINT pk_courses PRIMARY KEY (id), 
	CONSTRAINT uq_courses_term_subject_catalog UNIQUE (title, instructor_id, term, subject, catalog), 
	CONSTRAINT ck_courses_points_nonneg CHECK (points_participation >= 0), 
	CONSTRAINT ck_courses_text_size CHECK (text_size IN (100, 125, 150, 200)), 
	CONSTRAINT uq_courses_join_code UNIQUE (join_code), 
	CONSTRAINT fk_courses_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL
);

CREATE TABLE media (
	id INTEGER NOT NULL, 
	sha256 VARCHAR(64) NOT NULL, 
	file_path VARCHAR(500) NOT NULL, 
	mime_type VARCHAR(100) NOT NULL, 
	size_bytes INTEGER, 
	uploaded_by INTEGER, 
	created_at DATETIME NOT NULL, 
	CONSTRAINT pk_media PRIMARY KEY (id), 
	CONSTRAINT ck_media_image_only CHECK (mime_type LIKE 'image/%'), 
	CONSTRAINT uq_media_sha256 UNIQUE (sha256), 
	CONSTRAINT fk_media_uploaded_by_users FOREIGN KEY(uploaded_by) REFERENCES users (id) ON DELETE SET NULL
);

CREATE TABLE course_instructors (
	course_id INTEGER NOT NULL, 
	user_id INTEGER NOT NULL, 
	role VARCHAR(16) NOT NULL, 
	added_at DATETIME NOT NULL, 
	CONSTRAINT pk_course_instructors PRIMARY KEY (course_id, user_id), 
	CONSTRAINT ck_course_instructors_role CHECK (role IN ('owner', 'instructor', 'ta')), 
	CONSTRAINT fk_course_instructors_course_id_courses FOREIGN KEY(course_id) REFERENCES courses (id) ON DELETE CASCADE, 
	CONSTRAINT fk_course_instructors_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE TABLE enrollments (
	course_id INTEGER NOT NULL, 
	user_id INTEGER NOT NULL, 
	section VARCHAR(16), 
	source VARCHAR(16) NOT NULL, 
	status VARCHAR(16) NOT NULL, 
	added_at DATETIME NOT NULL, 
	CONSTRAINT pk_enrollments PRIMARY KEY (course_id, user_id), 
	CONSTRAINT ck_enrollments_source CHECK (source IN ('import', 'manual', 'self')), 
	CONSTRAINT ck_enrollments_status CHECK (status IN ('active', 'dropped')), 
	CONSTRAINT fk_enrollments_course_id_courses FOREIGN KEY(course_id) REFERENCES courses (id) ON DELETE CASCADE, 
	CONSTRAINT fk_enrollments_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE TABLE question_banks (
	id INTEGER NOT NULL, 
	owner_id INTEGER NOT NULL, 
	course_id INTEGER, 
	name VARCHAR(200) NOT NULL, 
	description TEXT, 
	created_at DATETIME NOT NULL, 
	CONSTRAINT pk_question_banks PRIMARY KEY (id), 
	CONSTRAINT fk_question_banks_owner_id_users FOREIGN KEY(owner_id) REFERENCES users (id) ON DELETE RESTRICT, 
	CONSTRAINT fk_question_banks_course_id_courses FOREIGN KEY(course_id) REFERENCES courses (id) ON DELETE SET NULL
);

CREATE TABLE lecture_sessions (
	id INTEGER NOT NULL, 
	course_id INTEGER NOT NULL, 
	title VARCHAR(200), 
	session_date DATE NOT NULL, 
	started_at DATETIME, 
	ended_at DATETIME, 
	is_auto BOOLEAN NOT NULL, 
	CONSTRAINT pk_lecture_sessions PRIMARY KEY (id), 
	CONSTRAINT fk_lecture_sessions_course_id_courses FOREIGN KEY(course_id) REFERENCES courses (id) ON DELETE CASCADE, 
	CONSTRAINT ck_lecture_sessions_is_auto CHECK (is_auto IN (0, 1))
);

CREATE TABLE questions (
	id INTEGER NOT NULL, 
	bank_id INTEGER, 
	author_id INTEGER NOT NULL, 
	type VARCHAR(16) NOT NULL, 
	body_md TEXT NOT NULL, 
	tags JSON DEFAULT '[]' NOT NULL,
	body_media_id INTEGER, 
	explanation_md TEXT, 
	explanation_media_id INTEGER, 
	text_answer TEXT, 
	numeric_answer FLOAT, 
	numeric_tolerance FLOAT, 
	copied_from_id INTEGER, 
	is_locked BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	CONSTRAINT pk_questions PRIMARY KEY (id), 
	CONSTRAINT ck_questions_type CHECK (type IN ('mc_single', 'mc_multi', 'free_text', 'numeric')), 
	CONSTRAINT ck_questions_has_body CHECK (body_md <> '' OR body_media_id IS NOT NULL), 
	CONSTRAINT ck_questions_tolerance_nonneg CHECK (numeric_tolerance IS NULL OR numeric_tolerance >= 0), 
	CONSTRAINT ck_questions_numeric_fields_only_for_numeric CHECK (type = 'numeric' OR (numeric_answer IS NULL AND numeric_tolerance IS NULL)), 
	CONSTRAINT fk_questions_bank_id_question_banks FOREIGN KEY(bank_id) REFERENCES question_banks (id) ON DELETE SET NULL, 
	CONSTRAINT fk_questions_author_id_users FOREIGN KEY(author_id) REFERENCES users (id) ON DELETE RESTRICT, 
	CONSTRAINT fk_questions_body_media_id_media FOREIGN KEY(body_media_id) REFERENCES media (id) ON DELETE SET NULL, 
	CONSTRAINT fk_questions_explanation_media_id_media FOREIGN KEY(explanation_media_id) REFERENCES media (id) ON DELETE SET NULL, 
	CONSTRAINT fk_questions_copied_from_id_questions FOREIGN KEY(copied_from_id) REFERENCES questions (id) ON DELETE SET NULL, 
	CONSTRAINT ck_questions_is_locked CHECK (is_locked IN (0, 1))
);

CREATE TABLE course_questions (
	session_id INTEGER NOT NULL, 
	id INTEGER NOT NULL, 
	course_id INTEGER NOT NULL, 
	author_id INTEGER, 
	body TEXT NOT NULL, 
	created_at DATETIME NOT NULL, 
	CONSTRAINT pk_course_questions PRIMARY KEY (id), 
	CONSTRAINT ck_course_questions_body_length CHECK (length(trim(body)) BETWEEN 1 AND 2000), 
	CONSTRAINT fk_course_questions_session_id_lecture_sessions FOREIGN KEY(session_id) REFERENCES lecture_sessions (id) ON DELETE CASCADE, 
	CONSTRAINT fk_course_questions_course_id_courses FOREIGN KEY(course_id) REFERENCES courses (id) ON DELETE CASCADE, 
	CONSTRAINT fk_course_questions_author_id_users FOREIGN KEY(author_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE TABLE question_options (
	id INTEGER NOT NULL, 
	question_id INTEGER NOT NULL, 
	position INTEGER NOT NULL, 
	text_md TEXT NOT NULL, 
	media_id INTEGER, 
	is_correct BOOLEAN NOT NULL, 
	CONSTRAINT pk_question_options PRIMARY KEY (id), 
	CONSTRAINT uq_question_options_question_id_position UNIQUE (question_id, position), 
	CONSTRAINT ck_question_options_position_nonneg CHECK (position >= 0), 
	CONSTRAINT fk_question_options_question_id_questions FOREIGN KEY(question_id) REFERENCES questions (id) ON DELETE CASCADE, 
	CONSTRAINT fk_question_options_media_id_media FOREIGN KEY(media_id) REFERENCES media (id) ON DELETE SET NULL, 
	CONSTRAINT ck_question_options_is_correct CHECK (is_correct IN (0, 1))
);

CREATE TABLE polls (
	id INTEGER NOT NULL, 
	session_id INTEGER NOT NULL, 
	question_id INTEGER NOT NULL, 
	access_code VARCHAR(16), 
	status VARCHAR(16) NOT NULL, 
	position INTEGER NOT NULL, 
	show_results BOOLEAN NOT NULL, 
	opened_by INTEGER, 
	opened_at DATETIME, 
	closed_at DATETIME, 
	duration_seconds INTEGER, 
	closes_at DATETIME, 
	created_at DATETIME NOT NULL, 
	CONSTRAINT pk_polls PRIMARY KEY (id), 
	CONSTRAINT ck_polls_status CHECK (status IN ('draft', 'open', 'closed')), 
	CONSTRAINT ck_polls_opened_has_time CHECK (status = 'draft' OR opened_at IS NOT NULL), 
	CONSTRAINT ck_polls_closed_has_time CHECK (status <> 'closed' OR closed_at IS NOT NULL), 
	CONSTRAINT ck_polls_close_after_open CHECK (closed_at IS NULL OR closed_at >= opened_at), 
	CONSTRAINT ck_polls_duration_positive CHECK (duration_seconds IS NULL OR duration_seconds > 0), 
	CONSTRAINT ck_polls_closes_needs_open CHECK (closes_at IS NULL OR opened_at IS NOT NULL), 
	CONSTRAINT fk_polls_session_id_lecture_sessions FOREIGN KEY(session_id) REFERENCES lecture_sessions (id) ON DELETE CASCADE, 
	CONSTRAINT fk_polls_question_id_questions FOREIGN KEY(question_id) REFERENCES questions (id) ON DELETE RESTRICT, 
	CONSTRAINT ck_polls_show_results CHECK (show_results IN (0, 1)), 
	CONSTRAINT fk_polls_opened_by_users FOREIGN KEY(opened_by) REFERENCES users (id) ON DELETE SET NULL
);

CREATE TABLE course_replies (
	id INTEGER NOT NULL, 
	question_id INTEGER NOT NULL, 
	author_id INTEGER, 
	body TEXT NOT NULL, 
	created_at DATETIME NOT NULL, 
	CONSTRAINT pk_course_replies PRIMARY KEY (id), 
	CONSTRAINT ck_course_replies_body_length CHECK (length(trim(body)) BETWEEN 1 AND 2000), 
	CONSTRAINT fk_course_replies_question_id_course_questions FOREIGN KEY(question_id) REFERENCES course_questions (id) ON DELETE CASCADE, 
	CONSTRAINT fk_course_replies_author_id_users FOREIGN KEY(author_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE TABLE responses (
	id INTEGER NOT NULL, 
	poll_id INTEGER NOT NULL, 
	user_id INTEGER NOT NULL, 
	text_answer TEXT, 
	numeric_answer FLOAT, 
	is_correct BOOLEAN, 
	submitted_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	CONSTRAINT pk_responses PRIMARY KEY (id), 
	CONSTRAINT uq_responses_poll_id_user_id UNIQUE (poll_id, user_id), 
	CONSTRAINT fk_responses_poll_id_polls FOREIGN KEY(poll_id) REFERENCES polls (id) ON DELETE CASCADE, 
	CONSTRAINT fk_responses_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
	CONSTRAINT ck_responses_is_correct CHECK (is_correct IN (0, 1))
);

CREATE TABLE event_log (
	id INTEGER NOT NULL, 
	occurred_at DATETIME NOT NULL, 
	event_type VARCHAR(32) NOT NULL, 
	user_id INTEGER, 
	course_id INTEGER, 
	poll_id INTEGER, 
	ip_address VARCHAR(45), 
	details_json JSON, 
	CONSTRAINT pk_event_log PRIMARY KEY (id), 
	CONSTRAINT fk_event_log_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL, 
	CONSTRAINT fk_event_log_course_id_courses FOREIGN KEY(course_id) REFERENCES courses (id) ON DELETE SET NULL, 
	CONSTRAINT fk_event_log_poll_id_polls FOREIGN KEY(poll_id) REFERENCES polls (id) ON DELETE SET NULL
);

CREATE TABLE response_choices (
	response_id INTEGER NOT NULL, 
	option_id INTEGER NOT NULL, 
	CONSTRAINT pk_response_choices PRIMARY KEY (response_id, option_id), 
	CONSTRAINT fk_response_choices_response_id_responses FOREIGN KEY(response_id) REFERENCES responses (id) ON DELETE CASCADE, 
	CONSTRAINT fk_response_choices_option_id_question_options FOREIGN KEY(option_id) REFERENCES question_options (id) ON DELETE CASCADE
);

CREATE INDEX ix_course_instructors_user_id ON course_instructors (user_id);

CREATE INDEX ix_enrollments_user_id ON enrollments (user_id);

CREATE INDEX ix_question_banks_course_id ON question_banks (course_id);

CREATE INDEX ix_question_banks_owner_id ON question_banks (owner_id);

CREATE INDEX ix_lecture_sessions_course_id ON lecture_sessions (course_id, session_date);

CREATE INDEX ix_questions_bank_id ON questions (bank_id);

CREATE INDEX ix_questions_author_id ON questions (author_id);

CREATE INDEX ix_course_questions_session_id ON course_questions (session_id);

CREATE INDEX ix_course_questions_course_id ON course_questions (course_id);

CREATE INDEX ix_polls_session_id ON polls (session_id);

CREATE INDEX ix_polls_question_id ON polls (question_id);

CREATE INDEX ix_polls_open_closes_at ON polls (closes_at) WHERE status = 'open';

CREATE UNIQUE INDEX uq_polls_open_access_code ON polls (access_code) WHERE status = 'open';

CREATE INDEX ix_course_replies_question_id ON course_replies (question_id);

CREATE INDEX ix_responses_user_id ON responses (user_id);

CREATE INDEX ix_event_log_course_time ON event_log (course_id, occurred_at);

CREATE INDEX ix_event_log_occurred_at ON event_log (occurred_at);

CREATE INDEX ix_event_log_user_time ON event_log (user_id, occurred_at);

CREATE TRIGGER trg_polls_lock_question_on_open
AFTER UPDATE OF status ON polls
WHEN NEW.status = 'open'
BEGIN
    UPDATE questions SET is_locked = 1 WHERE id = NEW.question_id AND is_locked = 0;
END;

CREATE TRIGGER trg_polls_lock_question_on_insert
AFTER INSERT ON polls
WHEN NEW.status <> 'draft'
BEGIN
    UPDATE questions SET is_locked = 1 WHERE id = NEW.question_id AND is_locked = 0;
END;

CREATE TRIGGER trg_questions_locked_no_edit
BEFORE UPDATE ON questions
WHEN OLD.is_locked = 1 AND (
       NEW.is_locked = 0
    -- The answer key decides single- vs multi-select, and it stays editable after
    -- polling, so allow switching between the two multiple-choice types.
    OR (NEW.type IS NOT OLD.type
        AND NOT (OLD.type IN ('mc_single', 'mc_multi') AND NEW.type IN ('mc_single', 'mc_multi')))
    OR NEW.body_md IS NOT OLD.body_md
    OR NEW.body_media_id IS NOT OLD.body_media_id
)
BEGIN
    SELECT RAISE(ABORT, 'question is locked because it has been polled; copy it to make changes');
END;

CREATE TRIGGER trg_question_options_locked_insert
BEFORE INSERT ON question_options
WHEN (SELECT is_locked FROM questions WHERE id = NEW.question_id) = 1
BEGIN
    SELECT RAISE(ABORT, 'cannot add choices to a locked question; copy it to make changes');
END;

CREATE TRIGGER trg_question_options_locked_update
BEFORE UPDATE OF question_id, position, text_md, media_id ON question_options
WHEN (SELECT is_locked FROM questions WHERE id = OLD.question_id) = 1
BEGIN
    SELECT RAISE(ABORT, 'cannot change choices of a locked question (is_correct may still change)');
END;

CREATE TRIGGER trg_question_options_locked_delete
BEFORE DELETE ON question_options
WHEN EXISTS (SELECT 1 FROM polls WHERE polls.question_id = OLD.question_id AND polls.status <> 'draft')
BEGIN
    SELECT RAISE(ABORT, 'cannot delete choices of a question that has been polled');
END;

CREATE TRIGGER trg_responses_poll_open_insert
BEFORE INSERT ON responses
WHEN (SELECT status FROM polls WHERE id = NEW.poll_id) IS NOT 'open'
BEGIN
    SELECT RAISE(ABORT, 'poll is not open');
END;

CREATE TRIGGER trg_responses_poll_open_update
BEFORE UPDATE OF text_answer, numeric_answer, poll_id, user_id ON responses
WHEN (SELECT status FROM polls WHERE id = NEW.poll_id) IS NOT 'open'
BEGIN
    SELECT RAISE(ABORT, 'poll is not open');
END;

CREATE TRIGGER trg_response_choices_poll_open
BEFORE INSERT ON response_choices
WHEN (SELECT p.status FROM responses r JOIN polls p ON p.id = r.poll_id
      WHERE r.id = NEW.response_id) IS NOT 'open'
BEGIN
    SELECT RAISE(ABORT, 'poll is not open');
END;

CREATE TRIGGER trg_response_choices_option_matches
BEFORE INSERT ON response_choices
WHEN (SELECT question_id FROM question_options WHERE id = NEW.option_id)
     IS NOT (SELECT p.question_id FROM responses r JOIN polls p ON p.id = r.poll_id
             WHERE r.id = NEW.response_id)
BEGIN
    SELECT RAISE(ABORT, 'option does not belong to this poll''s question');
END;

CREATE TRIGGER trg_response_choices_single_answer
BEFORE INSERT ON response_choices
WHEN (SELECT q.type FROM responses r
        JOIN polls p ON p.id = r.poll_id
        JOIN questions q ON q.id = p.question_id
      WHERE r.id = NEW.response_id) = 'mc_single'
 AND EXISTS (SELECT 1 FROM response_choices WHERE response_id = NEW.response_id)
BEGIN
    SELECT RAISE(ABORT, 'single-answer question accepts only one choice');
END;

CREATE TRIGGER trg_event_log_no_update
BEFORE UPDATE ON event_log
WHEN NEW.id IS NOT OLD.id
  OR NEW.occurred_at IS NOT OLD.occurred_at
  OR NEW.event_type IS NOT OLD.event_type
  OR NEW.ip_address IS NOT OLD.ip_address
  OR NEW.details_json IS NOT OLD.details_json
  OR (NEW.user_id IS NOT OLD.user_id AND NEW.user_id IS NOT NULL)
  OR (NEW.course_id IS NOT OLD.course_id AND NEW.course_id IS NOT NULL)
  OR (NEW.poll_id IS NOT OLD.poll_id AND NEW.poll_id IS NOT NULL)
BEGIN
    SELECT RAISE(ABORT, 'event_log is append-only');
END;

CREATE VIEW v_poll_scores AS
SELECT
    e.course_id,
    e.user_id,
    s.id            AS session_id,
    s.session_date,
    p.id            AS poll_id,
    q.id            AS question_id,
    r.id            AS response_id,
    CASE WHEN r.id IS NULL THEN 0 ELSE 1 END AS answered,
    r.is_correct,
    CASE q.type
        WHEN 'numeric'   THEN q.numeric_answer IS NOT NULL
        WHEN 'free_text' THEN q.text_answer IS NOT NULL
        ELSE EXISTS (SELECT 1 FROM question_options o WHERE o.question_id = q.id AND o.is_correct = 1)
    END AS has_answer_key,
    (CASE WHEN r.id IS NULL THEN 0 ELSE c.points_participation END) AS points,
    c.points_participation AS points_possible
FROM enrollments e
JOIN courses c          ON c.id = e.course_id
JOIN lecture_sessions s ON s.course_id = e.course_id
JOIN polls p            ON p.session_id = s.id AND p.status = 'closed'
JOIN questions q        ON q.id = p.question_id
LEFT JOIN responses r   ON r.poll_id = p.id AND r.user_id = e.user_id
WHERE e.status = 'active';

CREATE VIEW v_poll_option_counts AS
SELECT
    p.id        AS poll_id,
    o.id        AS option_id,
    o.position,
    o.is_correct,
    COUNT(rc.response_id) AS votes
FROM polls p
JOIN question_options o     ON o.question_id = p.question_id
LEFT JOIN responses r       ON r.poll_id = p.id
LEFT JOIN response_choices rc ON rc.response_id = r.id AND rc.option_id = o.id
GROUP BY p.id, o.id;

