# TODO

## Start here next time

- **Current state (2026-11-29):** v0.17.0 is tagged, released, and running on the Pi
  (`/health` reports 0.17.0). `main` is green: 367 pytest (98% coverage), 94 JS tests,
  ruff, mypy, CI, CodeQL, pip-audit, gitleaks. The UI-polish run (#64–#78) is finished:
  page transitions, a smaller Delete button, and a day for each meal on This week.
- **Next task:** check v0.16.0 and v0.17.0 on the iPhone (see P1 below). After that, no
  plan task is open. Pick the next feature from the design doc with the owner.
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
- [ ] **P1** On the iPhone, check that sharing a TikTok through the Shortcut still starts
      reading straight away (Safari should send `Sec-Fetch-Site: none`). A link to
      `/add?url=` from another site should only fill in the box.
- [ ] **P2** Remaining findings from the 2026-11-29 code review (`fix/review-findings`
      fixed amounts, double-saved reviews, download size and Add autostart):
      Notes lose their line breaks on save (`editor._text`); Servings like "²" give a 500
      (`isdigit` then `int`); after the login expires, a no-JS form POST ends on a 405
      (`require_login` puts the POST path in `next`); the Add page polls forever on a 404
      or 5xx (`app.js` `poll`); without JS, a search with `&`/`#`/`%`/`+` comes back wrong
      after +/− (`home.html` `next` is encoded once); missing type hints in `pages.py` and
      `templating.py`.
- [ ] **P3** `debt` The plan text ("Mon: Tacos") is built twice: by `plan_text()` in
      `app/listtext.py` and by `updatePlanText()` in `app/static/app.js`, so the page
      can update without a reload. A change to the format must be made in both places.
      The tests cover each one separately, not that they match.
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
- [ ] **P3** Optional CI item from the hardening roadmap: tidy up zizmor's `pedantic`
      suggestions (7 low).
