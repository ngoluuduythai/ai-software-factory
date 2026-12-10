// Commit and PR-title rules: Conventional Commits, checked by commitlint.
// Used by .githooks/commit-msg, the CI "Conventional Commits" job and the
// /commit, /opening-a-pr skills. .claude/ship/gh_flow.py lint-commit is an offline
// fallback with the same rules (tests/test_commitlint.py keeps them in sync).
const NOT_PAST_TENSE = new Set(['embed', 'speed', 'shred', 'bring', 'string', 'spring', 'swing', 'unembed']);

export default {
  extends: ['@commitlint/config-conventional'],
  plugins: [
    {
      rules: {
        // "add a 404 page", not "added" / "adding".
        'subject-imperative': ({ subject }) => {
          const word = (subject || '').trim().split(/\s+/)[0]?.toLowerCase() ?? '';
          const bad = /^[a-z]{3,}(ed|ing)$/.test(word) && !NOT_PAST_TENSE.has(word);
          return [!bad, `use the imperative mood: "${word}" reads like past tense or a gerund`];
        },
      },
    },
  ],
  rules: {
    'header-max-length': [2, 'always', 72],
    'scope-case': [2, 'always', 'lower-case'],
    'subject-imperative': [2, 'always'],
    'body-max-line-length': [2, 'always', 100],
    'footer-max-line-length': [1, 'always', 100],
  },
};
