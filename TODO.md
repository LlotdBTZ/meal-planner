# TODO

## Start here next time

- **Current state (2026-11-29):** v0.17.2 is tagged, released, and running on the Pi
  (`/health` reports 0.17.2; database at migration 3). `main` is green: 410 pytest (98%
  coverage), 98 JS tests, ruff, mypy (now with `disallow_untyped_defs`), CI, CodeQL,
  pip-audit, gitleaks. All ten findings from the whole-repo code review are fixed:
  v0.17.1 (#81: amounts, double-saved reviews, download size, Add autostart) and
  v0.17.2 (#83: notes, servings, expired login, Add polling, search encoding, type hints).
- **Next task:** the three iPhone checks (P1 below), the Shortcut one first since
  v0.17.1 changed when the Add page starts on its own. After that, no plan task is open.
  Pick the next feature from the design doc with the owner.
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
- [ ] **P2** Photos from imports that are never saved stay in `thumbnails/` forever:
      `prune_old_jobs` drops the job after 7 days but not its downloaded photo (up to 5MB).
      Delete it when an unsaved job is pruned, if no recipe uses it. From the second
      code review (2026-11-29).
- [ ] **P3** Smaller findings from the second code review (2026-11-29):
      turning Cook Mode off while the wake lock is still being requested leaves the screen
      kept awake (`app.js` `initCookMode`); a JSON-LD `recipeIngredient` given as one string
      is sent to Claude a character per line (`web.recipe_to_text`); "-2" as an amount
      saves as 2 (`parse_quantity` splits on "-"); ingredient-row inputs are 40px, under
      `--tap` (`style.css` `.ing-row`); ingredient-row fields have `aria-label` but no
      `<label>` (`_ingredient_row.html`).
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
