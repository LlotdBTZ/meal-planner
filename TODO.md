# TODO

## Start here next time

- **Current state (2026-11-30):** v0.20.0 is tagged (on #113's commit `fcfbccf`) and
  released; the Pi should auto-deploy it, but that isn't confirmed yet (P1 below), nor is
  v0.19.0. Database still at migration 3. v0.20.0 (#112) lets the app run on port 80 for
  a port-less address (`http://meal.plans/`): the systemd unit gains only
  `CAP_NET_BIND_SERVICE`, `PORT` still defaults to 8080, and Pi-hole's admin page moves to
  8081 (README "A simple address", `docs/DECISIONS.md`). v0.19.0 makes login optional (#108): with
  `APP_PASSWORD` empty every page opens without a password, `/login` goes home, and
  startup logs a "login is OFF" warning. It also refuses POSTs from other websites
  (#109, `app/csrf.py`): `Sec-Fetch-Site` must be `same-origin` or `none`, else `Origin`
  must match the host; requests with neither header pass. That replaces the `SameSite`
  cookie as CSRF protection (design 6.8). Earlier, v0.18.x bulleted the copied list
  (#95), built its text only in `app.js` (#99, #100) and added **Select all** to the
  copy fallback box (#105). `main` is green: 434 pytest (98% coverage), 105 JS tests,
  ruff, mypy (`disallow_untyped_defs`), shellcheck, CI, CodeQL, pip-audit, gitleaks,
  zizmor. Both whole-repo code reviews are fully fixed, across v0.17.1–v0.17.5 (#81,
  #83, #86, #89, #92). Every design-doc feature is built except reordering ingredient
  rows, which the doc marks optional (6.1.2).
- **Pre-deploy backups:** since v0.17.3, `update.sh` keeps
  `backups/meal-planner-before-<tag>-<time>.db` (newest 3). v0.17.3–v0.17.5 were deployed
  by hand; v0.18.0 was the first release the auto-deploy timer installed by itself, and
  it made its `meal-planner-before-v0.18.0-…` copy, so the timer's path works on the Pi.
- **Next task:** confirm v0.20.0 is running, then switch to port 80 (first P1 below).
  Then confirm nothing the app posts is blocked and turn login off (second P1). Then the other iPhone checks, the Shortcut one first.
  Then pick the next feature from the design doc with the owner, or the remaining P3
  items.
- **Blockers:** none.

Priority: **P1** do next · **P2** soon · **P3** when convenient. `debt` marks a shortcut
or known weakness.

## Open

- [ ] **P1** Confirm the Pi runs v0.20.0 (`/health`). Then switch to port 80 (README "A
      simple address"): `cd ~/meal-planner && git pull && sudo deploy/install.sh` once,
      since auto-deploy never reinstalls systemd units; add `meal.plans` in Pi-hole's
      Local DNS; move Pi-hole's admin page to 8081 (check the README's `pihole-FTL
      --config webserver.port` command against the installed Pi-hole first); set
      `PORT=80` in `/etc/meal-planner/.env` and restart; check
      `http://meal.plans/health`. Then point the Home Screen app and the Shortcut at
      `http://meal.plans/`.
- [ ] **P1** Confirm the Pi runs v0.19.0 or later (`/health`; else `journalctl -u
      meal-planner-autodeploy -n 20`). Then, still logged in, on the iPhone: save a
      recipe, plan a meal, remove one and Undo, tick and copy the list. None may say
      "This change came from another website" (Safari should send `Sec-Fetch-Site:
      same-origin`). Only then set `APP_PASSWORD=` (empty) in `/etc/meal-planner/.env`,
      restart, and check `journalctl -u meal-planner` shows "login is OFF". Don't empty it
      before 0.19.0 is confirmed: a rollback to 0.18.2 with no password locks everyone out.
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
- [ ] **P1** On the iPhone, check that sharing a TikTok through the Shortcut still starts
      reading straight away (Safari should send `Sec-Fetch-Site: none`). A link to
      `/add?url=` from another site should only fill in the box.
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
