<?php
// The review form. Included by professorpage.php?id=N&write=1 (Write a
// Review) and edit_review.php?id=N (Edit your review).
// Uses $id, $professor, $reviewUser, $reviewValues, $reviewErrors,
// $reviewChoices, $reviewToken and $teachingOptions from that page, and
// $reviewForm (optional) to change the heading, buttons and where it posts.
$yesNo = ['' => 'Not specified', '1' => 'Yes', '0' => 'No'];
$professorName = $professor['first_name'] . ' ' . $professor['last_name'];
$reviewForm = ($reviewForm ?? []) + [
    'kicker' => 'Share your experience',
    'heading' => 'Review ' . $professorName,
    'intro' => 'Pick the course and term you took, then answer a few questions.',
    'action' => 'professorpage.php?id=' . (int)$id . '#write-review',
    'submit' => 'Post Review',
    'cancel' => 'professorpage.php?id=' . (int)$id,
    'note' => null,
];
?>
<section class="content-card review-form-card" id="write-review">
    <div class="content-heading">
        <div>
            <span class="section-kicker"><?= htmlspecialchars($reviewForm['kicker']) ?></span>
            <h2><?= htmlspecialchars($reviewForm['heading']) ?></h2>
            <p><?= htmlspecialchars($reviewForm['intro']) ?></p>
        </div>
        <a class="button button-secondary" href="<?= htmlspecialchars($reviewForm['cancel']) ?>">Cancel</a>
    </div>

    <?php if ($reviewForm['note']): ?>
        <p class="form-notice"><?= htmlspecialchars($reviewForm['note']) ?></p>
    <?php endif; ?>

    <?php if ($reviewUser === null): ?>
        <p class="empty-state">
            <a href="login.php?next=<?= urlencode('professorpage.php?id=' . (int)$id . '&write=1') ?>">Log in</a>
            or <a href="register.php">sign up</a> to write a review.
        </p>

    <?php elseif (empty($teachingOptions)): ?>
        <?php
        // "No courses listed yet" popup with the course request form and the
        // Semesters taught box, all in this file. It's written open, so it
        // still shows without JavaScript; the script makes it a modal popup.
        // Flask (parse_terms() in flask_app/submissions.py) makes the final
        // check on the semesters.
        $popupToken = $pageToken ?? $reviewToken ?? '';  // made before the page printed
        $requestUrl = 'request_professor.php?type=course&prof=' . (int)$id;
        ?>
        <dialog class="notice-dialog" id="no-courses-dialog" open
            aria-labelledby="no-courses-title" aria-describedby="no-courses-text">
            <h2 id="no-courses-title">No courses listed yet</h2>
            <p id="no-courses-text">
                <?= htmlspecialchars($professorName) ?> doesn't have any courses on the site yet,
                so there's nothing to review. Tell us the course you took and when they taught it,
                and an admin will add it.
            </p>
            <form method="POST" action="<?= htmlspecialchars($requestUrl) ?>" class="stack-form notice-dialog-form">
                <input type="hidden" name="form_token" value="<?= htmlspecialchars($popupToken) ?>">
                <input type="hidden" name="submission_type" value="course">
                <input type="hidden" name="prof_id" value="<?= (int)$id ?>">

                <label for="popup-class-code">Course code</label>
                <input id="popup-class-code" name="class_code" maxlength="20" required placeholder="CMPS 3420">

                <!-- Semesters taught: type "fall 2025" and press Enter or a comma.
                     Without JavaScript it's a plain box: "Fall 2025, Spring 2026". -->
                <div class="semester-picker" data-semester-picker>
                    <label for="popup-terms">Semesters taught</label>
                    <input id="popup-terms" name="terms" class="semester-text" maxlength="400" autocomplete="off"
                        required placeholder="Fall 2025, Spring 2026" aria-describedby="popup-terms-hint">
                    <small id="popup-terms-hint" class="field-hint">Add every semester they taught it, like
                        <em>Fall 2025</em>. Press Enter or type a comma after each one.</small>
                    <p class="form-error semester-error" role="alert" hidden></p>
                </div>

                <div class="notice-dialog-actions">
                    <button type="submit" class="button button-primary">Request Course</button>
                    <button type="button" class="button button-secondary" data-close-dialog>Not Now</button>
                </div>
            </form>
        </dialog>
        <p class="empty-state">
            No courses are listed for this professor yet.
            <a href="<?= htmlspecialchars($requestUrl) ?>">Request a course</a>
        </p>
        <script>
        (function () {
            const SEASONS = ["Spring", "Summer", "Fall", "Winter"];  // same spelling as the term.season ENUM
            const PATTERN = /^\s*(?:([A-Za-z]+)\s*[-\/,]?\s*(\d{4})|(\d{4})\s*[-\/,]?\s*([A-Za-z]+))\s*$/;

            // "fAll 2025" -> "Fall 2025"; throws a message for anything else.
            // Same rules as parse_terms() in flask_app/submissions.py.
            function normalize(text) {
                const match = PATTERN.exec(text);
                if (!match) throw text.trim() + " isn't a semester. Use a season and year, like Fall 2025.";
                const word = (match[1] || match[4]).toUpperCase();
                const year = Number(match[2] || match[3]);
                const season = SEASONS.find(s => s.toUpperCase() === word);
                if (!season) throw text.trim() + " isn't a semester. The season must be Spring, Summer, Fall or Winter.";
                if (year < 1970 || year > 2100) throw text.trim() + " has a year outside 1970 to 2100.";
                return season + " " + year;
            }

            document.querySelectorAll("[data-semester-picker]").forEach(function (picker) {
                const field = picker.querySelector(".semester-text");
                const error = picker.querySelector(".semester-error");
                const required = field.required;
                const terms = [];

                // The real field becomes hidden and holds the list; a new box takes the typing
                const hidden = document.createElement("input");
                hidden.type = "hidden";
                hidden.name = field.name;
                field.removeAttribute("name");
                field.required = false;
                picker.append(hidden);

                const chips = document.createElement("div");
                chips.className = "semester-chips";
                field.before(chips);

                function sync() {
                    hidden.value = terms.join(", ");
                    chips.replaceChildren(...terms.map(function (term, i) {
                        const chip = document.createElement("span");
                        chip.className = "tag-chip semester-chip";
                        chip.textContent = term;
                        const remove = document.createElement("button");
                        remove.type = "button";
                        remove.textContent = "×";
                        remove.setAttribute("aria-label", "Remove " + term);
                        remove.addEventListener("click", function () { terms.splice(i, 1); sync(); field.focus(); });
                        chip.append(remove);
                        return chip;
                    }));
                    field.setCustomValidity(required && terms.length === 0 ? "Add at least one semester." : "");
                }

                // Returns false if something typed couldn't be added
                function addTyped() {
                    const parts = field.value.split(/[,;\n]+/).map(p => p.trim()).filter(Boolean);
                    const left = [];
                    let message = "";
                    for (const part of parts) {
                        try {
                            const term = normalize(part);
                            if (!terms.includes(term)) terms.push(term);
                        } catch (problem) {
                            left.push(part);
                            message = message || problem;
                        }
                    }
                    field.value = left.join(", ");
                    error.textContent = message;
                    error.hidden = message === "";
                    sync();
                    return message === "";
                }

                field.addEventListener("keydown", function (event) {
                    if (event.key === "Enter" || event.key === ",") {
                        event.preventDefault();
                        addTyped();
                    } else if (event.key === "Backspace" && field.value === "" && terms.length) {
                        terms.pop();
                        sync();
                    }
                });
                field.addEventListener("blur", addTyped);
                picker.closest("form").addEventListener("submit", function (event) {
                    if (!addTyped() || (required && terms.length === 0)) {
                        event.preventDefault();
                        if (!error.textContent) {
                            error.textContent = "Add at least one semester.";
                            error.hidden = false;
                        }
                        field.focus();
                    }
                });

                addTyped();  // turn anything already filled in into tags
            });
        })();
        </script>
        <script>
            (function () {
                const dialog = document.getElementById("no-courses-dialog");
                if (typeof dialog.showModal === "function") {
                    dialog.close();
                    dialog.showModal();  // dims the page and keeps focus in the popup
                }
                dialog.querySelector("[data-close-dialog]").addEventListener("click", () => dialog.close());
            })();
        </script>

    <?php else: ?>
        <?php foreach (array_merge($reviewChoices['errors'], $reviewErrors) as $error): ?>
            <p class="form-error" role="alert"><?= htmlspecialchars($error) ?></p>
        <?php endforeach; ?>

        <form method="POST" action="<?= htmlspecialchars($reviewForm['action']) ?>" class="stack-form review-form">
            <input type="hidden" name="action" value="review">
            <input type="hidden" name="form_token" value="<?= htmlspecialchars($reviewToken) ?>">

            <div class="form-row">
                <div>
                    <label for="course_id">Course</label>
                    <select id="course_id" name="course_id" required>
                        <option value="">Choose a course</option>
                        <?php foreach (review_course_options($teachingOptions) as $course): ?>
                            <option value="<?= (int)$course['course_id'] ?>"
                                <?= $reviewValues['course_id'] === (string)$course['course_id'] ? 'selected' : '' ?>>
                                <?= htmlspecialchars($course['subject'] . ' ' . $course['course_number'] . ': ' . $course['title']) ?>
                            </option>
                        <?php endforeach; ?>
                    </select>
                </div>
                <div>
                    <label for="teaching_id">Term</label>
                    <select id="teaching_id" name="teaching_id" required>
                        <option value="">Choose a term</option>
                        <?php foreach ($teachingOptions as $option): ?>
                            <option value="<?= (int)$option['teaching_id'] ?>"
                                data-course="<?= (int)$option['course_id'] ?>"
                                data-term="<?= htmlspecialchars(review_term_label($option)) ?>"
                                <?= $reviewValues['teaching_id'] === (string)$option['teaching_id'] ? 'selected' : '' ?>>
                                <?= htmlspecialchars($option['subject'] . ' ' . $option['course_number'] . ' · ' . review_term_label($option)) ?>
                            </option>
                        <?php endforeach; ?>
                    </select>
                </div>
            </div>

            <label for="body">Your review</label>
            <textarea id="body" name="body" rows="6" maxlength="65535" required><?= htmlspecialchars($reviewValues['body']) ?></textarea>

            <div class="form-row">
                <div>
                    <label for="rating">Rating (1–5)</label>
                    <input id="rating" name="rating" type="number" min="1" max="5" step="1" required
                           value="<?= htmlspecialchars($reviewValues['rating']) ?>">
                </div>
                <div>
                    <label for="difficulty">Difficulty (1–5)</label>
                    <input id="difficulty" name="difficulty" type="number" min="1" max="5" step="1" required
                           value="<?= htmlspecialchars($reviewValues['difficulty']) ?>">
                </div>
                <div>
                    <label for="grade">Grade (optional)</label>
                    <select id="grade" name="grade">
                        <option value="">Not specified</option>
                        <?php foreach ($reviewChoices['grades'] as $grade): ?>
                            <option value="<?= htmlspecialchars($grade) ?>"
                                <?= $reviewValues['grade'] === $grade ? 'selected' : '' ?>><?= htmlspecialchars($grade) ?></option>
                        <?php endforeach; ?>
                    </select>
                </div>
            </div>

            <div class="form-row">
                <?php foreach (['attendance' => 'Was attendance required?', 'textbook' => 'Was a textbook required?'] as $field => $question): ?>
                    <div>
                        <label for="<?= $field ?>"><?= $question ?></label>
                        <select id="<?= $field ?>" name="<?= $field ?>">
                            <?php foreach ($yesNo as $value => $label): ?>
                                <option value="<?= $value ?>" <?= $reviewValues[$field] === (string)$value ? 'selected' : '' ?>><?= $label ?></option>
                            <?php endforeach; ?>
                        </select>
                    </div>
                <?php endforeach; ?>
                <div>
                    <label for="would_retake">Would you take this professor again?</label>
                    <select id="would_retake" name="would_retake" required>
                        <option value="">Choose an answer</option>
                        <option value="1" <?= $reviewValues['would_retake'] === '1' ? 'selected' : '' ?>>Yes</option>
                        <option value="0" <?= $reviewValues['would_retake'] === '0' ? 'selected' : '' ?>>No</option>
                    </select>
                </div>
            </div>

            <fieldset class="tag-picker">
                <legend>Tags (optional)</legend>
                <div id="tag-options" class="tag-options">
                    <?php foreach ($reviewChoices['tags'] as $tag): ?>
                        <label class="tag-chip">
                            <input type="checkbox" name="tags[]" value="<?= (int)$tag['tag_id'] ?>" <?= $tag['checked'] ? 'checked' : '' ?>>
                            <?= htmlspecialchars($tag['label']) ?>
                        </label>
                    <?php endforeach; ?>
                </div>
                <div class="tag-search" id="tag-search" hidden>
                    <label for="tag-search-input">Search for more tags</label>
                    <input type="search" id="tag-search-input" maxlength="40" autocomplete="off" placeholder="e.g. lectures">
                    <div id="tag-results" class="tag-results" aria-live="polite"></div>
                </div>
            </fieldset>

            <button type="submit" class="button button-primary"><?= htmlspecialchars($reviewForm['submit']) ?></button>
        </form>

        <script>
            (function () {
                // Only show the terms for the chosen course. Without JavaScript
                // every term shows with its course name, and PHP checks the pair.
                const course = document.getElementById("course_id");
                const term = document.getElementById("teaching_id");
                const termOptions = Array.from(term.querySelectorAll("option[data-course]"));
                function filterTerms() {
                    for (const option of termOptions) {
                        const match = option.dataset.course === course.value;
                        option.hidden = !match;
                        option.disabled = !match;
                        option.textContent = option.dataset.term;
                    }
                    if (term.selectedOptions[0] && term.selectedOptions[0].disabled) {
                        term.value = "";
                    }
                    term.disabled = course.value === "";
                }
                course.addEventListener("change", filterTerms);
                filterTerms();

                // Tag search: asks tag_search.php, which asks Flask's /api/tags
                const search = document.getElementById("tag-search");
                const input = document.getElementById("tag-search-input");
                const results = document.getElementById("tag-results");
                const options = document.getElementById("tag-options");
                search.hidden = false;
                let timer = null;

                function shownIds() {
                    return new Set(Array.from(options.querySelectorAll("input")).map(box => box.value));
                }

                function addTag(tag) {
                    const label = document.createElement("label");
                    label.className = "tag-chip";
                    const box = document.createElement("input");
                    box.type = "checkbox";
                    box.name = "tags[]";
                    box.value = String(tag.tag_id);
                    box.checked = true;
                    label.append(box, " " + tag.label);
                    options.append(label);
                }

                function show(tags, query) {
                    results.replaceChildren();
                    const shown = shownIds();
                    const fresh = tags.filter(tag => !shown.has(String(tag.tag_id)));
                    if (fresh.length === 0) {
                        results.textContent = "No other tags match \u201c" + query + "\u201d.";
                        return;
                    }
                    for (const tag of fresh) {
                        const button = document.createElement("button");
                        button.type = "button";
                        button.className = "tag-result";
                        button.textContent = "+ " + tag.label;
                        button.addEventListener("click", () => {
                            addTag(tag);
                            button.remove();
                        });
                        results.append(button);
                    }
                }

                input.addEventListener("input", () => {
                    clearTimeout(timer);
                    const query = input.value.trim();
                    if (query === "") {
                        results.replaceChildren();
                        return;
                    }
                    timer = setTimeout(async () => {
                        try {
                            const response = await fetch("tag_search.php?q=" + encodeURIComponent(query));
                            const data = await response.json();
                            if (input.value.trim() !== query) return;  // the user kept typing
                            if (!response.ok) throw new Error(data.error || "Search failed");
                            show(data.tags || [], query);
                        } catch (error) {
                            results.textContent = "Tag search isn't available right now.";
                        }
                    }, 250);
                });

                // Enter in the search box shouldn't submit the review
                input.addEventListener("keydown", event => {
                    if (event.key === "Enter") event.preventDefault();
                });
            })();
        </script>
    <?php endif; ?>
</section>
