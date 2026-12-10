# Meal Planner — Design

Date: 2026-11-24
Status: Approved by owner 2026-11-24
Revised 2026-11-29 (approved in #39): Paste button and link label on Add
(6.1, 6.2.1); Share list on This week (6.1, 6.6).
Revised 2026-11-30 (approved in #49): Cook Mode crosses off
ingredients and steps (2, 6.1, 6.1.1); steps are no longer a non-goal, only
editing them is.
Revised 2026-11-30 (approved in #51): on phones the review/edit form
shows each ingredient as one readable line, opened to edit (6.1, 6.1.2);
removing a row can be undone.
Revised 2026-11-30 (approved in #54): a TikTok/Instagram/YouTube
link inside short share text ("Check out this video! https://…") is fetched
as that link (6.2.1, 6.2.2).
Revised 2026-11-29 (approved by owner 2026-11-29): each meal on This week can be
put on a day of the week, and the copied list starts with that plan (2, 6.1, 6.3,
6.6). The by-day calendar is no longer a non-goal; anything beyond one day per
meal in this week still is.
Revised 2026-11-30 (requested by owner 2026-11-30): the copied/shared list
bullets each item with "- " and puts a blank line between sections (6.6).
Revised 2026-12-01 (requested by owner 2026-12-01): when neither the caption
nor the spoken audio has a recipe, Claude reads on-screen text from still
frames of the video, taken with ffmpeg, as a backup. Speech-to-text is now
optional (5, 6.2).
Revised 2026-12-01 (requested by owner 2026-12-01): a TikTok photo post whose
caption has no recipe is read from its slideshow photos, sent to Claude as
images (6.2).
Revised 2026-12-01 (requested by owner 2026-12-01): a caption that names the
ingredients but gives no amounts no longer ends the job; the photos, speech or
on-screen text are tried, and the caption's recipe is kept if they find nothing
(6.2).
Revised 2026-12-09 (requested by owner 2026-12-09): the Add page can take up
to 4 photos of a recipe (a cookbook page, a recipe card), shrunk in the
browser and read by Claude; the first photo becomes the recipe's picture
(6.1, 6.2.3).

## 1. Intent

The user finds recipes on TikTok and Instagram. Today, turning one of those videos
into a grocery list is manual. Meal Planner removes that work:

1. Paste (or share) a TikTok/Instagram link.
2. The app pulls the recipe name and ingredients out of the post.
3. The user reviews and corrects the ingredients, then saves the recipe.
4. Each week the user picks which saved meals to make.
5. The app combines the ingredients of those meals into one grocery list.
6. One tap shares the list to iPhone Notes (or copies it to paste there).

It is a personal tool for one person. Sharing with others may come later, so
the design should not block that, but nothing is built for it now.

Similar in spirit to apps like KartChef, but built for this one workflow,
without grocery-store integration.

## 2. Goals, non-goals, anti-goals

**Goals**
- Turning a link into a saved recipe takes about a minute, most of it reviewing.
- Extraction works for the common cases: the recipe is written in the
  caption, or it is spoken in the video.
- The weekly list combines duplicates sensibly ("1 onion" + "½ onion" →
  "1½ onion") and is grouped by store section.
- The list pastes cleanly into iPhone Notes.
- Runs on the user's Raspberry Pi 3 B+ (1GB RAM) next to Pi-hole without hurting it.
- Running cost is a few cents per recipe at most.

**Non-goals (for now)**
- Multiple users, sign-up, or accounts.
- Ordering groceries or connecting to stores.
- Writing or editing cooking steps. Only name and ingredients are required.
  Steps are stored when extraction gets them for free and shown read-only on
  the recipe page, where Cook Mode can cross them off (6.1.1). There is no
  step editor, the review screen doesn't show them, and editing a recipe
  keeps its steps as they were.
- A native iOS app or App Store listing.
- Nutrition, cost estimates, or a pantry inventory.
- A meal calendar beyond this week. Each chosen meal can go on one day of this
  week (6.1), but there are no dates, past or future weeks, meal slots
  (breakfast/lunch/dinner), or the same meal on two days.

**Anti-goals (failure even if it "works")**
- Saving ingredients the user didn't see. Every extracted recipe goes through
  the review screen before it is saved.
- Slowing down or destabilising Pi-hole (DNS for the whole house).
- Silent failure: if extraction can't find a recipe, the user is told and can
  paste the caption/ingredients by hand instead.
- Fiddly maintenance. Routine breakage (e.g. yt-dlp falling behind TikTok)
  should be fixed by an automatic update, not by the user SSH-ing in.

## 3. Constraints

- **Hardware:** Raspberry Pi 3 B+, 1GB RAM, already running Pi-hole (which owns
  port 80 and 53). No heavy builds on the Pi.
- **Network:** LAN-only by default. Optional Tailscale for remote access/HTTPS.
- **Owner's machine:** Linux (Fedora). No Mac, so no Xcode/native iOS.
- **Client:** iPhone Safari, used as a home-screen web app.
- **Cost:** free hosting; pay-per-use APIs only (Claude, transcription).

## 4. Approaches considered

1. **Installable website on Vercel (Next.js + hosted DB).** Free and
   reachable anywhere, but Instagram/TikTok often block cloud IPs, and
   yt-dlp doesn't run well on serverless. Rejected.
2. **Native iPhone app (Swift).** Real share-sheet support, but needs a Mac,
   a $99/yr developer account, and App Store review to share later. Rejected.
3. **Self-hosted web app on the Pi (chosen).** Residential IP gets through to
   TikTok/Instagram far more reliably; yt-dlp runs natively; free.
   Originally sketched as Next.js in Docker, then made lighter because the Pi
   3 B+ has only 1GB RAM: **Python + FastAPI, server-rendered pages, SQLite,
   no Docker, systemd service.** The owner picked this.

## 5. Decided

- Host: the Raspberry Pi 3 B+, alongside Pi-hole.
- Backend: Python 3, FastAPI, served by uvicorn (single worker).
- Pages: server-rendered HTML (Jinja2 templates), plain CSS, small amounts of
  vanilla JavaScript. No frontend build step.
- Database: SQLite, single file on the Pi.
- No Docker. A Python virtualenv + a systemd service that starts on boot.
- Fetching posts: yt-dlp, used as a Python library.
- Reading recipes: Claude API.
- Reading videos: still frames (system ffmpeg) sent to Claude as images, for
  recipes shown as on-screen text.
- Transcribing audio (optional): an external speech-to-text API (not run on the Pi).
- Access: one shared password; LAN by default; Tailscale as an optional last step.
- Repo: GitHub, named `meal-planner`.

## 6. How it works

### 6.1 Screens

```
┌ Recipes (home) ───────────────┐   ┌ Add recipe ───────────────────┐
│ [+ Add]          [This week 3]│   │ Link: [ https://tiktok...  ]  │
│ ┌──────┐ ┌──────┐ ┌──────┐    │   │ [Get recipe]                  │
│ │ img  │ │ img  │ │ img  │    │   │ ─ or ─ paste caption/text:    │
│ │Tacos✓│ │Pasta │ │Curry✓│    │   │ [                          ]  │
│ └──────┘ └──────┘ └──────┘    │   └───────────────────────────────┘
│ search: [        ]            │
└───────────────────────────────┘
┌ Review (before save) ─────────┐   ┌ This week ────────────────────┐
│ Name: [Birria Tacos        ]  │   │ Tacos ✕   Curry ✕   Soup ✕     │
│ Servings: [4]   source: link  │   │ PRODUCE                       │
│ qty  unit  item        note   │   │ ☐ 1½ onion                    │
│ [2 ] [lb ] [beef chuck] [   ] │   │ ☐ 6 garlic cloves             │
│ [1 ] [   ] [onion     ] [diced]│  │ MEAT                          │
│ [+ add row]  (rows deletable) │   │ ☐ 2 lb beef chuck             │
│ ⚠ "No amounts in video for 2" │   │ ...                           │
│ [Save]  [Cancel]              │   │ [Share list] [Copy list]      │
└───────────────────────────────┘   └───────────────────────────────┘
```

- **Recipes (home):** cards with thumbnail and name. The search box filters
  the cards by name as you type (any case), keeping the search in the address
  so refresh and Back work; without JavaScript, Search loads `/?q=` as before. Tap a
  card's check to add/remove it from this week. Tap the card body to open the
  recipe (view, edit, delete, open original link).
- **Add recipe:** paste a link, or paste raw text (caption, recipe from
  anywhere). A **Paste** button fills the box from the clipboard, and a
  label under the box says what the app will treat it as ("TikTok video",
  "Web page", "Recipe text"; see 6.2.1). **Add photos** takes or picks up
  to 4 photos of a recipe instead (6.2.3). While extracting (~10–60s on the Pi)
  it shows the steps as a list that grows as the server reports them ("Fetching
  the post", "Reading the caption", "Listening to the video"…): finished steps
  get a tick and the current one a spinner. Only steps that have started are
  shown, since which ones happen depends on the post. If it fails, that step
  gets a cross and the reason shows below, with the list kept so you can see
  how far it got.
- **Review:** editable form. Each ingredient row: quantity, unit, item, note,
  plus a store-section dropdown. Warnings from extraction shown at the top
  (e.g. "amounts weren't stated for 2 ingredients"). Nothing is saved until
  Save is pressed. On phones each ingredient is shown as one readable line
  and opened to edit (6.1.2). The Edit recipe page uses the same form.
- **Recipe:** photo, name, servings, ingredient count, a link to the original,
  and the ingredients with amounts in their own column. Two cooking aids sit
  above the ingredients:
  - **½× / 1× / 2×** rescales the amounts and servings shown on the page. It
    is display only: it isn't saved and doesn't change the grocery list.
  - **Cook Mode** is for cooking from the phone: larger text, tap to cross off
    ingredients and steps as you go, and the screen kept awake (6.1.1).
- **This week:** chosen meals at the top (removable), then the combined list
  grouped by store section. With two or more meals, each line also says
  which meals need it, in small text underneath ("Birria Tacos, Soup"), so a
  meal can be dropped knowing what it takes off the list; the copied text
  doesn't include this. Each line can be ticked to mean "already have it";
  ticked lines are left out of the copy. **Share list** opens the iOS share
  sheet with the remaining lines (to send straight to Notes or Reminders);
  **Copy list** puts them on the clipboard instead (see 6.6). **Clear week**
  empties the selection and the ticks, with no confirm dialog. Removing a meal
  or clearing the week happens at once, and the top of the page then says
  "Removed Tacos." or "Cleared the week." with an **Undo** button for 10
  minutes, which puts the meals back in their old order (and the ticks, after
  a clear). The token behind Undo is signed and short-lived, so it works
  without JavaScript and needs no new data. Removing from Recipes has no Undo:
  tapping the + again is the undo there.
  **Days:** each meal has a small day picker (No day, Mon … Sun). The meals
  are grouped under day headings, Monday first, with "No day yet" last; days
  with no meals aren't shown. Meals added from Recipes start with no day,
  including a meal taken off and added back with the + (its day isn't
  remembered; Undo on This week is the way to get a removed meal back on its
  day).
  With JavaScript the day saves as soon as it's picked and the meal moves under
  its new heading (in the order meals were added), and a status line says
  "Moved Tacos to Wednesday." Focus returns to the
  picker after the move only when the keyboard was used (on iPhone, focusing a
  select after a tap can reopen its picker). Quick changes save one at
  a time, so the last pick wins. A save the server turns down puts the meal back
  and says why ("refresh the page" if the meal left this week elsewhere). A save
  with no answer (timeout, no connection) may still have happened, so the meal
  stays put and the page says to check the Wi-Fi and refresh. Without
  JavaScript, a **Set** button beside the picker submits it (app.js hides it),
  and a day that can't be set shows a plain message at the top. Undo puts a
  meal back on its day (also if it was re-added with no day in the meantime);
  its token keeps days in their own key, so the previous release can still read
  it after a rollback. Picking days never changes the grocery list: it's
  combined in the order meals were added. The grocery list is still one list for the
  whole week.

#### 6.1.1 Cook Mode (recipe page)

A switch above the ingredients, beside ½× / 1× / 2×. It needs JavaScript, like
scaling; without it the recipe page is unchanged. Turning it on:

- **Keeps the screen awake** (Screen Wake Lock) until it's turned off or the
  user leaves the recipe, and takes the lock again on coming back to the
  tab. Browsers only allow this over HTTPS. On a plain `http://` address
  Cook Mode still works, and a hint under the switch says the screen may
  still lock there. (Before this change the switch was hidden on `http://`.)
- **Makes the ingredients and steps larger** (about 1.25×) so they can be
  read at arm's length. The rest of the page stays the same size.
- **Opens the Steps section**, if the recipe has steps. The user can still
  close it.
- **Lets the user cross things off.** Tapping an ingredient or a step
  crosses it off (struck through and muted); tapping again brings it back.
  Each one is a real button (`aria-pressed`), so it works by keyboard and
  screen reader, with a tap target of at least 44px. The first step not yet
  crossed off is marked as the current one (an accent bar and bold text),
  so it's easy to find your place.

Crossing off is display only, like scaling: nothing is saved, and it
doesn't touch the grocery list. Cross-offs last until the user leaves the
page, or turns Cook Mode off (which clears them, so the next cook starts
fresh). Scaling still works in Cook Mode, and crossed-off ingredients stay
crossed off when the amounts change.

#### 6.1.2 Ingredient rows on phones (review and edit)

Most of the review is reading, not changing: checking that "2 lb beef chuck"
is right. On a phone, five fields per row make that hard to scan. So below
640px wide (where the fields no longer fit on one line):

- **Each ingredient is one line** that reads like the recipe page:
  "2 lb beef chuck, cubed", with its store section as a small label beside
  it. If the extracted text differed, "Originally: …" sits under it in muted
  text, as today.
- **Tapping a line opens it** to show its fields (amount, unit, ingredient,
  note, section, remove), and focus moves to the amount. Tapping the line
  again, or opening another row, closes it. One row is open at a time. The
  line updates as the fields change.
- **Rows that need attention start open:** a row with no ingredient name, and
  a new row from **Add an ingredient** (focus goes to its amount, as today).
- **Removing a row can be undone.** "Removed onion. Undo" shows for about 5
  seconds, and Undo puts the row back where it was. Nothing is saved until
  Save, as before.
- The line is a real button (`aria-expanded`, controlling the fields), so it
  works by keyboard and screen reader. Tap targets are at least 44px.

On wider screens every row stays open on one line, as today. Without
JavaScript every row is shown open, as today, so the form still works.
Nothing about saving, validation, or the data changes: the same fields are
posted.

Not included: reordering rows. The original build plan listed it (task 8),
but it was never built; it can follow later if it's missed.

### 6.2 Getting a recipe from a link

1. Detect platform from the URL (TikTok, Instagram, other).
2. **Metadata:** yt-dlp `extract_info(download=False)` → caption/description,
   title, uploader, thumbnail URL. Save the thumbnail image locally so cards
   don't break when the CDN link expires. A TikTok photo post (slideshow,
   `/@user/photo/<id>`, often behind a `tiktok.com/t/…` or `vm.tiktok.com`
   short link) is read through its `/@user/video/<id>` link, because yt-dlp
   can't open photo links; short links are resolved by reading their redirect.
   If its caption has no recipe, or no amounts (3a), skip steps 4 and 4a (its
   only audio is background music and it has no video) and read its photos
   instead: the
   `/video/` page embeds the post's data, including each slideshow image's
   addresses (yt-dlp ignores them). Download up to 20, only from TikTok's own
   image servers (https, `*.tiktokcdn*.com`) and at most 10 MB each; shrink
   them to 720 px wide with ffmpeg (full size is ~2 MB each); and send them
   with the caption to Claude in one request, like video frames. A recipe found
   this way gets a warning to check the amounts. Delete the photos afterwards.
   Without ffmpeg, or if the page has no photo list, ask for a paste.
3. **Caption pass:** send the caption to Claude with a structured-output
   request (schema in 6.4). Claude also reports whether the caption actually
   contained an ingredient list.
3a. **A caption with no amounts:** if the caption's recipe has no quantity for
   any ingredient, carry on as if it had none (the photos, or steps 4 and 4a),
   because the amounts are often in the photos, the speech or on screen. If
   those find no recipe, fail, or aren't set up, keep the caption's recipe, with
   a warning that the post couldn't add the amounts; this never turns a result
   into an error. For a video, a transcript recipe ends it even without amounts
   (spoken recipes rarely give them). If Claude fails on the caption itself (e.g.
   a timeout), carry on as if it had no recipe when there's something else to
   read, and name both failures if that fails too.
4. **Audio pass (only if step 3 found no ingredients or no amounts, and a
   transcription key is set):** yt-dlp downloads the audio-only stream (no ffmpeg conversion;
   m4a/mp4 audio is accepted by transcription APIs). Send to the transcription
   API. Send caption + transcript to Claude again. Delete the audio file
   afterwards. It runs before step 4a because it costs far less than ~20 images.
4a. **On-screen text pass, the backup (only if the transcript had no recipe, or
   transcription isn't set up or failed, after a caption with no recipe or no
   amounts; and ffmpeg is installed):** many
   recipe videos show the ingredients as text on screen, some with only music.
   yt-dlp downloads a small single-file copy of the video (720p or less, no
   merging). ffmpeg takes up to 20 still frames from its keyframes, spread over
   the video and at least 2 s apart, 720 px wide. Send the frames (images) and
   the caption to Claude in one request. A recipe found this way gets a warning
   to check the amounts. Delete the video and frames afterwards. Claude can't
   take audio, so this is the Claude-only way to read a video.
   With neither a transcription key nor ffmpeg, a post whose caption has no
   recipe asks the user to paste the ingredients.
5. **Non-social links (recipe blogs):** fetch the page; if it has a
   schema.org `Recipe` JSON-LD block, use it directly; otherwise send the
   page's main text to Claude. Nice-to-have, cheap to include.
6. **Failure:** if yt-dlp can't fetch the post (private, login wall, blocked),
   show a clear message and keep the paste-text box ready. Instagram
   sometimes requires login; support an optional cookies file path in config
   (`YTDLP_COOKIES`) for yt-dlp, documented in the README.

Extraction runs in a background task; the Add page polls a status endpoint.
Only one extraction runs at a time (Pi memory).

#### 6.2.1 Paste button and link label (Add page)

Both are browser-only conveniences; the server and extraction are unchanged.

- **Paste** sits next to the "Link or recipe text" box. It reads the
  clipboard (`navigator.clipboard.readText()`) and replaces the box's
  contents. It does **not** start extraction: the user sees what was pasted
  and taps **Get recipe**, so a stray clipboard never costs an API call.
  - The clipboard can only be read over HTTPS, so the button is shown only
    when `navigator.clipboard.readText` exists. On plain `http://` it is
    hidden (not disabled) and the user long-presses the box to paste, as today.
  - iOS shows its own small "Paste" confirmation bubble the first time; that
    is expected. If reading fails or is refused, nothing changes and no
    error is shown. The user can still paste by hand.
  - An empty clipboard leaves the box as it was.
- **Link label** is one line of muted text under the box, updated as the
  user types or pastes. It mirrors the server's rules in
  `app/extraction/platforms.py` (`is_url`, `detect_platform`) so the label never
  promises something extraction won't do:

  | Box contains | Label |
  |---|---|
  | Nothing | (no label) |
  | A single link on tiktok.com | TikTok video |
  | A single link on instagram.com | Instagram post |
  | A single link on youtube.com / youtu.be | YouTube video |
  | Any other single http(s) link | Web page |
  | Short share text around one TikTok/Instagram/YouTube link (6.2.2) | TikTok video (link found in the text), etc. |
  | Anything else | Recipe text |

  Any other mix of words and links (a pasted recipe that cites its source,
  say) is read as recipe text, so the label says **Recipe text**. The label
  is announced politely to screen readers (`aria-live`).
  The server renders `platforms.py`'s platform-to-domain list into the Add
  page, and the label reads it from there, so adding a platform to
  `platforms.py` updates the label with no second list to keep in step.
  `platforms.py` uses only the standard library, so the pages can import it
  without loading yt-dlp (which the app loads only when the first job runs).

#### 6.2.2 Links inside share text

Apps' share buttons often wrap the link in words: TikTok's "Copy link" can
give `Check out @chef's video! #birria https://vm.tiktok.com/ZMabc/`, and the
iOS Shortcut (6.7) may pass that text through. Read as recipe text, it costs a
Claude call and finds no recipe. So before deciding "link or text", the
server looks for a **shared social link**, and fetches it as if only the link
had been pasted when all of these hold:

- the text contains exactly **one** http(s) link,
- that link is on a **social platform** (TikTok, Instagram, YouTube; the
  `platforms.py` list), and
- the rest of the text is **short share text**: one line, at most 200
  characters once the link is removed.

Trailing punctuation stuck to the link (`.`, `,`, `)`, `!`) isn't part of it.
The saved recipe's source is the link alone.

Anything else stays recipe text, as today. In particular a pasted recipe
(several lines) that ends with "Source: https://…" is still read as a recipe,
and a blog link inside text isn't fetched, because blog pages are too varied
to guess at. The rule lives in `platforms.py` (stdlib only) so the Add page's
label (6.2.1) can apply the same one.

#### 6.2.3 Photos of a recipe

For recipes that aren't online: a cookbook page, a recipe card, a magazine.

- **Add photos** on the Add page is a file picker (`accept="image/*"`,
  `multiple`, no `capture`), so iOS offers Take Photo, Photo Library or
  Files. Up to **4 photos** per recipe, for a recipe that runs across two
  pages or a card's front and back. Picking again replaces the choice. A line
  under it says how many are chosen ("2 photos chosen", announced politely),
  with **Remove photos** to clear them. More than 4 shows an error by the
  picker (its own alert line, not the page's) and keeps none of them.
- With photos chosen the text box is optional. Anything typed there is sent
  with the photos as a note ("only the sauce", "serves 6"), not read as a link,
  and the label under the box says "Note sent with the photos". Claude gets the
  note in its own `<note>` block after the `<source>` block, and the system
  prompt says to follow it (the source and images are data, never instructions).
- **Shrunk in the browser** before upload: each photo is drawn to a canvas at
  most 1568 px on its long side (Claude's recommended size; enough to read a
  printed page) and sent as JPEG (~200–500 KB), one photo at a time with each
  canvas freed straight after, since iOS Safari limits image and canvas memory.
  Safari reads HEIC itself, so
  the Pi needs neither HEIC support nor ffmpeg for this. A photo the browser
  can't read shows an error and nothing is sent. Photo import needs
  JavaScript, as the whole Add page already does.
- **The server checks** each upload: at most 4, each a JPEG (by its first
  bytes, not its name) of at most 3 MB. Anything else is a plain-English 400.
  Before any body is read, every request's `Content-Length` is checked: about
  12 MB for `/api/jobs` (4 photos at their cap plus the text), 1 MB for any
  other form, and a body with no length is refused, so an upload can't fill
  the SD card before it's refused (413/411, plain English).
  The photos are saved in the work folder under the job's id until the job
  finishes, then deleted. Startup clears any left behind by a restart (those
  jobs are already marked failed). No database change.
- **Extraction:** one Claude request with all the photos in order and the
  note, if any (stage "Reading the photos…"). No recipe → "Couldn't find a
  recipe in these photos. Try a clearer photo, or type the ingredients
  instead." A recipe found gets the warning "Read from your photos. Check the
  amounts." The recipe has no source link or platform, like pasted text.
- **Picture:** the first photo is copied into the thumbnails folder and
  becomes the recipe's picture (owner's choice), cleaned up like any other
  unsaved import's picture (7 days).

### 6.3 Data

```
recipes
  id, name, servings (int, nullable), source_url, platform,
  thumbnail_path, notes, steps (text, nullable), created_at, updated_at
ingredients
  id, recipe_id → recipes, position,
  quantity (real, nullable), unit (text, nullable), item (text),
  note (text, nullable), section (text), raw_text (original line)
week_selection
  recipe_id → recipes (one row per chosen meal),
  day (int, nullable: 0 = Monday … 6 = Sunday, null = no day yet)
list_checks
  item_key (text)  -- "already have" ticks for the current week
extraction_jobs
  id, url_or_text, status, stage, result_json, error, created_at,
  saved_recipe_id (nullable: the recipe its review was saved as)
```

Saving a review a second time (a double tap, or Back then Save) goes to the
recipe it was already saved as instead of making a copy. A thumbnail file is
deleted only when no recipe shows it any more. Amounts must be positive,
finite and at most 10,000; anything else is "not an amount".

Sections (fixed list): Produce, Meat & Seafood, Dairy & Eggs, Bakery,
Pantry, Spices, Frozen, Other.

`item` is stored in a normalized form (lowercase, singular, without prep words:
"onion", not "Diced Onions"); prep words go in `note`. Claude produces this
form; the user can edit it on the review screen.

### 6.4 Claude extraction output (per recipe)

```json
{
  "found_recipe": true,
  "name": "Birria Tacos",
  "servings": 4,
  "ingredients": [
    {"quantity": 2, "unit": "lb", "item": "beef chuck",
     "note": null, "section": "Meat & Seafood", "raw_text": "2lb chuck roast"}
  ],
  "steps": ["..."],
  "warnings": ["Amounts not stated for salt and pepper"]
}
```

One recipe per post in v1 (Claude's call, not the owner's): if a post holds
several recipes (e.g. "3 meal-prep ideas"), Claude extracts the first/main one
and adds a warning naming the others, so the user can paste their text in
separately. Splitting one post into several recipes can come later.

Fractions become decimals ("½" → 0.5). "Salt to taste" → quantity null,
unit null. Units normalized to a known set where possible (tsp, tbsp, cup,
oz, lb, g, kg, ml, l, clove, can, pinch, …), otherwise kept as written.

### 6.5 Combining the weekly list

- Group ingredients from all chosen recipes by `item`.
- Within an item, convert compatible units to a common one and add:
  - volume: tsp/tbsp/cup/ml/l
  - weight: oz/lb/g/kg
  - count: no unit, or same count-unit (clove, can)
- Incompatible units for the same item are listed together on one line:
  "onion — 1 + 2 cups chopped".
- Items with no quantity appear once with no amount ("salt").
- Display amounts in friendly form (0.5 → ½, 1.333 cup → 1⅓ cup; 4 tbsp →
  ¼ cup when cleaner).
- No scaling by servings in v1 — each recipe is used as saved.

### 6.6 Share or copy to Notes

The list text is one line per item, bulleted with "- ", grouped by section,
with section names as plain lines and a blank line between sections. Share and
Copy send exactly the same text:

```
Produce
- 1½ onion
- 6 garlic clove

Meat & Seafood
- 2 lb beef chuck
```

Once at least one meal has a day, the week's plan goes first, one line per
day (short day names, meals in order), then a blank line, then the list. The
plan never goes on its own: with everything ticked there's nothing to copy.

```
Mon: Birria Tacos
Wed: Soup, Curry
No day: Pasta

Produce
- 1½ onion
```

In Notes, select all → tap the checklist button to turn it into a checklist.

**Clipboard caveat:** `navigator.clipboard` only works over HTTPS. On plain
LAN HTTP, fall back to selecting a hidden textarea + `document.execCommand
('copy')`, and as a last resort show the text in a box with "Select all" so
the user can copy manually. With Tailscale HTTPS the modern API works.

**Share list.** Where the browser supports the Web Share API
(`navigator.share`, which needs HTTPS; iPhone Safari over Tailscale has it),
the bottom bar shows **Share list** as the main button and **Copy list** as a
quieter one beside it. Without it (plain `http://`, most Linux desktop
browsers) the bar shows **Copy list** alone, exactly as before.

- Share calls `navigator.share({ text })` with the list text only (no title
  or URL), so Notes gets a note that starts with the first section name.
  The user still taps Notes' checklist button afterwards.
- If the user closes the share sheet without picking anything, nothing
  happens and no message is shown.
- If sharing fails for any other reason, the app falls back to the Copy
  behaviour above and says so ("Couldn't open sharing, so the list was
  copied instead.").
- If every line is ticked, Share shows the same message as Copy ("Nothing
  to share. Everything is ticked.") and doesn't open the sheet.
- Share is a browser-only change: no new endpoints or data. The page works
  without JavaScript as before: the bar's buttons need JS, and the list
  itself is still readable and tickable.

### 6.7 Sharing from TikTok/Instagram on iPhone

A website can't appear in the iOS share sheet, so the README includes steps
to build an iOS Shortcut: accepts URLs from the share sheet → opens
`http://<pi>:8080/add?url=<encoded>` in Safari, which starts extraction
immediately (after login, if needed). It starts on its own only when the page
was opened directly or from the app itself (the browser's `Sec-Fetch-Site` is
`none` or `same-origin`). A link to `/add?url=` from another website only fills
in the box and waits for a tap on Get recipe, so no site can make the Pi fetch
an address or spend Claude credits without the user's say.

### 6.8 Login

- Optional. Leave `APP_PASSWORD` empty and there is no login: every page opens
  straight away (for a home LAN where everyone on it may use the app).
- With `APP_PASSWORD` set: one password; the login page sets a long-lived
  signed session cookie (~1 year), so the user logs in once per device.
- Keep auth in one place (a dependency/middleware) so real accounts can
  replace it later.
- Changes from other websites are refused (CSRF): every POST whose
  `Sec-Fetch-Site` isn't `same-origin` or `none`, or (without that header) whose
  `Origin` isn't this app, gets a 403. Requests with neither header (curl, old
  browsers) pass. Page views (GET) are never blocked, so links and the Shortcut work.

### 6.9 Running on the Pi

- Port **8080** by default (Pi-hole uses 80). Optionally port **80**, for an
  address without a port (e.g. `http://meal.plans/`), after moving Pi-hole's
  admin page to another port. The service holds only `CAP_NET_BIND_SERVICE`
  so it can bind 80 while running as its own unprivileged user.
- Config in a `.env` file on the Pi (not committed): `APP_PASSWORD`,
  `SESSION_SECRET`, `ANTHROPIC_API_KEY`, transcription API key,
  `YTDLP_COOKIES` (optional), `DATA_DIR`.
- systemd service: starts on boot, restarts on crash, `MemoryMax` around
  300MB so the app can never starve Pi-hole.
- A weekly systemd timer upgrades yt-dlp in the virtualenv and restarts the
  service (TikTok/Instagram changes break yt-dlp often).
- An `install.sh` that sets up the venv, service, and timer on a fresh Pi;
  an `update.sh` that deploys a release tag (`vX.Y.Z` on `main`), backs up the
  database first, checks `/health`, and rolls back to the previous release if
  the check fails. From v0.4.0 on, the check also requires `/health` to report
  the tag's version, so a restart that left the old code running counts as a
  failure (`deploy/health-check.sh`). Run by hand on a tag that's already
  running and healthy, it changes nothing (`--force` reinstalls it); a running
  tag that isn't answering is reinstalled.
- `/health` needs no login and returns `{"status": "ok", "version": "X.Y.Z"}`,
  the version the running release was installed with, so a deploy (or a
  rollback) can be confirmed from any device on the LAN/tailnet without SSH.
  Exposing the version is acceptable because the app isn't on the public internet.
- Releases deploy themselves: a systemd timer on the Pi checks GitHub every
  15 minutes and runs `update.sh` for a new tag. The Pi pulls; GitHub holds no
  deploy secrets and can't reach the Pi. A tag that failed is not retried
  automatically. (Chosen over GitHub Actions deploying through Tailscale/SSH
  or a self-hosted runner, because the repo is public.)
- Nightly backup: copy the SQLite file to a dated file in `DATA_DIR/backups`,
  keep the last 14.
- Optional final step (documented): Tailscale on the Pi and iPhone,
  `tailscale serve` for HTTPS, giving remote access and a full home-screen app.

### 6.10 Home-screen app

Web app manifest + icons + `apple-mobile-web-app-capable` meta, so Add to
Home Screen launches full-screen with its own icon. Mobile-first layout that
adapts to the screen: phones get a bottom tab bar and one column; laptops and
tablets (≥768px wide and ≥512px tall) move the tab bar to the top and show the
recipe photo beside its ingredients and the week's meals beside the grocery list;
desktops (≥1280px wide, same height) get a wider recipe grid. A phone on its side
is wide but short, so it keeps the phone layout. Moving between pages cross-fades,
and a recipe's photo glides between its card (or This week thumbnail) and the
recipe page (CSS cross-document view transitions; Safari 18.2+, others just
navigate). It's off when the phone's Reduce Motion setting is on.

## 7. Left to the builder

- Exact Claude model (start with a small, cheap current model; move up if
  extraction quality is poor) and prompt wording.
- Which transcription API (e.g. OpenAI's speech-to-text); keep it behind a
  small interface so it can be swapped.
- Library choices for migrations, session cookies, and HTTP fetching.
- Visual styling, beyond: mobile-first, clean, readable in the kitchen.
- Test strategy. At minimum, unit tests for unit conversion/combining and
  for parsing Claude's output, plus recorded fixtures for extraction.
- Whether to support both 32-bit and 64-bit Raspberry Pi OS (check what the
  Pi runs; Python and yt-dlp work on both).
