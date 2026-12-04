// Lesson search: hides the lessons whose title does not contain the query.
// Hooks in after app.js renders the lessons; it never re-renders them, so the
// paywall markup app.js produced stays exactly as it was.
function lessonMatches(title, query) {
  return title.toLowerCase().includes(query.trim().toLowerCase());
}

function filterLessons(query) {
  for (const article of document.querySelectorAll("#lessons article")) {
    const title = article.querySelector("h2").textContent;
    article.hidden = !lessonMatches(title, query);
  }
}

document.addEventListener("lessons-rendered", () => {
  const input = document.getElementById("lesson-search");
  input.addEventListener("input", () => filterLessons(input.value));
  filterLessons(input.value);
});
