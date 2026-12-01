# TODO

## Start here next time

- **Current state (2026-11-30):** v0.18.2 is tagged (on #106's commit `94b65a2`),
  released, and running on the Pi (`/health` reports 0.18.2; database at migration 3).
  v0.18.0 (#95) bullets each item in the copied/shared list with "- " and puts a blank
  line between sections (design 6.6). v0.18.1 changes nothing visible: the Copy/Share
  text is built only in `app.js` now (#99, `app/listtext.py` removed), and the JS tests
  read the timing limits from `app.js` (#100, `appConst()` in `tests/js/harness.mjs`).
  v0.18.2 adds the **Select all** button to the box shown when copying fails (#105,
  design 6.6; the box is now capped at 6 rows), and workflow `concurrency` settings
  (#104, which also cleared all zizmor pedantic findings). `main` is green: 434 pytest
  (98% coverage), 105 JS tests, ruff, mypy (`disallow_untyped_defs`), shellcheck, CI,
  CodeQL, pip-audit, gitleaks, zizmor. Both whole-repo code reviews are fully fixed,
  across v0.17.1–v0.17.5 (#81, #83, #86, #89, #92). Every design-doc feature is built
  except reordering ingredient rows, which the doc marks optional (6.1.2).
- **Pre-deploy backups:** since v0.17.3, `update.sh` keeps
  `backups/meal-planner-before-<tag>-<time>.db` (newest 3). v0.17.3–v0.17.5 were deployed
  by hand; v0.18.0 was the first release the auto-deploy timer installed by itself, and
  it made its `meal-planner-before-v0.18.0-…` copy, so the timer's path works on the Pi.
- **Next task:** the iPhone checks (P1 below), the Shortcut one first since v0.17.1
  changed when the Add page starts on its own. Then pick the next feature from the
  design doc with the owner, or the remaining P3 items.
- **Blockers:** none.

Priority: **P1** do next · **P2** soon · **P3** when convenient. `debt` marks a shortcut
or known weakness.

## Open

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
      tonight's work. Risk is low because the app is LAN-only and needs a login. A CSP
      would need `style-src 'unsafe-inline'` because of the inline
      `view-transition-name` styles from #74, or those names would have to move into
      CSS. The owner decided on 2026-11-29 to keep this low priority while the app is
      LAN-only.
- [ ] **P3** `debt` CSRF protection is only the `SameSite=Lax` session cookie (no token
      and no Origin check). That's acceptable on the LAN with current browsers. Add an
      Origin/`Sec-Fetch-Site` check if the app is ever reachable from outside.
- [ ] **P3** Week starts on Monday. If Sunday-first is wanted, change the `DAYS` order
      and remap the stored 0–6 values with a new migration. This was a follow-up in #77.
- [ ] **P3** `fetch_page` doesn't refuse home-network or loopback addresses. Since v0.17.1
      only the user can start a fetch, so this was left out on purpose (see
      `docs/DECISIONS.md`, 2026-11-29 code-review fixes). Revisit if the app is ever
      reachable from outside.
