<?php
// "Write a Review" on professorpage.php?id=N.
//
// PHP shows the form and collects the answers. The professor comes from the
// page's ?id, and the course and term choices come from a query on that page.
// Flask (POST /api/reviews in flask_app/review.py) checks the answers and
// saves the review.
//
// Needs includes/flask.php.

// How many tags to show before the user searches for more
const REVIEW_STARTER_TAGS = 2;

function review_form_defaults(): array
{
    return [
        'course_id' => '', 'teaching_id' => '', 'body' => '', 'rating' => '',
        'difficulty' => '', 'grade' => '', 'attendance' => '', 'textbook' => '',
        'would_retake' => '', 'tags' => [],
    ];
}

// One entry per course this professor has taught, for the Course list
function review_course_options(array $teachingOptions): array
{
    $courses = [];
    foreach ($teachingOptions as $option) {
        $courses[$option['course_id']] = $option;
    }
    return array_values($courses);
}

// Read the submitted answers, send them to Flask and redirect on success.
// Returns [answers, errors] so the form can be shown again with the errors.
function submit_review_form(int $profId, array $teachingOptions): array
{
    $returnTo = 'professorpage.php?id=' . $profId . '&write=1';
    require_login($returnTo);

    [$values, $errors, $payload] = collect_review_answers($teachingOptions);
    if ($errors) {
        return [$values, $errors];
    }

    $result = flask_api('POST', '/reviews', $payload);
    if ($result['status'] === 201) {
        header('Location: professorpage.php?id=' . $profId . '&posted=1#reviews', true, 303);
        exit;
    }
    if (flask_needs_login($result)) {
        header('Location: login.php?next=' . urlencode($returnTo), true, 303);
        exit;
    }
    return [$values, api_errors($result, "We couldn't save your review. Please try again.")];
}

// Read the review form's answers from $_POST.
// Returns [answers to show again, errors, data for Flask].
// Shared by Write a Review (professorpage.php) and edit_review.php.
function collect_review_answers(array $teachingOptions): array
{
    $values = review_form_defaults();
    foreach (['course_id', 'teaching_id', 'body', 'rating', 'difficulty', 'grade',
              'attendance', 'textbook', 'would_retake'] as $field) {
        $value = $_POST[$field] ?? '';
        $values[$field] = is_string($value) ? $value : '';
    }
    $tags = $_POST['tags'] ?? [];
    $values['tags'] = is_array($tags)
        ? array_values(array_unique(array_filter(array_map('intval', $tags), fn($tag) => $tag > 0)))
        : [];

    if (!form_token_valid()) {
        return [$values, ['Your form expired. Please try again.'], null];
    }

    // The term list holds teaching IDs, so the course and term pick out one
    // row from this professor's teaching history.
    $teaching = null;
    foreach ($teachingOptions as $option) {
        if ((string)$option['teaching_id'] === $values['teaching_id']) {
            $teaching = $option;
        }
    }
    if ($teaching === null || (string)$teaching['course_id'] !== $values['course_id']) {
        return [$values, ['Choose a course, then the term you took it.'], null];
    }

    return [$values, [], [
        'teaching_id' => (int)$teaching['teaching_id'],
        'body' => $values['body'],
        'rating' => $values['rating'],
        'difficulty' => $values['difficulty'],
        'grade' => $values['grade'],
        'attendance' => $values['attendance'],
        'textbook' => $values['textbook'],
        'would_retake' => $values['would_retake'],
        'tags' => $values['tags'],
    ]];
}

// Grades and tags for the form, from Flask.
// Tags are the ones already ticked plus the most used, REVIEW_STARTER_TAGS
// of them. The search box on the form finds the rest.
function review_form_choices(array $selectedTags, ?array $grades = null): array
{
    $choices = ['grades' => [], 'tags' => [], 'errors' => []];

    if ($grades === null) {
        $options = flask_api('GET', '/reviews/options');
        if ($options['status'] !== 200) {
            $choices['errors'] = api_errors($options);
            return $choices;
        }
        $grades = $options['data']['grades'] ?? [];
    }
    $choices['grades'] = $grades;

    $tags = [];
    if ($selectedTags) {
        $picked = flask_api('GET', '/tags?' . http_build_query(['ids' => implode(',', $selectedTags)]));
        foreach ($picked['data']['tags'] ?? [] as $tag) {
            $tags[$tag['tag_id']] = $tag + ['checked' => true];
        }
    }
    $popular = flask_api('GET', '/tags?' . http_build_query(['limit' => REVIEW_STARTER_TAGS]));
    foreach ($popular['data']['tags'] ?? [] as $tag) {
        $tags[$tag['tag_id']] ??= $tag + ['checked' => false];
    }
    $choices['tags'] = array_values($tags);
    return $choices;
}

// "Fall 2025"
function review_term_label(array $option): string
{
    return $option['season'] . ' ' . $option['term_year'];
}
