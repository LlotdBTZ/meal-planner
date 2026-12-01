# CLAUDE.md

Guidance for Claude (and any contributor) working in this repo.

## Project

Meal Planner: a personal, self-hosted web app. Paste a TikTok/Instagram/blog
link → recipe name + ingredients are extracted → user reviews and saves →
pick meals for the week → combined grocery list → copy into iPhone Notes.

- Design (source of truth for *what*): `docs/superpowers/specs/2026-11-24-meal-planner-design.md`
- Build plan (source of truth for *order*): `docs/superpowers/plans/2026-11-24-meal-planner-plan.md`
- Backlog and tech debt: `TODO.md` ("Start here next time" at the top). Why things
  were built the way they are: `docs/DECISIONS.md`. Keep both current.
- Stack: Python ≥3.11, FastAPI, Jinja2 server-rendered pages, vanilla JS,
  SQLite (stdlib `sqlite3`), yt-dlp, Claude API. No frontend build step.
- Runs on a Raspberry Pi 3 B+ (1GB RAM) next to Pi-hole: port 8080 by default
  (optionally 80, README "A simple address"), systemd, no Docker. Keep memory and dependencies lean.
- GitHub repo settings are managed by Terraform in `infra/github/`.

## Commands

```bash
python3 -m venv .venv && .venv/bin/pip install --require-hashes -r requirements-dev.txt \
  && .venv/bin/pip install --no-deps --no-build-isolation -e . \
  && .venv/bin/pip install yt-dlp                             # setup
ln -sf ../../scripts/git-hooks/pre-commit .git/hooks/pre-commit  # hook: gitleaks + ruff (needs gitleaks)
.venv/bin/pytest -q --cov                                     # tests + coverage (≥95%)
node --test 'tests/js/*.test.mjs'                             # app.js tests (Node ≥22, no npm)
.venv/bin/ruff check . && .venv/bin/ruff format --check .     # lint + format check
.venv/bin/mypy                                                # type check (app/)
scripts/lock-deps.sh            # re-lock after changing pyproject.toml deps (--upgrade bumps all)
.venv/bin/ruff format .                                       # auto-format
.venv/bin/python -m app.main                                  # run locally (http://localhost:8080)
terraform -chdir=infra/github fmt -check && terraform -chdir=infra/github validate
```

## Development lifecycle

### 1. Plan before building
- New features or behaviour changes start from the design doc. If a change
  contradicts the design, update the design (in the same PR) and get the
  owner's approval first. Don't silently drift.
- Large work is broken into plan tasks; one task ≈ one PR.

### 2. Branches
- `main` is always deployable. Never commit directly to `main`.
- Branch per change: `feat/<short-name>`, `fix/<short-name>`,
  `chore/<short-name>`, `docs/<short-name>`, `infra/<short-name>`.
- Keep branches short-lived; rebase on `main` before opening/merging a PR.

### 3. Commits
- Conventional Commits: `feat:`, `fix:`, `test:`, `refactor:`, `docs:`,
  `chore:`, `ci:`, `infra:`. Imperative mood, ≤72-char subject.
- Small, focused commits; each one should leave tests passing.

### 4. Tests (test-driven where practical)
- Pure logic (units/combining, list text, parsing, DB, auth) is written
  test-first: failing test → minimal code → refactor.
- Network-facing code (yt-dlp, Claude, transcription, HTTP fetch) sits behind
  small interfaces; tests use fakes or recorded fixtures. **Tests never hit
  the network or real APIs** and never need API keys.
- Browser behaviour in `app/static/app.js` is tested with Node's built-in
  runner (`tests/js/`): `harness.mjs` runs the real file against a small fake
  DOM. No npm packages or `package.json`; extend the fake instead.
- Every bug fix starts with a test that reproduces the bug.
- Don't weaken or delete a test to make it pass; fix the code or explain why
  the test was wrong in the PR.

### 5. Pull requests
- Every change lands through a PR into `main`, squash-merged.
- PR description: what and why, link to the plan task / issue, how it was
  tested, screenshots for UI changes, and any follow-ups.
- CI must be green (tests + coverage, JS tests, lint, format, mypy, shellcheck,
  terraform validate, gitleaks, pip-audit, zizmor, actionlint; CodeQL reviewed)
  before merge; branch protection on `main` enforces it. OpenSSF Scorecard runs
  on `main` and weekly (not a PR check); review its code-scanning alerts.
- Security lint (`ruff` `S` rules) applies to `app/`. A `# noqa: S…` needs a
  comment saying why it's safe.
- Review the diff yourself before asking for review; for non-trivial
  changes, request a code review (e.g. `/code-review`).

### 6. Definition of done
- Behaviour matches the design; tests cover the new behaviour and pass.
- `ruff check`, `ruff format --check`, and `mypy` clean; coverage stays ≥95%.
- Docs updated (README for anything user-facing or deployment-related;
  design doc if behaviour changed).
- No TODOs without a linked issue.

### 7. Releases and deployment
- Version in `pyproject.toml` follows SemVer; tag releases `vX.Y.Z` on `main`
  and note changes in `CHANGELOG.md`.
- Tagging is deploying: a pushed `vX.Y.Z` tag on `main` publishes a GitHub
  Release (from `CHANGELOG.md`) and the Pi deploys it within ~15 minutes via
  `deploy/update.sh --auto`, rolling back if `/health` fails. Only tag a
  release you'd be happy to run, and bump `pyproject.toml` in the same PR as
  the CHANGELOG entry.
- Never deploy anything but a tagged `main` commit.
- Release tags (`v*`) are immutable once pushed and only admins can create them
  (tag rulesets in `infra/github/`). A bad release is fixed with a new patch tag.
- Database schema changes go through numbered migrations in `app/db.py`
  (`PRAGMA user_version`). Never edit a migration that has shipped; add a new one.
  Migrations must be safe on existing data (nightly backups exist, but don't rely on them).
  They must also be additive (new tables/columns, no drops or renames), so the
  previous release still runs on the migrated database: automatic rollback
  depends on it. Remove old columns in a later release.

## Security and secrets
- **The repo is public.** Treat every commit, PR, issue, and CI log as
  published forever. Use obviously fake values in tests and examples.
- If a secret is ever pushed, rotate it first; rewriting history is not enough.
- Secrets live only in `.env` on the Pi (see `.env.example`) and in the
  environment for Terraform (`GITHUB_TOKEN`). Never commit `.env`,
  `cookies.txt`, `*.tfstate`, `*.tfvars` with secrets, or API keys.
- Validate and escape all user input; Jinja autoescape stays on.
- Redirect targets (e.g. login `next=`) must be local paths only.
- `pyproject.toml` holds minimum versions; `requirements.txt` locks the exact
  runtime versions (with hashes) that CI tests and the Pi installs, and
  `requirements-dev.txt` locks those plus the dev tools (and setuptools) for CI
  and local setup. Regenerate both with `scripts/lock-deps.sh` whenever
  `pyproject.toml` changes; CI fails if they're stale. Review dependency bumps in their own PR. CI audits the lock
  files with pip-audit (also weekly); fix a reported vulnerability by bumping, not ignoring.
- GitHub Actions are pinned to full commit SHAs (Dependabot bumps them).
  Workflows get read-only tokens by default; never use `pull_request_target`.
  CI lints workflows with zizmor and actionlint; a zizmor `# zizmor: ignore[...]`
  needs a comment saying why it's safe. Dependabot waits 7 days before proposing
  a new release (cooldown); security updates aren't delayed.
- yt-dlp is the exception: it's left out of both locks and auto-updates weekly
  on the Pi because sites change often. CI installs the latest release too.

## Code conventions
- Type hints on public functions; `from __future__ import annotations`.
- Keep modules small and single-purpose (see layout in the plan).
- Stdlib first; add a dependency only when it clearly earns its RAM on a Pi 3.
- User-facing errors are plain-English messages, never stack traces.

## Web design and front-end
Follow web design best practices for every page and UI change:
- **Mobile-first and responsive.** Design for iPhone Safari first, then
  enhance for laptop/desktop with `min-width` media queries. No horizontal
  scrolling; respect `env(safe-area-inset-*)`.
- **Accessible (WCAG 2.2 AA).** Semantic HTML (`<button>`, `<nav>`, `<main>`,
  headings in order, `<label>` for every input); text contrast ≥4.5:1 (3:1 for
  large text and UI parts) in light and dark mode; visible `:focus-visible`
  outlines; everything usable by keyboard; images get `alt`; use ARIA only
  when native HTML can't express it, and announce async results
  (`aria-live`). Don't rely on colour alone to convey meaning.
- **Touch-friendly.** Tap targets ≥44×44px (`--tap`), enough spacing between
  them; form inputs ≥16px font so iOS doesn't zoom; use the right
  `type`/`inputmode`/`autocomplete` on inputs.
- **Progressive enhancement.** Pages work as plain HTML forms and links; JS
  improves them but core flows (add, save, plan, list) don't depend on it.
- **Fast and light.** No frameworks, web fonts, or build step; system font
  stack; small, lazy-loaded images with width/height set (no layout shift);
  minimal JS and CSS. Remember the Pi 3 serves it.
- **Consistent design system.** Reuse the CSS custom properties in
  `app/static/style.css` (colours, radii, spacing, `--tap`) instead of new
  one-off values; support `prefers-color-scheme` and
  `prefers-reduced-motion`.
- **Clear UX.** One primary action per screen; plain-English labels and
  errors next to the field they relate to; loading, empty, and error states
  for every view; confirm destructive actions; preserve user input on error.
- **Secure front-end.** Autoescaping on, no inline event handlers or
  `innerHTML` with user data (use `textContent`), CSRF-safe forms (POST for
  changes).
- **Verify it.** Check UI changes at phone (~390px) and desktop widths in
  both colour schemes, and include screenshots in the PR.

## Claude-specific
- Read the design and plan before starting a task; say which plan task
  you're on.
- Don't commit, push, or open PRs unless the owner asked for it in this session.
- When using the Claude API in app code, load the `claude-api` skill first to
  confirm model IDs and API shape.
