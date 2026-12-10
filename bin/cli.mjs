#!/usr/bin/env node
// Install the /ship skill set into the git repo you are in.
//
//   npx github:ngoluuduythai/ai-software-factory            set up this repo (same as `init`)
//   npx github:ngoluuduythai/ai-software-factory --dry-run  show what it would do
//   npx github:ngoluuduythai/ai-software-factory uninstall  remove what it installed
//
// Run it again to update the skills. It never overwrites your config
// (docs/agents/*.md, AGENTS.md/CLAUDE.md) and never commits.
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const PKG = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const VERSION = JSON.parse(fs.readFileSync(path.join(PKG, 'package.json'), 'utf8')).version;
const NPX = 'npx github:ngoluuduythai/ai-software-factory';

// The delivery skills. /factory stays in the source repo: it needs its own orchestrator.
export const SKILLS = ['ship', 'grill-with-docs', 'grilling', 'domain-modeling', 'to-spec', 'to-tickets',
  'triage', 'feature', 'tdd', 'codebase-design', 'commit', 'opening-a-pr', 'babysit', 'pr-review',
  'test', 'shipping', 'deploy'];
// The subagents /feature and /pr-review spawn. approver and specwriter are factory-only.
export const AGENTS = ['builder', 'review-security', 'review-code', 'review-ux', 'review-ui'];
const HELPERS = ['gh_flow.py', 'pr_status.py', 'labels.txt'];
const CONFIG_DOCS = ['issue-tracker.md', 'triage-labels.md', 'domain.md'];
const MANIFEST = '.claude/ship/manifest.json';

const HELP = `Usage: ${NPX} [init|uninstall] [options]

  init (default)   copy the /ship skills, subagents and helpers into .claude/,
                   write docs/agents/ship.md from what it detects, add a short
                   block to AGENTS.md/CLAUDE.md. Run again to update.
  uninstall        remove the skills, subagents and helpers it installed.

Options:
  --dry-run        say what would change, change nothing
  --force          replace skills/agents of the same name that it did not install
  --no-labels      do not create the GitHub labels (needs gh; /ship can create them later)
  --hooks          also add a commit-msg hook that enforces Conventional Commits
  --release        also add a workflow that tags a semver release on every push to main
  -h, --help       this help
  -v, --version    the version`;

// ---------------------------------------------------------------------------- helpers

const exists = (p) => fs.existsSync(p);
const read = (p) => (exists(p) ? fs.readFileSync(p, 'utf8') : '');

function run(cmd, args, opts = {}) {
  try {
    return execFileSync(cmd, args, { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'], ...opts }).trim();
  } catch {
    return null;
  }
}

function readJson(p) {
  try { return JSON.parse(fs.readFileSync(p, 'utf8')); } catch { return null; }
}

// ---------------------------------------------------------------------------- detection

const LOCKFILES = [
  ['pnpm-lock.yaml', 'pnpm', 'pnpm install --frozen-lockfile'],
  ['yarn.lock', 'yarn', 'yarn install --frozen-lockfile'],
  ['bun.lockb', 'bun', 'bun install --frozen-lockfile'],
  ['bun.lock', 'bun', 'bun install --frozen-lockfile'],
  ['package-lock.json', 'npm', 'npm ci'],
];
// Dev servers whose default port we know, by the dependency that brings them.
const DEV_PORTS = [['next', 3000], ['nuxt', 3000], ['react-scripts', 3000], ['@remix-run/dev', 5173],
  ['@react-router/dev', 5173], ['@sveltejs/kit', 5173], ['astro', 4321], ['vite', 5173], ['@angular/core', 4200]];
const NPM_DEFAULT_TEST = /no test specified/;

function detectNode(root, out) {
  const pkg = readJson(path.join(root, 'package.json'));
  if (!pkg) return;
  const [, pm, install] = LOCKFILES.find(([f]) => exists(path.join(root, f))) || [null, 'npm', 'npm install'];
  const script = (name) => (pm === 'npm' ? (name === 'test' ? 'npm test' : `npm run ${name}`)
    : pm === 'bun' ? `bun run ${name}` : `${pm} ${name}`);
  const scripts = pkg.scripts || {};
  out.setup.push(install);
  for (const name of ['lint', 'typecheck', 'type-check', 'check-types', 'test', 'build']) {
    const body = scripts[name];
    if (!body || (name === 'test' && NPM_DEFAULT_TEST.test(body))) continue;
    if (name === 'test' && /\bvitest\b/.test(body) && !/\bvitest run\b|--run\b/.test(body)) {
      out.validation.push(`${script('test')} -- --run`); // vitest watches by default
      continue;
    }
    out.validation.push(script(name));
  }
  const deps = { ...pkg.dependencies, ...pkg.devDependencies };
  const dev = scripts.dev ? 'dev' : scripts.start ? 'start' : null;
  if (dev) {
    const known = DEV_PORTS.find(([d]) => deps[d]);
    out.preview = { command: script(dev), url: known ? `http://localhost:${known[1]}` : null };
  }
  out.stack.push(deps.next ? 'Next.js' : deps.nuxt ? 'Nuxt' : deps.astro ? 'Astro' : deps['@sveltejs/kit']
    ? 'SvelteKit' : deps.vite ? 'Vite' : deps.react ? 'React' : 'Node.js');
  if (deps.vercel) out.hints.push('vercel');
}

function detectPython(root, out) {
  const pyproject = read(path.join(root, 'pyproject.toml'));
  const reqs = read(path.join(root, 'requirements.txt'));
  const hasDev = exists(path.join(root, 'requirements-dev.txt'));
  if (!pyproject && !reqs && !exists(path.join(root, 'setup.py'))) return;
  out.stack.push('Python');
  if (exists(path.join(root, 'uv.lock'))) out.setup.push('uv sync');
  else if (exists(path.join(root, 'poetry.lock'))) out.setup.push('poetry install');
  else {
    if (reqs) out.setup.push('python3 -m pip install -r requirements.txt');
    if (hasDev) out.setup.push('python3 -m pip install -r requirements-dev.txt');
    if (!reqs && pyproject) out.setup.push('python3 -m pip install -e .');
  }
  const all = pyproject + reqs + read(path.join(root, 'requirements-dev.txt'));
  if (/\bruff\b/.test(all)) out.validation.push('ruff check .');
  if (/\bpytest\b/.test(all) || exists(path.join(root, 'tests')) || exists(path.join(root, 'pytest.ini'))) {
    out.validation.push('python3 -m pytest -q');
  }
  if (/\bmanage\.py\b/.test(fs.readdirSync(root).join(' ')) && !out.preview) {
    out.preview = { command: 'python3 manage.py runserver', url: 'http://localhost:8000' };
  }
}

function detectOther(root, out) {
  if (exists(path.join(root, 'go.mod'))) { out.stack.push('Go'); out.validation.push('go vet ./...', 'go test ./...'); }
  if (exists(path.join(root, 'Cargo.toml'))) { out.stack.push('Rust'); out.validation.push('cargo test'); }
  const make = read(path.join(root, 'Makefile'));
  if (!out.validation.length && /^test:/m.test(make)) out.validation.push('make test');
  if (!out.preview && !out.stack.length && exists(path.join(root, 'index.html'))) {
    out.stack.push('static site');
    out.preview = { command: 'python3 -m http.server 8000', url: 'http://localhost:8000' };
  }
}

function workflows(root) {
  const dir = path.join(root, '.github', 'workflows');
  if (!exists(dir)) return [];
  return fs.readdirSync(dir).filter((f) => /\.ya?ml$/.test(f))
    .map((f) => ({ file: f, text: read(path.join(dir, f)) }));
}

function detectProduction(root, out) {
  const flows = workflows(root);
  out.ci = flows.some(({ text }) => /pull_request/.test(text));
  const has = (f) => exists(path.join(root, f));
  const deployFlow = flows.find(({ file, text }) => /deploy/i.test(file) || /actions\/deploy-pages|firebase-hosting|vercel deploy|flyctl deploy|wrangler (pages )?deploy/i.test(text));
  if (deployFlow) {
    const env = (deployFlow.text.match(/environment:\s*(?:\n\s+name:\s*)?['"]?([\w.-]+)/) || [])[1];
    const pages = /actions\/deploy-pages/.test(deployFlow.text);
    out.production = { kind: 'workflow', workflow: deployFlow.file, environment: env || (pages ? 'github-pages' : null),
      platform: pages ? 'GitHub Pages' : null };
    return;
  }
  const platforms = [['vercel.json', 'Vercel'], ['.vercel', 'Vercel'], ['netlify.toml', 'Netlify'],
    ['render.yaml', 'Render'], ['fly.toml', 'Fly.io'], ['firebase.json', 'Firebase Hosting'],
    ['wrangler.toml', 'Cloudflare'], ['app.yaml', 'Google App Engine']];
  const hit = platforms.find(([f]) => has(f));
  const platform = hit ? hit[1] : out.hints.includes('vercel') ? 'Vercel' : null;
  if (platform) out.production = { kind: 'platform', platform };
  else out.production = { kind: 'none' };
}

function defaultBranch(root) {
  const head = run('git', ['symbolic-ref', '--short', 'refs/remotes/origin/HEAD'], { cwd: root });
  if (head) return head.replace(/^origin\//, '');
  const branches = (run('git', ['branch', '--format=%(refname:short)'], { cwd: root }) || '').split('\n');
  return branches.includes('main') ? 'main' : branches.includes('master') ? 'master' : 'main';
}

export function detect(root) {
  const out = { stack: [], setup: [], validation: [], preview: null, production: null, hints: [], ci: false };
  detectNode(root, out);
  detectPython(root, out);
  detectOther(root, out);
  detectProduction(root, out);
  out.branch = defaultBranch(root);
  return out;
}

// ---------------------------------------------------------------------------- ship.md

function productionSection(p) {
  if (p.kind === 'workflow') {
    return `Kind: \`workflow\`${p.platform ? ` (${p.platform})` : ''}
Workflow: \`${p.workflow}\`
Environment: ${p.environment ? `\`${p.environment}\`` : '<the GitHub Actions environment it deploys to, if any>'}
Live URL: <fill in: the production URL>
Smoke test: \`curl -fsS -o /dev/null -w '%{http_code}\\n' <live url>\` must print 200, then open the changed page.`;
  }
  if (p.kind === 'platform') {
    return `Kind: \`platform\` (${p.platform}: it deploys the default branch itself when it changes)
Find the deploy: the GitHub deployment or commit status ${p.platform} posts on the merge commit.
Live URL: <fill in: the production URL>
Smoke test: \`curl -fsS -o /dev/null -w '%{http_code}\\n' <live url>\` must print 200, then open the changed page.
Rollback: a revert PR; ${p.platform}'s own instant rollback is the owner's step in its dashboard.`;
  }
  return `Kind: \`none\` (nothing found that deploys this repo, so /deploy stops after /shipping).
When it deploys somewhere, set Kind to \`platform\` (Vercel, Netlify, …) or \`workflow\` (a GitHub
Actions deploy), and add the live URL and a smoke test.`;
}

export function shipMd(d) {
  const lines = (xs, empty) => (xs.length ? xs.join('\n') : empty);
  const preview = d.preview
    ? `Command: \`${d.preview.command}\`\nURL: ${d.preview.url || '<fill in: the URL it prints>'}`
    : 'None: this repo has no page to open. (Set a command and URL here if it does.)';
  return `# /ship configuration

Read by the /ship skills (/feature, /test, /pr-review, /shipping, /deploy). Written by
\`${NPX}\` from what it found${d.stack.length ? ` (${d.stack.join(', ')})` : ''}.
Edit it freely: re-running the installer never overwrites it.

## Branch

Default branch: \`${d.branch}\`

## Setup

Run in every new worktree before validating. Copy untracked env files the app needs
(\`.env\`, \`.env.local\`, …) from the main checkout too; never commit them.

\`\`\`bash
${lines(d.setup, '# nothing to install')}
\`\`\`

## Validation

Commands that must pass before a PR opens and before it lands. One per line.

\`\`\`bash
${lines(d.validation, '# TODO: this repo\'s test, lint and build commands, one per line')}
\`\`\`

## Preview

How to run the app locally for a browser check.

${preview}

## Escalation

A change that touches any of these needs a human "yes" before it lands (label it
\`risk:escalation\`): billing or payments, auth or permissions, secrets, deploy or hosting
config, sending email, production data or migrations, a new dependency, any business decision.

## Production

${productionSection(d.production)}
`;
}

// ---------------------------------------------------------------------------- AGENTS.md block

const BLOCK = `## Agent skills

This repo uses the /ship skill set (from ai-software-factory): \`/ship <what to build>\` takes a
requirement through spec, tickets, PR, review and merge. Skills are in \`.claude/skills\`, helpers
in \`.claude/ship\`.

- Per-repo config (setup, validation, preview, escalation, production): \`docs/agents/ship.md\`.
- Issue tracker: GitHub Issues via \`gh\`, with sub-issues and blocking. See \`docs/agents/issue-tracker.md\`.
- Triage labels: \`needs-triage\`, \`needs-info\`, \`ready-for-agent\`, \`ready-for-human\`, \`wontfix\`,
  \`in-progress\`, \`risk:escalation\`. See \`docs/agents/triage-labels.md\`.
- Domain docs: \`GLOSSARY.md\` and \`docs/adr/\`, created when first needed. See \`docs/agents/domain.md\`.
- Commits and PR titles are Conventional Commits: \`python3 .claude/ship/gh_flow.py lint-commit "<msg>"\`.
`;

// ---------------------------------------------------------------------------- install

class Plan {
  constructor(root, dry) { this.root = root; this.dry = dry; this.lines = []; }
  abs(rel) { return path.join(this.root, rel); }
  note(sign, text) { this.lines.push(`  ${sign} ${text}`); console.log(`  ${sign} ${text}`); }
  write(rel, content, mode) {
    if (!this.dry) {
      fs.mkdirSync(path.dirname(this.abs(rel)), { recursive: true });
      fs.writeFileSync(this.abs(rel), content);
      if (mode) fs.chmodSync(this.abs(rel), mode);
    }
  }
  copy(srcAbs, rel) {
    if (this.dry) return;
    fs.rmSync(this.abs(rel), { recursive: true, force: true });
    fs.mkdirSync(path.dirname(this.abs(rel)), { recursive: true });
    fs.cpSync(srcAbs, this.abs(rel), { recursive: true });
  }
  // Write a config file only when the repo does not have one: it is the user's to edit.
  once(rel, content, mode) {
    if (exists(this.abs(rel))) { this.note('=', `${rel} (exists, left alone)`); return false; }
    this.write(rel, content, mode); this.note('+', rel); return true;
  }
}

function gitRoot(cwd) {
  return run('git', ['rev-parse', '--show-toplevel'], { cwd });
}

function install(root, opts) {
  const plan = new Plan(root, opts.dryRun);
  const old = readJson(plan.abs(MANIFEST));
  const owned = new Set(old?.files || []);
  const files = [];
  console.log(`Setting up ${path.basename(root)} for /ship (v${VERSION})${opts.dryRun ? ', dry run' : ''}`);

  // 1. Skills, subagents, helpers: ours, replaced on every run.
  const claim = (src, rel, label) => {
    if (exists(plan.abs(rel)) && !owned.has(rel) && !opts.force) {
      plan.note('!', `${rel} exists and is not from this installer: kept (use --force to replace)`);
      return;
    }
    plan.copy(src, rel); files.push(rel);
    if (label) plan.note(owned.has(rel) ? '~' : '+', label);
  };
  for (const s of SKILLS) claim(path.join(PKG, '.claude/skills', s), `.claude/skills/${s}`, null);
  plan.note(old ? '~' : '+', `.claude/skills/ (${SKILLS.length} skills: /ship and its steps)`);
  for (const a of AGENTS) claim(path.join(PKG, '.claude/agents', `${a}.md`), `.claude/agents/${a}.md`, null);
  plan.note(old ? '~' : '+', `.claude/agents/ (${AGENTS.length} subagents: builder and 4 reviewers)`);
  for (const h of HELPERS) claim(path.join(PKG, '.claude/ship', h), `.claude/ship/${h}`, null);
  claim(path.join(PKG, '.claude/ship/upstream'), '.claude/ship/upstream', null);
  plan.note(old ? '~' : '+', '.claude/ship/ (helper scripts, licenses)');
  // Whatever an older version installed and this one no longer does.
  for (const rel of owned) {
    if (!files.includes(rel) && exists(plan.abs(rel))) {
      if (!opts.dryRun) fs.rmSync(plan.abs(rel), { recursive: true, force: true });
      plan.note('-', `${rel} (no longer part of the skill set)`);
    }
  }
  plan.write(MANIFEST, `${JSON.stringify({ version: VERSION, files }, null, 2)}\n`);

  // 2. Config: written once, then the user's.
  const detected = detect(root);
  plan.once('docs/agents/ship.md', shipMd(detected));
  for (const doc of CONFIG_DOCS) plan.once(`docs/agents/${doc}`, read(path.join(PKG, 'docs/agents', doc)));

  // 3. Tell Claude where the config is.
  const present = ['CLAUDE.md', 'AGENTS.md'].filter((f) => exists(plan.abs(f)));
  const withBlock = present.find((f) => /^## Agent skills/m.test(read(plan.abs(f))));
  // CLAUDE.md that only imports AGENTS.md: the block belongs in AGENTS.md.
  const target = present.includes('AGENTS.md') && /@AGENTS\.md/.test(read(plan.abs('CLAUDE.md'))) ? 'AGENTS.md' : present[0];
  if (withBlock) {
    plan.note('=', `${withBlock} (has an "## Agent skills" block, left alone)`);
  } else if (target) {
    if (!opts.dryRun) fs.appendFileSync(plan.abs(target), `\n${BLOCK}`);
    plan.note('+', `${target}: "## Agent skills" block`);
  } else {
    plan.write('AGENTS.md', `# AGENTS.md\n\n${BLOCK}`); plan.write('CLAUDE.md', '@AGENTS.md\n');
    plan.note('+', 'AGENTS.md, CLAUDE.md (@AGENTS.md)');
  }
  // Claude Code reads CLAUDE.md: an AGENTS.md on its own (create-next-app writes one) needs the import.
  if (present.length === 1 && present[0] === 'AGENTS.md') {
    plan.write('CLAUDE.md', '@AGENTS.md\n');
    plan.note('+', 'CLAUDE.md (@AGENTS.md, so Claude Code reads AGENTS.md)');
  }

  // 4. Scratch space stays out of git.
  const ignore = read(plan.abs('.gitignore'));
  const missing = ['.ship/', '.worktrees/'].filter((e) => !ignore.split(/\r?\n/).includes(e));
  if (missing.length) {
    if (!opts.dryRun) fs.appendFileSync(plan.abs('.gitignore'), `${ignore && !ignore.endsWith('\n') ? '\n' : ''}${missing.join('\n')}\n`);
    plan.note('+', `.gitignore: ${missing.join(' ')}`);
  }

  // 5. Opt-ins.
  if (opts.hooks) {
    plan.once('.githooks/commit-msg', read(path.join(PKG, '.githooks/commit-msg')), 0o755);
    const current = run('git', ['config', '--get', 'core.hooksPath'], { cwd: root });
    if (!current) {
      if (!opts.dryRun) run('git', ['config', 'core.hooksPath', '.githooks'], { cwd: root });
      plan.note('+', 'git config core.hooksPath .githooks');
    } else if (current !== '.githooks') {
      plan.note('!', `core.hooksPath is already "${current}" (husky?): call .githooks/commit-msg from there`);
    }
  }
  if (opts.release) {
    plan.once('.github/workflows/release.yml', read(path.join(PKG, '.github/workflows/release.yml'))
      .replace(/branches: \[main\]/, `branches: [${detected.branch}]`));
  }

  // 6. Labels, when gh can reach the repo.
  if (opts.labels) labels(root, opts.dryRun, plan);

  // 7. What the skills need on this machine.
  console.log('\nDetected:');
  console.log(`  stack       ${detected.stack.join(', ') || 'unknown'}`);
  console.log(`  validation  ${detected.validation.join(' && ') || 'none found: add it to docs/agents/ship.md'}`);
  console.log(`  preview     ${detected.preview ? `${detected.preview.command}${detected.preview.url ? ` → ${detected.preview.url}` : ''}` : 'none'}`);
  const p = detected.production;
  console.log(`  production  ${p.kind === 'none' ? 'none' : `${p.platform || p.workflow}${p.environment ? ` (environment ${p.environment})` : ''}`}`);
  const warnings = checks(root, detected);
  if (opts.dryRun) { console.log('\nDry run: nothing was changed.'); return 0; }
  console.log(`
Done. Nothing was committed. Next:
  1. Check docs/agents/ship.md (validation, preview, live URL).
  2. Commit: git add -A && git commit -m "chore: add the /ship skill set"
  3. In Claude Code, in this repo:  /ship <what you want built>
Update: run the same npx command again.${warnings ? `\n\nFix the ${warnings === 1 ? 'item' : `${warnings} items`} marked ! above before /ship can run end to end.` : ''}`);
  return 0;
}

function labels(root, dry, plan) {
  if (!run('gh', ['repo', 'view', '--json', 'name'], { cwd: root })) {
    plan.note('!', 'GitHub labels skipped (gh missing, not logged in, or no GitHub remote): /ship creates them later');
    return;
  }
  const rows = read(path.join(PKG, '.claude/ship/labels.txt')).split('\n').filter((l) => l.includes('|'))
    .filter((l) => !l.startsWith('claude:'));
  let failed = 0;
  for (const row of rows) {
    const [name, color, description] = row.split('|');
    if (!dry && run('gh', ['label', 'create', name, '--color', color, '--description', description, '--force'], { cwd: root }) === null) failed++;
  }
  plan.note(failed ? '!' : '+', `GitHub labels (${rows.length - failed}/${rows.length})`);
}

function checks(root, detected) {
  let warnings = 0;
  const warn = (text) => { warnings++; console.log(`  ! ${text}`); };
  console.log('\nThis machine:');
  const remote = run('git', ['remote', 'get-url', 'origin'], { cwd: root }) || '';
  if (!/github\.com[:/]/.test(remote)) warn('no GitHub remote "origin": /ship keeps its state in GitHub issues and PRs');
  else console.log('  ✓ GitHub remote');
  if (!run('gh', ['--version'])) warn('gh (GitHub CLI) is not installed: https://cli.github.com');
  else if (run('gh', ['auth', 'status']) === null) warn('gh is not logged in: run gh auth login');
  else console.log('  ✓ gh');
  const py = run('python3', ['-c', 'import sys; print(sys.version_info >= (3, 10))']) ?? run('python', ['-c', 'import sys; print(sys.version_info >= (3, 10))']);
  if (py !== 'True') warn('Python 3.10+ not found: the helpers in .claude/ship need it');
  else console.log('  ✓ python3');
  if (!detected.ci) console.log('  · no CI workflow on pull requests: /test runs the validation locally only');
  return warnings;
}

function uninstall(root, dryRun) {
  const manifest = readJson(path.join(root, MANIFEST));
  if (!manifest) { console.log(`Nothing to remove: no ${MANIFEST}.`); return 0; }
  for (const rel of [...manifest.files, MANIFEST]) {
    if (!exists(path.join(root, rel))) continue;
    if (!dryRun) fs.rmSync(path.join(root, rel), { recursive: true, force: true });
    console.log(`  - ${rel}`);
  }
  for (const dir of ['.claude/ship', '.claude/agents', '.claude/skills']) {
    try { if (!dryRun) fs.rmdirSync(path.join(root, dir)); } catch { /* not empty */ }
  }
  console.log(`${dryRun ? 'Dry run: nothing was changed.' : 'Removed.'} Your config (docs/agents/, the AGENTS.md block) is left in place.`);
  return 0;
}

// ---------------------------------------------------------------------------- main

export function main(argv) {
  const opts = { dryRun: false, force: false, labels: true, hooks: false, release: false };
  let command = 'init';
  for (const arg of argv) {
    if (arg === '--dry-run') opts.dryRun = true;
    else if (arg === '--force') opts.force = true;
    else if (arg === '--no-labels') opts.labels = false;
    else if (arg === '--hooks') opts.hooks = true;
    else if (arg === '--release') opts.release = true;
    else if (arg === '-h' || arg === '--help') { console.log(HELP); return 0; }
    else if (arg === '-v' || arg === '--version') { console.log(VERSION); return 0; }
    else if (['init', 'update', 'uninstall'].includes(arg)) command = arg;
    else { console.error(`unknown argument: ${arg}\n\n${HELP}`); return 2; }
  }
  const root = gitRoot(process.cwd());
  if (!root) { console.error('Run this inside a git repository (git init first).'); return 1; }
  if (path.resolve(root) === path.resolve(PKG)) { console.error('This is the ai-software-factory repo itself: run it in another repo.'); return 1; }
  return command === 'uninstall' ? uninstall(root, opts.dryRun) : install(root, opts);
}

if (process.argv[1] && fs.realpathSync(process.argv[1]) === fileURLToPath(import.meta.url)) {
  process.exitCode = main(process.argv.slice(2));
}
