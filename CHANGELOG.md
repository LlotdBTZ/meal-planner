# Changelog

All notable changes to this project are noted here. Versions follow
[Semantic Versioning](https://semver.org/); releases are tagged `vX.Y.Z` on `main`.

## [Unreleased]

## [0.25.0] - 2026-12-09

### Added

- Add a recipe from photos of it: a cookbook page, a recipe card, a magazine. On the
  Add page, **Add photos** takes or picks up to 4 photos (for a recipe across two
  pages, or a card's front and back). Anything typed in the box is sent with them
  as a note ("only the sauce", "serves 6"). The phone shrinks the photos before
  sending them, so it works on plain LAN HTTP and needs nothing new on the Pi. The
  first photo becomes the recipe's picture, and the review page warns you to check
  the amounts. Each import is one Claude request with the photos.

### Changed

- The app refuses a request body that's too big before reading it: about 12 MB for
  an import, 1 MB for any other form (far more than a recipe needs), with a
  plain-English message. A body sent without a length is refused too.

## [0.24.2] - 2026-12-02

### Added

- The Pi's log now says how long each step of an import took, and the whole
  import, for example `Job 52: Reading the caption… took 41.0 s`. See them with
  `journalctl -u meal-planner | grep 'Job '`. Only step names and times are
  logged, never the link or the post's text.

### Changed

- The app's own log lines now reach the journal at info level, not only warnings,
  and each starts with its level and module (e.g. `WARNING app.extraction.pipeline:`).

## [0.24.1] - 2026-12-01

### Fixed

- If Claude fails while reading a transcript (for example a timeout at high effort),
  the job no longer fails: it goes on to the on-screen text, or keeps the caption's
  recipe. If Claude fails on the caption itself, the photos, speech or on-screen
  text are still tried.
- When a recipe comes only from a caption with no amounts because the photos or
  video couldn't add to it, it now says so in a warning.
- At low and medium effort, each Claude request gets two 90-second tries (was three
  2-minute ones), so a long video can't outlast the Add page's 15-minute wait at
  any effort.
- An error no longer says the on-screen text had no recipe "either" when the speech
  was never read.

## [0.24.0] - 2026-12-01

### Changed

- A caption that names the ingredients but gives no amounts no longer ends the job.
  A TikTok photo post then reads its photos, and a video tries its speech and then
  its on-screen text, so amounts shown in a picture are found. If none of those has
  a recipe, the caption's version is kept, as before.

## [0.23.1] - 2026-12-01

### Fixed

- At high effort and above (`CLAUDE_EFFORT`), a slow job no longer outlasts the Add
  page's wait: each Claude request gets one 3-minute try instead of up to three
  5-minute ones, and the Add page now waits about 15 minutes instead of 10.
- A Claude request that times out now says Claude took too long, not "Check the Pi's
  internet". At high effort it also suggests a lower `CLAUDE_EFFORT`, as does running
  out of room while thinking (which used to say the recipe was too long).
- When speech-to-text fails and the on-screen text then finds nothing (or fails), the
  error now names the transcription problem too, so a broken `TRANSCRIBE_API_KEY`
  isn't hidden behind "Couldn't find a recipe".

## [0.23.0] - 2026-12-01

### Added

- `CLAUDE_EFFORT` in `.env` sets how hard Claude thinks when reading a recipe (`low`,
  `medium`, `high`, `xhigh` or `max`; default `low`, as before). Higher effort gets
  more room and time per request, so a long think isn't cut off.

## [0.22.0] - 2026-12-01

### Added

- TikTok photo posts (slideshows) whose caption has no recipe are now read from their
  photos: the app downloads up to 20 of them from TikTok, shrinks them with `ffmpeg`,
  and Claude reads the recipe from the text on them. The recipe comes with a reminder
  to check the amounts. This needs `ffmpeg` on the Pi (installed since v0.21.0).

## [0.21.1] - 2026-12-01

### Fixed

- TikTok photo posts (slideshows) no longer fail with "That link isn't supported". The
  app reads them through their video link, which yt-dlp can open, so a recipe in the
  caption is found. If the caption has no recipe, the app says the recipe is probably
  in the photos (which it can't read yet) instead of transcribing the background music.

## [0.21.0] - 2026-12-01

### Added

- When neither a video's caption nor its spoken audio has a recipe, Claude now reads the
  recipe from text shown in the video: the app takes up to 20 still frames with
  `ffmpeg` and sends them with the caption. This backup needs no extra API key, also
  runs when speech-to-text isn't set up or fails, and the recipe comes with a reminder
  to check the amounts. Speech-to-text (`TRANSCRIBE_API_KEY`) is now optional and runs
  first, as it costs far less. Existing installs need `ffmpeg` once:
  `sudo apt-get install -y ffmpeg && sudo systemctl restart meal-planner`.

## [0.20.1] - 2026-12-01

### Fixed

- If the app isn't allowed to use its port (e.g. `PORT=80` with a service file from before
  v0.20.0), it now stops with a plain-English message in its log saying how to fix it,
  instead of a bare "permission denied" while systemd restarts it every few seconds.
- If `TRANSCRIBE_API_KEY` holds an Anthropic (Claude) key, the app now warns in its log
  at startup. It must be an OpenAI key, or empty to read captions only; before, the
  mix-up only showed up as "key missing or invalid" on the first spoken-recipe video.
- README: the Pi-hole port command keeps Pi-hole's HTTPS admin page (443), and the iOS
  Shortcut step uses the default address.

## [0.20.0] - 2026-11-30

### Added

- The app can run on port 80, so it opens at a plain address like `http://meal.plans/`
  with no `:8080`. The README's "A simple address" section covers the Pi-hole name, moving
  Pi-hole's admin page off port 80, and setting `PORT=80`. Existing installs re-run
  `deploy/install.sh` once to pick up the updated service.

## [0.19.0] - 2026-11-30

### Changed

- Login is now optional. Leave `APP_PASSWORD` empty in `.env` and every page opens
  without a password (before, an empty password meant nobody could log in). Set it
  again to turn login back on. With login off, the app logs a warning at startup (#108).

### Security

- Changes (saving, deleting, planning, logging in) sent from another website are now
  refused, so a page you visit can't quietly clear your week or delete a recipe. The app
  checks the browser's `Sec-Fetch-Site` and `Origin` headers on every POST (#109).

## [0.18.2] - 2026-11-30

### Fixed

- If Copy list can't copy automatically (more likely on a plain http:// address), the
  list now shows in a short box with a **Select all** button under it, so it's easy
  to select again and copy by hand. The box can be reached by keyboard and is
  labelled for screen readers (#105).

### Changed

- Behind the scenes: a new push to a pull request now cancels that PR's older checks,
  and a release is never cancelled partway (#104).

## [0.18.1] - 2026-11-30

### Changed

- Behind the scenes only; nothing looks or works differently. The text that Copy list
  and Share list send is now put together in one place instead of two, so it can't
  drift apart (#99), and the tests now use the app's real timing limits for the Add
  page and for saving ticks (#100).

## [0.18.0] - 2026-11-30

### Changed

- The copied or shared grocery list is easier to read: each item now starts with
  "- ", and there's a blank line between store sections.

## [0.17.5] - 2026-11-30

### Fixed

- Cook Mode: turning it off straight after turning it on no longer leaves the screen
  kept awake.
- Some recipe websites list all the ingredients as one piece of text. That's now read as
  one line instead of one line per letter.
- An amount like "-2" now says it isn't an amount, instead of being saved as 2.
- The ingredient fields on the Check and Edit recipe pages are a little taller, so
  they're easier to tap, and each one now has a proper label for screen readers.

## [0.17.4] - 2026-11-30

### Fixed

- Photos downloaded for recipes you imported but never saved are now deleted after 7 days
  (when the app restarts, such as at each update), instead of staying on the Pi forever.

## [0.17.3] - 2026-11-30

### Fixed

- Cancel on the Edit recipe form goes back to the recipe again after a save that needed
  fixing, instead of an error page.
- A recipe is no longer lost because its photo couldn't be saved. The recipe is kept,
  just without a photo. Photos given as a relative link on a web page now load.
- Get recipe with an expired login goes to the login page and back to Add, instead of
  showing "Not logged in" over and over. A problem on the app's side no longer says to
  check your Wi-Fi.
- Each deploy keeps its own copy of the database from before the upgrade (the newest 3),
  so that night's backup can't replace it. This starts with the deploy after this one.

## [0.17.2] - 2026-11-30

### Fixed

- Recipe notes keep their line breaks when saved.
- A Servings value like "²" now shows "Servings should be a whole number" instead of an
  error page.
- If your login has expired when you tap a button that changes something, logging in again
  brings you back to the page you were on instead of an error page. Tap the button again.
- The Add page no longer shows "Starting…" forever. If the app loses track of the recipe,
  can't be reached for a while, or takes more than about ten minutes, it says so and lets
  you try again.
- Without JavaScript, adding or removing a meal from a search with `&`, `#`, `%` or `+` in
  it now returns to the same search.

## [0.17.1] - 2026-11-30

### Fixed

- An amount like "inf" or "1e308" is no longer accepted, and one saved earlier no longer
  breaks This week. Amounts must be a number up to 10,000.
- Saving a reviewed recipe twice (a double tap, or Back then Save) no longer makes a copy.
  It goes to the recipe already saved. Deleting a recipe no longer removes a photo that
  another recipe still shows.
- A very large page or image linked from a recipe can no longer run the Pi out of memory.
  Downloads stop as soon as they pass their size limit.

### Security

- A link to the Add page from another website now only fills in the box, and nothing
  starts until you tap Get recipe. Sharing from TikTok or Instagram with the iPhone
  Shortcut still starts straight away.
- The upgrade adds one column to the database (which recipe each review was saved as).
  Rolling back to 0.17.0 still works.

## [0.17.0] - 2026-11-30

### Added

- This week: put each meal on a day of the week with the picker beside it. Meals are grouped
  under their day, Monday first, and the copied or shared list starts with the plan
  ("Mon: Tacos"). The grocery list is still one list for the whole week.
- The upgrade adds one column to the database (each meal's day). Meals already picked keep
  their place with no day, and rolling back to 0.16.0 still works.

## [0.16.0] - 2026-11-30

### Added

- Moving between pages cross-fades, and a recipe's photo glides from its card into the recipe
  page (iOS 18.2 or later). It's off when Reduce Motion is on.

### Changed

- Recipe page: Edit recipe is now a full-width button, and Delete is a small red text button
  under it instead of a same-sized button beside it. Deleting still asks first.

## [0.15.1] - 2026-11-30

### Changed

- Phones: the tab bar's labels (Recipes, Add, This week) are a little bigger and easier to
  read.

## [0.15.0] - 2026-11-30

### Added

- This week: with two or more meals, each grocery item says which meals need it, in small
  text under the item ("Birria Tacos, Garlic Shrimp Pasta"). The copied list is unchanged.

## [0.14.0] - 2026-11-30

### Changed

- Recipes: the search box filters the recipes as you type, instead of waiting for Search.
  Widening a search brings recipes back, and the search stays in the address.

## [0.13.0] - 2026-11-30

### Changed

- This week: removing a meal or clearing the week can be undone. The top of the page says
  "Removed Tacos." or "Cleared the week." with an Undo button for 10 minutes, which puts the
  meals back in their old order (and the ticks, after a clear). Clear week no longer asks
  for confirmation.

## [0.12.0] - 2026-11-30

### Changed

- Add: while a recipe is being fetched, each step shows in a list ("Fetching the post",
  "Reading the caption", "Listening to the video"…) with a tick when it's done, instead of a
  single changing line. If it fails, the step it stopped at is marked and the list stays.
- Buttons that can't be used right now (like Get recipe while a recipe is being fetched) look
  dimmed.

## [0.11.1] - 2026-11-30

### Fixed

- A phone turned sideways got the laptop layout (tab bar at the top, two columns), which
  left almost no room for the page. It now keeps the phone layout; the laptop layout needs
  enough height as well as width.

## [0.11.0] - 2026-11-30

### Changed

- Deploying by hand (`sudo deploy/update.sh`) no longer reinstalls the release that's
  already running and healthy; it says so and stops. `--force` reinstalls anyway, and a
  running release that isn't answering is still reinstalled.

## [0.10.2] - 2026-11-30

### Fixed

- This week: a tick that gets no answer from the Pi within 8 seconds (for example, the
  phone has dropped to mobile data, where the Pi can't be reached) is now undone with a
  message, instead of staying ticked while the request hangs.

## [0.10.1] - 2026-11-30

### Fixed

- Pages could look like the very first release (navy colours, a full-width tab bar, huge
  photos on This week) because Safari kept an old copy of the stylesheet. The stylesheet,
  script and icons now get a new address whenever they change, and the browser checks with
  the Pi before reusing a saved copy.

## [0.10.0] - 2026-11-30

### Added

- Add: share text around a TikTok, Instagram or YouTube link (like TikTok's "Check out
  @chef's video! https://…") now fetches that link instead of failing as recipe text, and
  the label says "link found in the text". Longer or multi-line text is still read as a recipe.
- Checking or editing a recipe on a phone: each ingredient shows as one readable line
  ("2 lb beef chuck, cubed") with its store section; tap it to edit its fields. Rows without
  a name start open. Removing an ingredient can be undone for a few seconds.
- Recipe: Cook Mode now makes the ingredients and steps bigger, opens the steps, and lets you
  tap an ingredient or step to cross it off as you go, with the next step highlighted.
  Cross-offs aren't saved and clear when Cook Mode is turned off.

### Changed

- Recipe: Cook Mode also works on the plain `http://` address; only keeping the screen awake
  needs `https://`, and a note says so. If the screen can't be kept awake, Cook Mode stays on
  and says so instead of switching itself off.

### Fixed

- This week: ticks show straight away. If one can't be saved (flaky Wi-Fi, server error) it's
  undone and a message says so, instead of silently doing nothing. A tick after the login
  expired used to look saved when it wasn't; now the login page opens.
- Recipes: adding a meal to the week after the login expired no longer shows it as added;
  the login page opens instead.

## [0.9.0] - 2026-11-29

### Added

- This week: a Share list button sends the grocery list through the iPhone share sheet,
  straight to Notes or Reminders (needs the app's `https://` address). Copy list is still
  beside it, and is the only button on plain `http://`.

### Fixed

- Add page: while a recipe is being fetched, **Get recipe** is disabled again (since v0.8.0
  the Paste button was disabled instead, so a second tap could start a second fetch), and
  after a failure it's Get recipe, not Paste, that changes to "Try again".

## [0.8.0] - 2026-11-29

### Added

- Add page: a Paste button fills the box from the clipboard (needs the app's
  `https://` address), and a label under the box says what the app will read
  it as: TikTok video, Instagram post, YouTube video, Web page, or Recipe text.

## [0.7.0] - 2026-11-29

### Changed

- Layout adapts to the screen: phones keep the bottom tab bar. On laptops and
  tablets the tab bar moves to the top, recipes show the photo beside the
  ingredients, and This week puts the meals beside the grocery list. Desktops
  get a wider recipe grid. Hover effects only appear with a mouse or trackpad.

### Fixed

- The Add page no longer shows "Starting…" before a recipe has been submitted.

## [0.6.0] - 2026-11-29

### Added

- Recipe page: ½× / 1× / 2× buttons scale the amounts and servings shown
  (the grocery list is unchanged), and a Cook Mode switch keeps the screen
  awake while cooking. Cook Mode needs the app's `https://` address.

### Changed

- New look: dark, iPhone-style screens with photo recipe cards, a floating tab
  bar, a full-width photo on each recipe, and the grocery list in grouped cards.
  Follows the phone's light/dark setting.
- Recipe cards show servings and ingredient count; a recipe shows where it came
  from ("From TikTok", "From seriouseats.com") and lists amounts in their own column.

## [0.5.0] - 2026-11-24

### Changed

- Deploys check that `/health` reports the version just deployed, not just that it
  answers, so a restart that left the old code running rolls back instead of passing.
  Releases before 0.4.0 (which don't report a version) still only need to answer. The
  auto-deploy timer runs the *deployed* `update.sh`, so this takes effect for deploys
  made after the release containing it is running.

## [0.4.0] - 2026-11-24

### Added

- `/health` reports the running version (`{"status": "ok", "version": "X.Y.Z"}`), so a
  deploy can be confirmed from any device on the network without SSH.

## [0.3.1] - 2026-11-24

CI, supply-chain, and developer-tooling hardening. The app, its runtime dependencies, and
the deploy scripts are unchanged from 0.3.0.

### Added

- A versioned pre-commit hook (`scripts/git-hooks/pre-commit`) that blocks commits
  containing secrets (gitleaks) and runs ruff on staged Python files. Install it with the
  `ln -sf` line in the README's Development section.

### Changed

- Dev tools and the build backend are locked with hashes in `requirements-dev.txt`, and
  `scripts/lock-deps.sh` regenerates both lock files. Dev setup in the README changed.

### Security

- CI audits the locked dependencies (runtime and dev tools) with pip-audit on every PR
  and push, and weekly to catch newly published advisories. It's a required check on `main`.
- Release tags (`v*`) are protected by repository rulesets: once pushed they can't be
  moved or deleted, and only repo admins can create them.
- CI checks the GitHub Actions workflows with zizmor (security) and actionlint
  (correctness); both are required checks on `main`.
- Dependabot waits 7 days before proposing a new dependency or action release, so a
  compromised release is usually caught first. Security updates aren't delayed.
- OpenSSF Scorecard grades the repo's supply-chain practices weekly and on every push to
  `main`, with results in GitHub code scanning.

## [0.3.0] - 2026-11-24

### Added

- MIT license, a security policy with private vulnerability reporting, and issue templates.
- `install.sh` warns when the kernel's memory controller is off (the default on Raspberry
  Pi), since the app's memory cap can't work without it.

### Fixed

- Login redirects refuse targets containing control characters; browsers drop tabs and
  newlines, so `/<tab>/evil.example` could redirect off-site.
- The recipe editor ignores file uploads in text fields instead of failing with a server
  error.
- The jobs API only returns error messages written for the user, never internal details.
- The extraction worker closes its database connection on shutdown, and the editor closes
  uploaded files after reading the form.

### Changed

- Deploys are reproducible: `requirements.txt` locks exact runtime versions with hashes.
  CI tests those versions and the Pi installs exactly them (yt-dlp still self-updates).
- CI enforces type checking (mypy), a 95% test-coverage floor, and security lint (ruff `S`
  rules). Unclosed files or connections in tests now fail the run.

## [0.2.0] - 2026-11-24

### Added

- Releases deploy themselves: the Pi checks for a new `vX.Y.Z` tag every 15 minutes,
  deploys it, and rolls back to the previous release if the health check fails.
- `deploy/update.sh` keeps a skip list: releases that failed, and newer releases after a
  manual rollback, aren't deployed automatically until you deploy them by hand.
- CI for a public repo: gitleaks secret scanning, shellcheck, CodeQL, Dependabot, actions
  pinned to commit SHAs, and a release workflow that publishes GitHub Releases from this
  file.

### Changed

- The repository is public. Secret scanning and push protection are on, and `main` is
  protected (PR, linear history, required checks).

## [0.1.0] - 2026-11-24

First release.

### Added

- Paste or share a TikTok, Instagram, or blog link (or paste a caption) to pull out the
  recipe name and ingredients: caption first, then spoken audio via speech-to-text, and
  schema.org recipe data on blog pages. Runs as a background job with live progress.
- Review and edit screen before saving, with warnings and the original ingredient text.
- Recipe list with search, recipe pages, editing, and deleting.
- This week: pick meals and get one grocery list grouped by aisle, with amounts converted
  and added up, and "already have it" ticks.
- Copy list as plain text for iPhone Notes, with a fallback for plain HTTP.
- Single-password login with a one-year session cookie and a failed-login limit.
- Add to Home Screen: web app manifest, icons, and Apple meta tags.
- Raspberry Pi deployment: `install.sh`, tagged-release `update.sh` with backup and health
  check, a memory-capped systemd service, nightly database backups (14 kept), and weekly
  yt-dlp updates.
- README covering setup, the iOS share-sheet Shortcut, Instagram cookies, optional
  Tailscale HTTPS, and backup and restore.

[Unreleased]: https://github.com/LlotdBTZ/meal-planner/compare/v0.25.0...HEAD
[0.25.0]: https://github.com/LlotdBTZ/meal-planner/compare/v0.24.2...v0.25.0
[0.24.2]: https://github.com/LlotdBTZ/meal-planner/compare/v0.24.1...v0.24.2
[0.24.1]: https://github.com/LlotdBTZ/meal-planner/compare/v0.24.0...v0.24.1
[0.24.0]: https://github.com/LlotdBTZ/meal-planner/compare/v0.23.1...v0.24.0
[0.23.1]: https://github.com/LlotdBTZ/meal-planner/compare/v0.23.0...v0.23.1
[0.23.0]: https://github.com/LlotdBTZ/meal-planner/compare/v0.22.0...v0.23.0
[0.22.0]: https://github.com/LlotdBTZ/meal-planner/compare/v0.21.1...v0.22.0
[0.21.1]: https://github.com/LlotdBTZ/meal-planner/compare/v0.21.0...v0.21.1
[0.21.0]: https://github.com/LlotdBTZ/meal-planner/compare/v0.20.1...v0.21.0
[0.20.1]: https://github.com/LlotdBTZ/meal-planner/compare/v0.20.0...v0.20.1
[0.20.0]: https://github.com/LlotdBTZ/meal-planner/compare/v0.19.0...v0.20.0
[0.19.0]: https://github.com/LlotdBTZ/meal-planner/compare/v0.18.2...v0.19.0
[0.18.2]: https://github.com/LlotdBTZ/meal-planner/compare/v0.18.1...v0.18.2
[0.18.1]: https://github.com/LlotdBTZ/meal-planner/compare/v0.18.0...v0.18.1
[0.18.0]: https://github.com/LlotdBTZ/meal-planner/compare/v0.17.5...v0.18.0
[0.17.5]: https://github.com/LlotdBTZ/meal-planner/compare/v0.17.4...v0.17.5
[0.17.4]: https://github.com/LlotdBTZ/meal-planner/compare/v0.17.3...v0.17.4
[0.17.3]: https://github.com/LlotdBTZ/meal-planner/compare/v0.17.2...v0.17.3
[0.17.2]: https://github.com/LlotdBTZ/meal-planner/compare/v0.17.1...v0.17.2
[0.17.1]: https://github.com/LlotdBTZ/meal-planner/compare/v0.17.0...v0.17.1
[0.17.0]: https://github.com/LlotdBTZ/meal-planner/compare/v0.16.0...v0.17.0
[0.16.0]: https://github.com/LlotdBTZ/meal-planner/compare/v0.15.1...v0.16.0
[0.15.1]: https://github.com/LlotdBTZ/meal-planner/compare/v0.15.0...v0.15.1
[0.15.0]: https://github.com/LlotdBTZ/meal-planner/compare/v0.14.0...v0.15.0
[0.14.0]: https://github.com/LlotdBTZ/meal-planner/compare/v0.13.0...v0.14.0
[0.13.0]: https://github.com/LlotdBTZ/meal-planner/compare/v0.12.0...v0.13.0
[0.12.0]: https://github.com/LlotdBTZ/meal-planner/compare/v0.11.1...v0.12.0
[0.11.1]: https://github.com/LlotdBTZ/meal-planner/compare/v0.11.0...v0.11.1
[0.11.0]: https://github.com/LlotdBTZ/meal-planner/compare/v0.10.2...v0.11.0
[0.10.2]: https://github.com/LlotdBTZ/meal-planner/compare/v0.10.1...v0.10.2
[0.10.1]: https://github.com/LlotdBTZ/meal-planner/compare/v0.10.0...v0.10.1
[0.10.0]: https://github.com/LlotdBTZ/meal-planner/compare/v0.9.0...v0.10.0
[0.9.0]: https://github.com/LlotdBTZ/meal-planner/compare/v0.8.0...v0.9.0
[0.8.0]: https://github.com/LlotdBTZ/meal-planner/compare/v0.7.0...v0.8.0
[0.7.0]: https://github.com/LlotdBTZ/meal-planner/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/LlotdBTZ/meal-planner/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/LlotdBTZ/meal-planner/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/LlotdBTZ/meal-planner/compare/v0.3.1...v0.4.0
[0.3.1]: https://github.com/LlotdBTZ/meal-planner/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/LlotdBTZ/meal-planner/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/LlotdBTZ/meal-planner/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/LlotdBTZ/meal-planner/releases/tag/v0.1.0
