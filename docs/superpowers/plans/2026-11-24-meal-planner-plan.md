# Meal Planner — Build Plan

Design: [../specs/2026-11-24-meal-planner-design.md](../specs/2026-11-24-meal-planner-design.md)
Date: 2026-11-24

Each task ends with its tests passing and a commit. Logic that can be tested
without a network (units, combining, parsing, the database, auth) is written
test-first. Network pieces (yt-dlp, Claude, transcription) sit behind small
interfaces, so the pipeline can be tested with fakes. Each one also gets a
manual smoke test against real links.

## Target layout

```
meal-planner/
  pyproject.toml          # Python >=3.11 (Pi OS Bookworm ships 3.11)
  .env.example
  app/
    main.py               # FastAPI app, routes wiring, static/templates
    config.py             # settings from env / .env
    db.py                 # sqlite3 connection, schema, migrations (PRAGMA user_version)
    auth.py               # password login, signed session cookie, require_login dependency
    recipes.py            # recipe + ingredient CRUD, week selection, list checks
    grocery.py            # unit normalization, combining, friendly amounts
    listtext.py           # plain-text output for Notes (removed 2026-11-30: app.js builds it)
    jobs.py               # single-worker background extraction queue + job table
    extraction/
      schema.py           # RecipeDraft dataclasses, validation of Claude JSON
      llm.py              # Claude client: text -> RecipeDraft
      transcribe.py       # audio file -> transcript (swappable interface)
      platforms.py        # link -> platform (stdlib only; pages use it too)
      fetch.py            # yt-dlp metadata, audio download, thumbnail save
      web.py              # non-social pages: JSON-LD Recipe, else main text
      pipeline.py         # orchestration: platform detect, caption pass, audio pass, fallbacks
    routes/               # pages.py, api.py
    templates/            # base, login, home, add, review, recipe, week
    static/               # css, js (copy, polling), manifest.json, icons
  tests/
  deploy/
    meal-planner.service
    meal-planner-ytdlp-update.service / .timer
    meal-planner-backup.service / .timer
    install.sh, update.sh, backup.sh
  README.md
```

## Tasks

### 0. Repo and GitHub
- `git init`, `.gitignore` (venv, `.env`, `data/`, `__pycache__`), commit the
  design and this plan.
- Create the `meal-planner` repo on GitHub (owner LlotdBTZ) and push `main`.

### 1. Skeleton
- `pyproject.toml` with fastapi, uvicorn, jinja2, python-multipart,
  itsdangerous, anthropic, yt-dlp, httpx; dev: pytest.
- `config.py` reads `APP_PASSWORD`, `SESSION_SECRET`, `ANTHROPIC_API_KEY`,
  `TRANSCRIBE_API_KEY`, `YTDLP_COOKIES`, `DATA_DIR`, `PORT` (default 8080).
- `main.py` with `/health`. Test: health returns 200.

### 2. Database
- Schema from design §6.3. Migrations are run in order based on `user_version`.
- `recipes.py`: create recipe with ingredients (one transaction), get, list +
  name search, update (replace ingredient rows), delete (cascades), week
  add/remove/list/clear, list-check toggle/clear.
- Tests use a temporary SQLite file: round-trip, cascade delete, search,
  week behaviour, and clear-week also clears the checks.

### 3. Units and combining (`grocery.py`), test-first
- Normalize unit aliases (tablespoon/Tbsp/T → tbsp, lbs → lb, …).
- Families: volume (tsp, tbsp, cup, ml, l), weight (oz, lb, g, kg), count
  (no unit), and named count units (clove, can, pinch, …) that only add when
  the unit matches.
- `combine(ingredients) -> list[ListLine]`: group by normalized item, sum
  within each family, and keep incompatible parts as `1 + 2 cup` on one line.
  Items with no quantity stay without an amount. Section = most common
  section among the parts (ties go to the first seen).
- Friendly amounts: fractions (½ ⅓ ¼ ⅔ ¾ ⅛), pick the display unit
  (e.g. 12 tsp → ¼ cup), metric stays metric, imperial stays imperial.
- Tests: the onion example, tbsp+cup, oz+lb, g+kg, mixed volume+count,
  salt with no amount, and section ties.

### 4. Notes text (`listtext.py`), test-first
- Sections in a fixed order; skip empty ones and checked items.
  Format as in design §6.6. Test the exact output.

### 5. Login (`auth.py`)
- Login form compares against `APP_PASSWORD` in constant time and sets a signed
  cookie (itsdangerous) that lasts 1 year. `require_login` dependency redirects
  to `/login?next=…` (so the Shortcut's `/add?url=` survives login).
  Simple in-memory rate limit on failed attempts.
- Tests: protected page redirects, wrong password rejected, right password
  sets cookie, `next` is honoured and only allows local paths.

### 6. Extraction
- `schema.py`: dataclasses plus a validator for the JSON in design §6.4.
  Covers `found_recipe`, the multi-recipe warning, and section values limited
  to the fixed list. Tests: valid, missing fields, bad section → Other,
  string quantities ("1/2") → 0.5.
- `llm.py`: Claude call with a JSON-schema / tool-use structured output,
  prompt covering the normalization rules in §6.4, and a small current
  model. Load the `claude-api` skill before writing it to confirm the model
  ID and the structured-output API. Test with a recorded response.
- `transcribe.py`: `Transcriber` protocol plus an OpenAI speech-to-text
  implementation. Reject files over the API size limit with a clear error.
- `fetch.py`: `get_metadata(url)`, `download_audio(url, dir)` (audio-only,
  no ffmpeg), `save_thumbnail`. Pass cookies when configured. Map yt-dlp
  errors to friendly messages (private, login required, not found).
- `web.py`: fetch with httpx, find JSON-LD `Recipe` (including inside
  `@graph`), and otherwise strip HTML to text. Tests with saved HTML fixtures.
- `pipeline.py`: detect platform, then run the caption pass, then the audio
  pass if nothing was found. Use the web path for other sites and the text
  path for pasted text. Report a stage label for progress and delete temporary
  audio. Tests use fakes for fetch, llm and transcriber to cover every branch.

### 7. Jobs (`jobs.py`)
- An `extraction_jobs` row per request, processed by a single worker thread
  from a queue, so only one runs at a time. Jobs still running at startup are
  marked failed. `GET /api/jobs/{id}` returns status, stage, result or error.
- Tests: queued → done with a fake pipeline; an error is recorded; restart
  recovery works.

### 8. Pages
- `home`: recipe cards with thumbnails, search, a week toggle (form POST plus
  a small JS enhancement), and a week count badge.
- `add`: link/text form. `/add?url=` starts the job automatically. The page
  polls the job, then goes to review.
- `review` (new) and `recipe/{id}/edit` share one ingredient-table form: add,
  remove and reorder rows, a section dropdown, and warnings shown at the top.
  Save validates that there is a name and at least one ingredient.
- `recipe/{id}`: view, open the source, edit, and delete (with confirmation).
- `week`: chosen meals with remove buttons, the combined list with
  "have it" checkboxes, Copy list, and Clear week.
- Mobile-first CSS. Route tests with TestClient for each page and form POST.

### 9. Copy and home-screen app
- `copy.js`: use `navigator.clipboard` when in a secure context. Otherwise
  fall back to a hidden textarea plus `execCommand('copy')`, and as a last
  resort show a select-all text box. Show a "Copied" toast.
- `manifest.json`, icons (180/192/512), and Apple meta tags.
- Manual check on the iPhone over LAN HTTP.

### 10. Deployment
- `install.sh` (run on the Pi): apt install python3-venv, create a
  `mealplanner` user, put the code in /opt/meal-planner and data in
  /var/lib/meal-planner, create the venv, copy `.env.example`, and install
  and enable the units.
- Service: uvicorn on 0.0.0.0:8080 with 1 worker, `MemoryMax=300M`,
  `Restart=on-failure`.
- Weekly timer: `pip install -U yt-dlp`, then restart the service.
- Nightly timer: `sqlite3 .backup` into `backups/`, keeping the last 14.
- `update.sh`: git pull, pip install, restart.

### 11. README
- What it is, setup on the Pi, `.env` keys and where to get them, the iOS
  Shortcut steps (share sheet → open `/add?url=`), adding it to the Home
  Screen, Instagram cookies, optional Tailscale + `tailscale serve`, and
  backups and restore.

### 12. Try it for real
- Deploy to the Pi. Test 3 TikToks (recipe in the caption, recipe only spoken,
  no recipe), 2 Instagram reels, and 1 blog. Plan a week of 3 meals and paste
  the list into Notes.
- Check memory use (`systemctl status`) and that Pi-hole still answers DNS
  during an extraction.
- Write down anything that needs fixing as follow-up issues.

## Follow-up tasks

Added after v0.7.0. Each task is one PR with a CHANGELOG entry under
`[Unreleased]`; the design changes they build on are in design 6.1, 6.2.1
and 6.6 (revised 2026-11-29).

### 13. Add page: Paste button and link label (design 6.2.1)
- `platforms.py` (new, stdlib only): move `SOCIAL_PLATFORMS`, `detect_platform`
  and `is_url` out of `fetch.py` (which re-exports them), and add
  `platform_hosts()` so the page can render the domain list. `fetch.py`
  imports yt-dlp, so pages must not import it. Unit test that the list
  matches `detect_platform`, and that importing `app.main` doesn't load yt-dlp.
- `add.html`: a **Paste** button beside the box (`hidden` by default) and a
  muted `aria-live="polite"` label line under it. Render the platform list
  into a `data-` attribute as JSON (Jinja `tojson`, so it stays escaped).
- `app.js`: show Paste only when `navigator.clipboard.readText` exists; on tap,
  replace the box's contents with a non-empty clipboard and refresh the label;
  ignore errors and refusals. Don't start the job. Update the label on `input`
  using the same rules as `is_url` (http/https, a host, no spaces) and the
  rendered domain list (host equal to or ending in `.` + domain).
- Route tests (`test_pages.py`): the Add page renders the Paste button hidden,
  the label region, and a platform list that includes tiktok/instagram/youtube.
- Manual: iPhone over Tailscale HTTPS (Paste shown, iOS paste bubble, label
  for a TikTok link, an Instagram link, a blog link, TikTok's "Check out this
  video! https://…" text → Recipe text); LAN HTTP (Paste hidden).

### 14. This week: Share list (design 6.6)
- `week.html`: a **Share list** button (`hidden` by default) beside Copy list
  in the bottom bar.
- `app.js`: if `navigator.share` exists, show Share list, make it the primary
  button and Copy list the quiet one. On tap: if every line is ticked, show
  "Nothing to share. Everything is ticked."; otherwise call
  `navigator.share({ text })` with the same text Copy uses. An `AbortError`
  (sheet closed) does nothing; any other error runs the copy path and shows
  "Couldn't open sharing, so the list was copied instead."
- Route test: the Week page renders the Share button hidden and Copy visible,
  so the page is unchanged where sharing isn't available.
- README "Copying the list": describe Share list (HTTPS only) alongside Copy.
- Manual: iPhone over Tailscale HTTPS (share to Notes, cancel the sheet,
  everything ticked); LAN HTTP and desktop Firefox (Copy only, as before).

### 15. Cook Mode: cross off ingredients and steps (design 6.1.1)
- `recipe.html`: show the Cook Mode switch whenever JS runs (not only with
  Wake Lock), with a hint for `http://` that the screen may still lock. Give
  the ingredient list and steps hooks for JS (`data-cross-list`).
- `app.js`: turning Cook Mode on adds a `cooking` class to the recipe, opens
  the Steps `<details>`, and wraps each ingredient row's and step's contents
  in a `<button type="button" aria-pressed="false">` (the `data-scaled` amount
  moves with it, so scaling keeps working). A tap toggles `aria-pressed`; the
  first step not crossed off gets `aria-current="step"`. Turning it off
  unwraps the buttons and clears the cross-offs. Wake Lock as today, only
  where `navigator.wakeLock` exists.
- `style.css`: `.cooking` sizes the ingredients and steps at about 1.25×;
  crossed-off items are struck through in `--muted`; the current step gets an
  accent bar and bold text. Buttons look like plain text, keep a ≥44px row and
  a `:focus-visible` outline. Reduced motion respected.
- JS tests (`tests/js/recipe.test.mjs`): on/off; Steps open; cross and uncross;
  current step moves on; off clears; scaling keeps cross-offs; on `http://` the
  switch shows with the hint and no Wake Lock call; Wake Lock taken, released,
  and taken again on returning to the tab. Extend the fake DOM as needed.
- Route test: the recipe page renders the hint and the cross-off hooks.
- Screenshots at 390px and 1280px, light and dark, Cook Mode on with an
  ingredient and a step crossed off. README: describe Cook Mode if it's
  mentioned there. CHANGELOG under `[Unreleased]`.
- Manual: iPhone over Tailscale HTTPS (screen stays awake, cross-offs while
  cooking) and LAN HTTP (works, with the hint).

### 16. Review/edit: one-line ingredient rows on phones (design 6.1.2)
- `_ingredient_row.html`: a summary button (`data-row-summary`,
  `aria-expanded`, `aria-controls` the fields) holding the readable line and
  the section label; fields wrapped in a container JS can collapse. Rendered
  open (no JS = today's form). Server renders the initial line with the
  existing `ingredient_line` filter so it matches the recipe page.
- `app.js`: below 640px (`matchMedia("(max-width: 39.99rem)")`, re-checked on
  change) collapse rows with an ingredient name; open one at a time; move
  focus to the amount on open; rebuild the line from the fields on `input`
  (same format as `ingredient_line`: amount, unit, item, ", note"); new rows
  start open; Remove hides the row, shows "Removed <item>. Undo" for ~5s, and
  Undo restores it in place. The removed row's inputs must not be posted.
- `style.css`: the summary line (readable text, section as a small pill,
  muted "Originally"), the open/closed states, ≥44px targets; hidden above
  640px where rows show all fields as today.
- JS tests (`tests/js/editor.test.mjs`): collapse on phones and not on wide
  screens; open/close and one-at-a-time; focus on open; line follows the
  fields; empty-name rows and new rows open; remove + undo restores in place;
  removed rows aren't posted. Route test: the summary and line render for
  each row, with `ingredient_line` text.
- Screenshots at 390px (collapsed, one open, undo toast) and 1280px, light and
  dark. CHANGELOG under `[Unreleased]`.
- Manual: review a real TikTok extraction on the iPhone.

### 17. Links inside share text (design 6.2.2)
- `platforms.py`: `shared_link(text) -> str | None`. Returns the one
  social-platform link when the text is one line, has exactly one http(s)
  link, and has at most 200 other characters; trims trailing `.,)!`. Unit
  tests first: TikTok/Instagram/YouTube share text, bare links (unchanged
  path), two links, a blog link in text, multi-line recipe text ending in a
  TikTok link, 201 characters of extra text, trailing punctuation.
- `pipeline.py`: use `shared_link(source) or source` before the `is_url`
  check, so the job, `source_url` and platform see only the link. Pipeline
  test with the fake fetcher: share text goes down the social path and saves
  the bare link.
- `app.js` `sourceKind`: the same rule; label "TikTok video (link found in
  the text)". JS tests mirror the Python cases.
- CHANGELOG under `[Unreleased]`. Manual: TikTok "Copy link" → Paste on the
  iPhone, and the Share Sheet Shortcut.
