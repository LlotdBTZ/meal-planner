# Decision log

Significant design and architecture decisions, newest first. The design doc
(`docs/superpowers/specs/2026-11-24-meal-planner-design.md`) says *what* the app does;
this log says *why* it was built that way. Earlier decisions are recorded in the design
doc's revision notes and in PR descriptions.

## 2026-12-09: Photos of a recipe are shrunk in the browser and kept per job on disk

- **Decision:** The Add page takes up to 4 photos (owner's choice). app.js draws each
  to a canvas at most 1568 px on its long side and uploads JPEGs; the server checks
  count, JPEG bytes and a 3 MB cap, keeps them in `work/uploads/job-<id>/` until the
  job ends, and sends them to Claude in one request. The first photo becomes the
  recipe's picture (owner's choice). No database change.
- **Alternatives:** Shrink on the Pi with ffmpeg. One photo only. No picture. Store the
  photos in SQLite, or add a column naming them.
- **Rationale:** iPhone photos are 3-5 MB and often HEIC. The Pi's ffmpeg (Debian
  bookworm, 5.1) can't read HEIC, but Safari can, and shrinking first keeps uploads
  (~300 KB) and Pi memory small. 1568 px is Claude's recommended long side and keeps
  printed text readable (720 px, used for video frames, is too small for a page).
  Keeping photos on disk by job id needs no migration, so rollback stays trivial;
  startup deletes any left by a restart, whose jobs are already marked failed.
- **Code review (#161):** the note goes to Claude in a `<note>` block outside
  `<source>`, because the prompt says text in `<source>` is never followed.
  Photos are shrunk one at a time (memory on iOS). Request bodies are capped by
  `Content-Length` in `app/limits.py`, for every POST, because Starlette saves
  uploads to disk while parsing, before a route can refuse them.

## 2026-12-01: A caption with no amounts doesn't end the job

- **Decision:** If the caption's recipe has no quantity for any ingredient, carry on.
  A photo post reads its photos. A video tries speech-to-text, and if the transcript
  has a recipe (with or without amounts) that's the answer; only if it has none does
  it try the on-screen text. If those steps find nothing, fail, or aren't set up, the
  caption's recipe is kept, so this never turns a result into an error. Any amount
  at all counts as "has amounts".
- **Alternatives:** Photo posts only (the reported case). Always read every source
  and merge them. Ask Claude whether the post likely has more detail elsewhere.
- **Rationale:** Job 49 (a tuna casserole photo post) named its ingredients in the
  caption, so the app stopped there, though a photo listed every amount. The owner
  chose to apply this to videos too (2026-12-01). Spoken recipes rarely give amounts,
  so going on to frames after a names-only transcript would mostly add the cost of
  ~20 images for nothing. Merging would add a second Claude call to every post.

## 2026-12-01: Read TikTok photo posts from the image list in TikTok's own page

- **Decision:** For a photo post (slideshow) whose caption has no recipe, load the
  post's `/video/` page as a desktop browser would, read the image list from its
  embedded data (`__UNIVERSAL_DATA_FOR_REHYDRATION__` → `webapp.video-detail` →
  `itemStruct.imagePost.images`), download up to 20 photos, shrink them with ffmpeg and
  send them to Claude, like video frames.
- **Alternatives:** Wait for yt-dlp to support photos (it has no photo-post code at
  all). Third-party TikTok download sites or APIs, which would send the owner's links
  to an unknown service and break often. The `/photo/` page, which carries no post data
  for the Pi. Sending full-size photos (~2 MB each, ~40 MB a post, too big for one
  request).
- **Rationale:** It uses only TikTok itself and tools already on the Pi, and was
  verified on the Pi with a real post: 20 photos in ~8 s, shrunk in ~18 s, ffmpeg's
  peak 68 MB. The page data isn't a public interface; yt-dlp relies on the same data
  for videos, and if it changes the app says it couldn't get the photos. The page is
  internet data, so photos are only downloaded over https from TikTok's own image
  servers (`*.tiktokcdn.com`, `-us`, `-eu`), capped at 10 MB each, with redirects
  turned off for the page and the photos (a redirect counts as a failure; raised by
  a security review), so a tampered page can't point the Pi elsewhere. About 900 input tokens per shrunk photo, roughly
  $0.04–0.05 a post on Sonnet 5.5.

## 2026-12-01: Read on-screen text from video frames with Claude, using system ffmpeg

- **Decision:** As a backup, when neither a video's caption nor its spoken audio has a
  recipe (or speech-to-text isn't set up or fails), download a small copy of the video
  (720p or less, single file), take up to 20 keyframes at least 2 s apart with the
  system `ffmpeg` (`-skip_frame nokey`), and send them as JPEG images to Claude with the
  caption. Speech-to-text, now optional, runs first. `install.sh` installs `ffmpeg`.
  Without it, the step is skipped.
- **Alternatives:** Speech-to-text only (OpenAI). Frames before speech, the first version
  of this PR, chosen while the owner didn't want OpenAI; once a key was set, the owner
  chose speech first because it costs far less. Another speech-to-text provider (Groq,
  Deepgram). Speech-to-text on the Pi 3, which has too little RAM. A Python video
  library (e.g. PyAV or OpenCV) instead of the ffmpeg binary. Every frame at a fixed
  rate instead of keyframes only.
- **Rationale:** The Claude API takes text, images and PDFs but not audio, so frames
  are the only way to read a video with the Claude key alone. Many recipe videos show
  the ingredients on screen. The ffmpeg binary is one apt package and adds no Python
  dependency; it runs as a child process with an argument list (no shell). Decoding
  only keyframes keeps time and memory down on a Pi 3, inside the service's 300 MB
  `MemoryMax`, and on-screen text stays up for seconds, so the missed frames rarely
  matter. Cost is roughly 1,200 input tokens per 720×1280 frame (about $0.10 for 20 on
  Opus 5.5), against about $0.006 a minute for speech-to-text, which is why frames are
  the backup. Videos with on-screen text and only music are what frames add.

## 2026-11-30: Port 80 by moving Pi-hole's admin page, not a reverse proxy

- **Decision:** The app may listen on port 80 (`PORT=80`) for an address without a port.
  The systemd unit grants only `CAP_NET_BIND_SERVICE` (ambient and bounding set) and keeps
  `NoNewPrivileges`; Pi-hole's admin page moves to another port. 8080 stays the default.
- **Alternatives:** A reverse proxy (Caddy/nginx) on 80 routing by hostname to both apps
  (one more service and ~10–30 MB RAM on a 1 GB Pi), running as root (no), or lowering
  `net.ipv4.ip_unprivileged_port_start` (opens low ports to every user on the Pi).
- **Rationale:** No new software, and the capability is scoped to this one service. It
  is held whatever `PORT` is, by all code in the app's process (including yt-dlp, which
  runs in-process) and its child processes. That's accepted: Pi-hole already holds 53 and
  443, and code running in the app can already read its API keys. The cost is that Pi-hole's admin page needs a port in its URL, and it's visited far less
  often. CSRF checks compare `Origin` to `Host`, so they work on any port.

## 2026-11-30: Refuse cross-site POSTs by `Sec-Fetch-Site`/`Origin`

- **Decision:** `app/csrf.py` middleware returns 403 for any non-GET/HEAD/OPTIONS
  request whose `Sec-Fetch-Site` is not `same-origin` or `none`; when that header is
  missing, `Origin` (if sent) must match the `Host` (host and port). Requests with
  neither header pass. It covers `/login` too (login CSRF, rate-limit burning).
- **Alternatives:** Per-form CSRF tokens (a hidden field on every form and a header on
  every `fetch`, plus storage tied to a session that won't exist when login is off), or
  relying on the `SameSite=Lax` cookie alone (gone once login is optional).
- **Rationale:** Every browser the app targets (Safari 16.4+, Chrome, Firefox) sends
  `Sec-Fetch-Site`, and all send `Origin` on POST, so a header check stops cross-site
  forms with no changes to templates or `app.js`. `same-site` is refused because other
  apps on the Pi (Pi-hole on port 80) or LAN names count as the same site. Letting
  header-less requests through only admits clients a website can't drive.

## 2026-11-30: Login is optional; an empty `APP_PASSWORD` turns it off

- **Decision:** With no `APP_PASSWORD`, `require_login` lets every request through and
  `/login` redirects home (never to its `next=`, so there is no new redirect target).
  With a password set, nothing changes.
- **Alternatives:** Deleting the login code entirely (harder to bring back if the app is
  ever reachable from outside the LAN), or a separate `AUTH_DISABLED` flag (two settings
  for one choice, though it wouldn't fail open if `.env` went missing). Instead, startup
  logs a loud warning whenever login is off, so an accidental fail-open shows up in
  `journalctl`. A missing `.env` also loses the API keys, so it wouldn't go unnoticed.
- **Rationale:** The owner runs it on a trusted home LAN and finds the password a
  nuisance. An empty password used to lock everyone out, so no working setup changes
  meaning. Trade-off: with login off, anyone on the LAN can use the app and spend Claude
  credits, and CSRF protection (which relied on the `SameSite` session cookie) no longer
  applies. The cross-site POST check (entry above) replaces it.

## 2026-11-30: The copied list's text is built only in app.js

- **Decision:** `listText()` in `app/static/app.js` builds the Copy/Share text (plan
  and list) from the page when the button is tapped. `app/listtext.py` is gone and the
  server leaves the copy box empty; it only shows the text if copying fails.
- **Alternatives:** Keep both builders and add a test that they match (still two places
  to change for every format tweak, as #95 needed), or fetch the text from the server on
  each tap (a round trip to the Pi, and Share has to start straight from the tap on iOS).
- **Rationale:** The server's copy was never used without JS: the box is hidden from
  sight, screen readers and the keyboard, and Copy and Share are script-only buttons.
  Reading the page at tap time also means the text always matches what's shown after
  ticks and day changes, with no state to keep in step. Without JS the list is still on
  the page to read or select.

## 2026-11-29: Unused photos are swept at startup, not deleted per job

- **Decision:** At startup, after old jobs are pruned, `jobs.prune_unused_thumbnails`
  deletes app-named photo files older than 7 days that no recipe and no remaining job
  refers to.
- **Alternatives:** Delete each pruned job's photo as it goes (misses photos from jobs
  pruned before this change), or prune on a timer (another moving part on the Pi).
- **Rationale:** One sweep also clears the existing backlog. The age limit means it can
  never remove a photo a job running right now has just saved, and only names the app
  generates are touched. Startup runs at every deploy, which is often enough here.

## 2026-11-29: Fixes from the whole-repo code review

- **Decision:** Four fixes. (1) Amounts must be finite and at most 10,000
  (`recipes.MAX_QUANTITY`); bad amounts already saved read back as "no amount".
  (2) Migration 3 adds `extraction_jobs.saved_recipe_id`, so a review saves once, and a
  thumbnail is only deleted when no recipe uses it. (3) Page and thumbnail downloads are
  streamed and stop at their size limits. (4) `/add?url=` starts on its own only when
  `Sec-Fetch-Site` is `none` (the Shortcut, a typed address) or `same-origin` (after
  login); otherwise it fills in the box and waits for a tap.
- **Alternatives:** For (4), dropping autostart entirely (an extra tap for every
  Shortcut share), or refusing private and loopback addresses in `fetch_page` (needs DNS
  checks that redirects and DNS rebinding can get around). For (2), deleting the job on
  save, which loses track of the recipe it became.
- **Rationale:** Each fix is the smallest one that closes the bug. The new column is
  additive, so automatic rollback still works. Browsers without `Sec-Fetch-Site` just
  need one tap. A user can still paste a LAN address themselves; that is their choice.

## 2026-11-29: One optional day per meal, stored on `week_selection` (#77, v0.17.0)

- **Decision:** Migration 2 adds a nullable `week_selection.day INTEGER CHECK (day
  BETWEEN 0 AND 6)` column, where 0 is Monday and NULL means "no day yet". A meal has at
  most one day. It has no dates and no meal slots. Removing a meal from the week also
  removes its day.
- **Alternatives:** A separate `week_plan(recipe_id, day)` table, which would allow a
  meal on several days. Real dates, which would allow past and future weeks. A
  Sunday-first week.
- **Rationale:** One column is the smallest change that matches the design ("one day per
  meal in this week"). Adding a column keeps the migration additive, so automatic
  rollback to v0.16.0 still works on the migrated database. Dates and several weeks are
  still non-goals. Monday-first matches how the owner plans the week and can be changed
  later (see TODO.md).

## 2026-11-29: Undo tokens get a separate `days` key (#77)

- **Decision:** The signed Undo snapshot keeps `meals` as `[id, added_at]` pairs and adds
  `days: [[id, day], …]` alongside them.
- **Alternatives:** Make each `meals` entry `[id, added_at, day]`.
- **Rationale:** After an automatic rollback, the previous release must still read a
  token issued by the new one. It unpacks two values per meal and ignores keys it doesn't
  know. Tokens issued before days existed simply have no `days` key.

## 2026-11-29: The grocery list follows the order meals were added, not their days (#77)

- **Decision:** `combine_meals` gets meals in the order they were added. Meals are
  grouped by day only in the meals list and the plan text.
- **Alternatives:** Combine in day order.
- **Rationale:** With JS, picking a day moves the meal without a reload. If the list
  depended on day order, its order and its "which meals need this" notes would change
  silently or go out of date. One grocery list for the whole week is still the goal.

## 2026-11-29: Days save on change, one save at a time per meal, with a no-JS fallback (#77)

- **Decision:** With JS, changing the picker moves the row right away and sends a POST
  with fetch. Saves for one meal are chained, and a newer pick replaces an older one
  before it is sent. If the server answers with an error, the meal goes back to its
  saved day. If there is no answer, the meal stays put and the toast says to refresh.
  Without JS, a **Set** button submits the form, and errors redirect to
  `/week?day_failed=…`.
- **Alternatives:** Keep the Set button with JS too. Reload the page after each save.
  Allow saves in parallel.
- **Rationale:** This is progressive enhancement, as CLAUDE.md requires. On a desktop,
  each arrow-key step on a select fires a `change` event, so parallel saves could finish
  out of order. When a request times out, the server may or may not have saved, so
  moving the meal back could be wrong either way.

## 2026-11-29: Page transitions use CSS view transitions only (#74, v0.16.0)

- **Decision:** `@view-transition { navigation: auto; }` applies only inside
  `prefers-reduced-motion: no-preference`. Recipe photos share
  `view-transition-name: photo-<id>`, set with an inline `style` in the templates. The
  tab bar has its own name, so it stays still.
- **Alternatives:** A JS router or animation library. No animation at all.
- **Rationale:** It needs no JS and no dependency, and browsers without support simply
  navigate as before. Reduce Motion turns it off. The trade-off: a future
  Content-Security-Policy must allow inline styles, or these names must move into CSS
  (see TODO.md).

## 2026-11-29: Delete is a small text button under Edit (#75, v0.16.0)

- **Decision:** On the recipe page, Edit recipe is the full-width primary button, and
  Delete is a small red text button below it. Delete still asks for confirmation.
- **Alternatives:** Two buttons of the same size side by side, which was the old layout.
- **Rationale:** This follows "one primary action per screen" and makes a destructive
  tap less likely. The tap target still meets `--tap`.
