# TODO

## Start here next time

- **Current state (2026-11-30):** v0.18.0 is tagged (on #96's commit `a7b9132`) and its
  GitHub Release is published; the Pi's auto-deploy timer should install it within about
  15 minutes. **Not yet confirmed on the Pi:** check `/health` reports 0.18.0 (database
  stays at migration 3). v0.18.0 has one change, #95: the
  copied/shared list bullets each item with "- " and puts a blank line between sections
  (design 6.6). `main` is green: 441 pytest (98% coverage), 104 JS tests, ruff, mypy
  (`disallow_untyped_defs`), shellcheck, CI, CodeQL, pip-audit, gitleaks. Both whole-repo
  code reviews are fully fixed, across v0.17.1–v0.17.5 (#81, #83, #86, #89, #92).
- **Pre-deploy backups:** since v0.17.3, `update.sh` keeps
  `backups/meal-planner-before-<tag>-<time>.db` (newest 3). The Pi has copies from before
  v0.17.3, v0.17.4 and v0.17.5. All three deploys happened between auto-deploy timer runs,
  so they look to have been manual `sudo deploy/update.sh` runs from the Pi's checkout;
  the timer hasn't made one yet (see P2 below).
- **Next task:** confirm v0.18.0 is live (`/health`). If the timer installed it rather
  than a manual `update.sh`, this is also the chance to close the P2 backup check below.
  Then the iPhone checks (P1 below), the
  Shortcut one first since v0.17.1 changed when the Add page starts on its own. Then
  pick the next feature from the design doc with the owner, or the remaining P3 items.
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
- [ ] **P1** Once v0.18.0 is deployed, check on the iPhone that Copy list and Share list
      give "- item" lines with a blank line between sections, and that this reads well
      in Notes. Known trade-off (owner chose it in #95): a Notes checklist shows
      "☐ - item".
- [ ] **P1** On the iPhone, check that sharing a TikTok through the Shortcut still starts
      reading straight away (Safari should send `Sec-Fetch-Site: none`). A link to
      `/add?url=` from another site should only fill in the box.
- [ ] **P2** After the next release that the auto-deploy timer installs by itself (check
      `journalctl -u meal-planner-autodeploy.service` shows "Deploying"), confirm
      `/var/lib/meal-planner/backups` gains a `meal-planner-before-<tag>-…` copy. v0.17.3,
      v0.17.4 and v0.17.5 were deployed by hand, so the timer's path is untested on the Pi.
- [ ] **P3** `debt` The copied list text is built twice: the plan ("Mon: Tacos") by
      `plan_text()` and the items by `to_notes_text()` in `app/listtext.py`, and both by
      `updatePlanText()`/`updateNotesText()` in `app/static/app.js`, so the page can
      update without a reload. A change to the format (like #95's bullets) must be made
      in both places. The tests cover each one separately, not that they match.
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
- [ ] **P3** `debt` The Add page's poll limits (30 errors in a row, 600 checks) are
      written in both `app/static/app.js` and `tests/js/add.test.mjs`, because the
      harness can't read `const`s from app.js. Change both together.
- [ ] **P3** `fetch_page` doesn't refuse home-network or loopback addresses. Since v0.17.1
      only the user can start a fetch, so this was left out on purpose (see
      `docs/DECISIONS.md`, 2026-11-29 code-review fixes). Revisit if the app is ever
      reachable from outside.
- [ ] **P3** Local dev: this laptop's `.venv` is missing setuptools, so
      `pip install --no-deps --no-build-isolation -e .` fails. Tests still run. Recreate
      the venv with the setup command in CLAUDE.md to fix it.
- [ ] **P3** Optional CI item from the hardening roadmap: tidy up zizmor's `pedantic`
      suggestions (7 low).
