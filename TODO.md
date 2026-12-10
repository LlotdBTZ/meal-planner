# TODO

## Start here next time

- **v0.25.0 (2026-12-09, release PR):** photos of a recipe on the Add page (#161; design
  6.2.3, `docs/DECISIONS.md`): up to 4, shrunk in the browser, first one becomes the
  picture; plus request body limits (`app/limits.py`). #162 fixed the zizmor check that
  failed every PR (codeql-action pin comments now name v4.39.5). **Not yet tried on the
  iPhone with a real photo through Claude:** after deploying, check a camera photo (HEIC,
  EXIF rotation) and a two-page recipe, and note the time (`journalctl -u meal-planner |
  grep 'Job '`), memory and cost of one import. Four Dependabot PRs need a rebase to
  pick up #162.
- **Current state (2026-12-01):** v0.24.1 is tagged (on #147's commit `9214318`),
  released, and running on the Pi (`/health` reports 0.24.1; the owner deployed it at
  17:02, which kept `meal-planner-before-v0.24.1-…`; verified with the app's own
  settings: Haiku 5.5 at `max`, 32,000 tokens, one 180 s try, no warnings). Twice
  today the timer ran seconds before a tag was pushed and a forced deploy over SSH
  needed a `sudo` password. When it does, wait for the timer (~15 min) or run
  `sudo deploy/update.sh --auto` on the Pi. Plain `update.sh` doesn't fetch, so it
  misses a just-pushed tag. v0.24.1 (#146) fixes findings from a second code review
  (#138–#145): a Claude failure reading the **transcript** no longer fails the job (it
  goes on to the frames or keeps the caption's recipe), and one on the **caption**
  still tries the photos, speech or frames, naming both failures if those fail too;
  falling back to a caption with no amounts adds a warning ("The caption gives no
  amounts, and the photos/video couldn't be read or had no recipe…"); `low`/`medium`
  get two 90 s tries (was three 120 s), so every effort's worst case is 180 s per
  Claude call (~9 min per job) within the Add page's ~15 min; "had no recipe
  either" is gone where the speech never ran; and the lower-effort hint checks the
  effort name. Not changed (owner's call): one amount counts as "has amounts".
  v0.24.0 (#141) **reads past a caption that
  gives no amounts**: found with job 49, a TikTok photo post (tuna noodle casserole)
  whose caption named the ingredients, so the app stopped there and never read the
  photo listing every amount. Now, if no ingredient from the caption has a quantity,
  a photo post reads its photos, and a video tries speech-to-text (a transcript
  recipe ends it, even without amounts) and then the on-screen text. If those find
  nothing, fail, or aren't set up, the caption's recipe is kept (design §6.2 step 3a,
  `docs/DECISIONS.md`). Such posts now cost one more step and take longer (job 49's
  caption call alone took 71 s at `max`). **Checked on the Pi:** the same post
  (job 50, 2026-12-01 16:29, shared as `tiktok.com/t/ZPNCkJ31v/`) went caption →
  photos and came back as "Creamy Tuna Noodle Casserole" with 14 ingredients and
  amounts matching the photo (8 oz egg noodles, 2 cans tuna, 1½ cups broth, 2 + 1
  tbsp butter, …), 8 steps, and the "Read from the post's photos" warning, in 114 s;
  memory peaked at 138 MB. #141's Python 3.13 CI job hung for 11 minutes on
  `apt-get install ffmpeg` and passed on a rerun; since #150 only the 3.11 job
  installs ffmpeg (3.13 skips the two real-ffmpeg tests, 52 s instead of ~66 s).
  v0.23.1 (#138) fixed findings from
  a code review of the day's work (#118–#137): at `high` and above each Claude request
  gets **one 180 s try** (`max_retries=0`; was 300 s with 2 SDK retries, up to ~15
  min per call), so a job's Claude time stays under ~9 minutes, and the Add page
  waits ~15 minutes (`MAX_POLLS` 900, was 600). A timeout now says Claude took too
  long (not "check the Pi's internet"); running out of `max_tokens` at high effort
  says Claude ran out of room while thinking; both suggest a lower `CLAUDE_EFFORT`. A
  failed transcription is now named when the on-screen text then fails or finds
  nothing. Trade-off: at `high`+ a one-off 429 or 5xx isn't retried either.
  v0.23.0 (#135) made **effort** a setting: `CLAUDE_EFFORT` in
  `.env` (`low`/`medium`/`high`/`xhigh`/`max`, default `low`, case-insensitive; an
  unknown value falls back to `low` with a startup warning). At `high` and above each
  Claude request gets `max_tokens` 32,000 (not 16,000), because thinking counts toward
  `max_tokens`. **The Pi runs Haiku 5.5 at `max`** (owner's choice;
  `CLAUDE_EFFORT=max` in `/etc/meal-planner/.env`; verified on v0.23.1 with the app's
  own settings and `ClaudeExtractor`: max, 32,000 tokens, 180 s, 0 retries; no
  warnings). v0.22.0 (#128) reads a TikTok **photo post** whose caption
  has no recipe from its slideshow photos: the `/video/` page's embedded data
  (`__UNIVERSAL_DATA_FOR_REHYDRATION__` → `imagePost.images`) lists them; up to 20 are
  downloaded (https, TikTok image servers only, 10 MB cap, **no redirects**: a
  security review found an allowlist bypass through redirects, fixed before merge),
  shrunk to 720 px with ffmpeg and sent to Claude. **Checked on the Pi:** the chicken
  pot pie post (job 39, 2026-12-01 10:52) came back as "Chicken Pot Pie" with 15
  ingredients matching the photos, in 49 s, with useful warnings (pea and thyme
  amounts missing, oven temperature differs between steps). The app's memory peaked
  at 165 MB of 300 MB (P3 below). v0.21.1 (#125) made photo posts
  open at all: short links are resolved by reading their redirect and the post is read
  as `/@user/video/<id>`. Its caption path works on the Pi (job 38: the
  comedinewithbrie_ post, 12 ingredients, on Sonnet 5.5). `ffmpeg` is installed on the Pi. The Pi now
  uses **Claude Haiku 5.5** (`CLAUDE_MODEL=claude-haiku-5-5` in
  `/etc/meal-planner/.env`, owner's choice 2026-12-01 15:08; verified with the app's own
  `get_settings()` after the restart). Before that it ran Sonnet 5.5 for most of
  2026-12-01 (the jobs 38–46 checks below). Haiku 5.5 costs $0.10 / $0.50 per million
  tokens (prompts up to 100K tokens; $0.50 / $2.50 above), against $2 / $10 for Sonnet
  5.5 and $4 / $20 for Opus 5.5. Effort was fixed at `low` until v0.23.0; Sonnet's
  jobs and Haiku's first (job 47) ran at `low`. Haiku has
  **no server-side fallback**: the request still sends `fallbacks="default"`, which is
  accepted, but a refusal stays a refusal ("Claude declined to read this post"). The
  code default stays `claude-opus-5-5`; switching is
  `sudo sed -i 's/^CLAUDE_MODEL=.*/CLAUDE_MODEL=<model>/' /etc/meal-planner/.env` plus
  `sudo systemctl restart meal-planner`. v0.21.0 (#121) reads videos in this order, cheapest
  first: caption → speech-to-text (OpenAI, if `TRANSCRIBE_API_KEY` is set) → on-screen
  text as the backup: up to 20 keyframes taken with the system `ffmpeg`
  (`app/extraction/frames.py`) and sent to Claude as images. The backup also runs when
  transcription fails. `install.sh` and CI (the 3.11 job) install `ffmpeg`, but
  release updates don't, so an existing Pi needs it once; without it the backup is
  skipped. The owner first
  wanted no OpenAI, so frames came first; once an OpenAI key was set they chose speech
  first, as it costs ~$0.006/min against ~$0.10–0.15 for 20 frames on Opus 5.5 (about
  half that on Sonnet 5.5). **Speech-to-text works on the Pi** (2026-12-01, v0.22.0,
  Sonnet 5.5): of 7 videos (jobs 40–46), 4 were read from the transcript (Garlic
  Parmesan Chicken Bites, Garlic Butter Steak & Potatoes, Pepperoni Stromboli,
  Creamy Crockpot White Chicken Chili; 17–19 s each, 9–14 ingredients) and 3 from
  the caption (8–12 s). Spoken recipes rarely say amounts, so those come back with
  "Amounts weren't given…" warnings. **The frames backup hasn't run on a real video
  yet** (P1 below). Check `extraction_jobs.stage` in the database to see which step a
  job ended on.
  The Pi's `TRANSCRIBE_API_KEY` now holds a fresh OpenAI key, which the owner checked
  with `curl` and got `200`. v0.20.1 (#117, #118) explains a refused port at startup and
  warns when `TRANSCRIBE_API_KEY` holds an Anthropic (`sk-ant-`) key. That mix-up was on
  the Pi since setup and only surfaced on the first spoken-only video ("The
  transcription API key is missing or invalid"). v0.20.0 (#112) lets the app run on port 80: the systemd unit gains only `CAP_NET_BIND_SERVICE`,
  `PORT` still defaults to 8080 (README "A simple address", `docs/DECISIONS.md`). On the
  Pi, Pi-hole's admin page moved to `8081o,443os,…` (the nftables firewall allows 8081,
  not 8080, from the LAN) and `meal.plans` is a Pi-hole Local DNS record. The owner
  checked on the iPhone that the Home Screen app and Shortcut use the new address, that
  saving, planning, remove/Undo and copying aren't blocked by the
  cross-site check, and that the Shortcut still starts reading straight away. v0.19.0
  makes login optional (#108): with `APP_PASSWORD` empty every page opens without a
  password, `/login` goes home, and startup logs a "login is OFF" warning. It also refuses POSTs from other websites
  (#109, `app/csrf.py`): `Sec-Fetch-Site` must be `same-origin` or `none`, else `Origin`
  must match the host; requests with neither header pass. That replaces the `SameSite`
  cookie as CSRF protection (design 6.8). Earlier, v0.18.x bulleted the copied list
  (#95), built its text only in `app.js` (#99, #100) and added **Select all** to the
  copy fallback box (#105). `main` is green: 576 pytest (99% coverage), 105 JS tests,
  ruff, mypy (`disallow_untyped_defs`), shellcheck, CI, CodeQL, pip-audit, gitleaks,
  zizmor. Both whole-repo code reviews are fully fixed, across v0.17.1–v0.17.5 (#81,
  #83, #86, #89, #92). Every design-doc feature is built except reordering ingredient
  rows, which the doc marks optional (6.1.2).
- **Pre-deploy backups:** since v0.17.3, `update.sh` keeps
  `backups/meal-planner-before-<tag>-<time>.db` (newest 3). v0.17.3–v0.17.5 were deployed
  by hand; v0.18.0 was the first release the auto-deploy timer installed by itself, and
  it made its `meal-planner-before-v0.18.0-…` copy, so the timer's path works on the Pi.
- **Next task:** try more real links on Haiku 5.5 at `max` (P1 below: a caption post
  with amounts, and an on-screen-only video for the frames backup), then
  the remaining iPhone checks. Then pick the next feature from
  the design doc with the owner, or the remaining P3 items.
- **Blockers:** none.

Priority: **P1** do next · **P2** soon · **P3** when convenient. `debt` marks a shortcut
or known weakness.

## Open

- [ ] **P3** Watch the app's memory. It idles at ~36 MB after startup, then stays at
      ~125–135 MB after recipes run (peak 165 MB during a 20-photo post), under the
      300 MB `MemoryMax`. Measured on the Pi (2026-12-01, fresh Python, RSS): bare 10 MB,
      84 MB with FastAPI + Anthropic SDK + httpx2, 96 MB with yt-dlp too. So ~85 MB is
      libraries loaded by the first job (the pipeline imports them lazily) that stay
      loaded, and ~40 MB is freed working memory Python hasn't returned to the OS. Not a
      leak: 8 jobs moved it only 125 → 133 MB. The Pi had 513 MB of 904 MB available
      (Pi-hole ~96 MB). The owner chose to leave it. If it climbs over days or Pi-hole
      suffers: **(a)** run each job in a short-lived child process, so all of it returns
      when the job ends (idles at ~36 MB; costs ~1–3 s per job to re-import; needs stage
      updates from the child, e.g. via the jobs table). That is the real fix. **(b)** A
      partial, cheap one: `gc.collect()` plus glibc `malloc_trim(0)` after each job,
      which only returns some of the ~40 MB. Also note the real cost per photo post
      from the Claude Console (estimate ~$0.04–0.05 on Sonnet 5.5).
- [ ] **P3** `debt` Photo downloads take the first of an image's addresses that answers
      with any `image/*` type and save it as `.jpg` (`_download_photo` in
      `app/extraction/fetch.py`). If TikTok ever lists a HEIC copy first, ffmpeg
      (5.1 on the Pi) can't read it, and the JPEG addresses after it are never tried.
      Not seen yet (the chicken pot pie post worked). Fix if it happens: accept only
      JPEG, PNG or WebP and otherwise try the next address. From the 2026-12-01 code
      review.
- [ ] **P3** A TikTok slideshow short link is only treated as a photo post if it
      redirects to `/@user/photo/<id>`. If one ever redirects to `/video/<id>`, it's
      read as a normal video (speech-to-text, then a failed download). Every slideshow
      tried so far redirected to `/photo/`. Fix if it happens: also look for
      `imagePost` in the page data. From the 2026-12-01 code review.
- [ ] **P3** `debt` Photo posts depend on TikTok's undocumented page data
      (`__UNIVERSAL_DATA_FOR_REHYDRATION__` → `webapp.video-detail` → `imagePost`).
      If TikTok changes it, photo posts fall back to "Couldn't get this photo post's
      photos" (a warning is logged). `MAX_PHOTOS` is 20; TikTok allows up to 35, so a
      long slideshow's last photos are skipped. Raise it if a recipe gets cut off.
- [ ] **P1** Try the frames backup on the Pi: a few videos whose recipe is only shown
      on screen, with music and no speech, and no recipe in the caption ("Watching the
      video…", then the "Read from on-screen text" warning). This is the first time
      ffmpeg runs on a real video. Then check `extraction_jobs` for the step each ended
      on, the time it took, that the app stays under `MemoryMax`
      (`systemctl status meal-planner` shows the peak), and the cost in the Claude
      Console. Tune `MAX_FRAMES` / `MIN_INTERVAL_S` in `app/extraction/frames.py` if
      needed. (The spoken-recipe check is done: jobs 43–46.)
- [ ] **P1** Check Haiku 5.5 at `max` (since 2026-12-01 15:27): review the first few
      recipes it extracts from a caption, a transcript, slideshow photos and video
      frames. Small on-screen text in photos and frames is the likeliest weak spot.
      Compare with Haiku at `low` (job 47: Chicken Fried Rice, 15 ingredients, 32 s,
      from the transcript; good) and Sonnet at `low` (job 39: Chicken Pot Pie, 15
      ingredients, 49 s; jobs 43–46, 17–19 s). So far at `max`: job 49, a
      caption-only read (Tuna Noodle Casserole, 5 ingredients named, no amounts), took
      71 s against 8–12 s for captions at `low`; its warnings were accurate, but it
      inferred "butter" from "buttery breadcrumbs". Job 50 (same post, on v0.24.0)
      read the slideshow photos well: 14 ingredients with amounts, 8 steps, accurate
      warnings, in 114 s for two calls (photos are where Haiku was likeliest to be
      weak; it wasn't). Job 51 (2026-12-01 16:39, a spoken video) was read from the
      transcript as "Garlic Ranch Sirloin Beef Tips": 6 servings, 8 ingredients all
      with amounts (this video said them aloud, unlike jobs 43–47), 6 steps, and
      sensible warnings (check the spoken amounts; plated sides left out), in 66 s
      including the download and transcription (job 47 at `low`: 32 s). Still to try
      at `max`: a caption with amounts, and video frames. Watch the **time per job**
      (max thinks longest; each request gets one 180 s try) and the cost in the Claude Console
      (should show Haiku 5.5). If it's too slow or costly, step down with
      `CLAUDE_EFFORT=high` or `medium`; if quality drops, set
      `CLAUDE_MODEL=claude-sonnet-5-5` back. Either is a `.env` edit plus a restart.
- [ ] **P3** Two third-party sites say OpenAI's `whisper-1` (the default
      `TRANSCRIBE_MODEL`) and `gpt-4o-mini-transcribe` shut down on 2027-02-26. Not
      confirmed on OpenAI's own pages. Check OpenAI's deprecations page before then
      and, if true, change the default in `app/config.py` and `.env.example`.
- [ ] **P1** Check on an iPhone (iOS 18.2 or later): opening a recipe from Recipes or This
      week makes its photo glide into place, Back reverses it, and nothing animates with
      Settings → Accessibility → Motion → Reduce Motion on. This was the unticked item in #74.
- [ ] **P1** Check the day picker on This week on the iPhone. Picking a day moves the meal
      under that day without a reload, the Set button stays hidden, and Copy list starts
      with "Mon: …".
- [ ] **P1** Check on the iPhone that Copy list and Share list give the plan ("Mon: …"),
      a blank line, then "- item" lines with a blank line between sections, and that
      this reads well in Notes. v0.18.1 (#99) now builds this text from the page when
      the button is tapped, so also check it leaves out lines ticked since the page
      loaded. Known trade-off (owner chose it in #95): a Notes checklist shows "☐ - item".
      If copying ever fails (more likely on plain `http://`), check that the box shows
      with **Select all** under it, and that Select all followed by Safari's Copy works
      (v0.18.2, #105; only tested in headless Edge so far).
- [ ] **P3** `debt` The week page loads each meal with its own `get_recipe()` call
      (one query per meal). That's fine for about 10 meals on a Pi. Batch the queries if
      the page gets slow.
- [ ] **P3** `debt` No security headers (`Content-Security-Policy`,
      `X-Content-Type-Options`, `Referrer-Policy`, `frame-ancestors`). This predates
      tonight's work. Risk is low because the app is LAN-only (login is optional since
      v0.19.0). A CSP would need `style-src 'unsafe-inline'` because of the inline
      `view-transition-name` styles from #74, or those names would have to move into
      CSS. The owner decided on 2026-11-29 to keep this low priority while the app is
      LAN-only.
- [ ] **P3** Week starts on Monday. If Sunday-first is wanted, change the `DAYS` order
      and remap the stored 0–6 values with a new migration. This was a follow-up in #77.
- [ ] **P3** `fetch_page` doesn't refuse home-network or loopback addresses. Since v0.17.1
      only the user can start a fetch, so this was left out on purpose (see
      `docs/DECISIONS.md`, 2026-11-29 code-review fixes). Revisit if the app is ever
      reachable from outside.
