# Design guide

Read this before changing anything the user sees. The owner chose this look on purpose and asked that it stay cohesive, sophisticated and not generic. New UI should look like it was always part of the page.

## The idea

A printed ledger or almanac, not an app dashboard. Warm paper, black ink, hairlines between rows, a literary serif for what the owner wrote and for figures, and a quiet sans for the app's own words. Each section is a flat shaded area with slightly rounded corners; headings sit on the shade with no rule under them. Nothing floats: no shadows, no borders around sections.

When in doubt, remove decoration. If a new element needs a box, a shadow, an icon or a new colour to be noticed, the layout is wrong.

## Never

- Large radii, drop shadows, gradients, glows, blur, pills, badges. Corners are *slightly* rounded and only from the three radius variables: `--radius` 6px (sections, panels' open edge 10px), `--radius-control` 4px (buttons, boxes, ticks), `--radius-cell` 2px (day squares). Nothing is fully round except the half-disc on the light/dark button.
- Italics, anywhere. Headings are upright semibold; placeholders and empty-state sentences are upright and muted. The italic Fraunces face is no longer loaded.
- Emoji or icon fonts. Arrows and marks are plain text characters (← → ↑ ↓ ▲ ▼ ·) or small inline SVG.
- New colours. Everything comes from the variables at the top of `static/style.css`.
- A fourth typeface. There are three, all served locally from `static/fonts/`: Fraunces, IBM Plex Sans 500, and IBM Plex Mono 500 (day numbers and chart axes only).
- Anything loaded from the internet: no CDNs, web fonts, analytics or frameworks. The page must work with the internet down.
- Browser `alert` / `confirm` / `prompt`. Confirmation is built into the page.

## Colour

Every colour has one job. Do not borrow a colour for another job.

| Variable | Light | Dark | Job |
| --- | --- | --- | --- |
| `--paper` | `#f4efe6` | `#15130f` | Page ground. |
| `--band` | `#ebe4d6` | `#27231c` | Behind each section on the sheet (habits, the day, each list), and nowhere else. |
| `--ink` | `#1a1814` | `#ece6da` | Text, names, figures, rules that open a section, outlines of controls. |
| `--muted` | `#6b655a` | `#9b9385` | Labels, captions, placeholders, anything secondary. |
| `--rule` / `--faint` | ink at 18% / 9% | ink at 22% / 10% | Hairlines between rows; empty tracks and empty calendar squares. |
| `--primary` | `#27406f` Prussian blue | `#a3b8e8` | Done, chosen or current: ticks, chart bars, filled calendar squares, the selected segment of a control, section headings, the pencil's ✓ and + while a list is being edited. |
| `--accent` | `#b5371b` vermilion | `#e8683f` | Rare. Today's marker, a fully finished day, editing a past day, Delete, the focus ring, error messages. |
| `--bad` `--okay` `--good` | `#a52e18` `#d2a020` `#2e9c86` | `#d9532c` `#c99a2c` `#2f9f84` | The day rating only. |

Rules that follow from this:

- Body text and numbers are always ink or muted, never blue, red or a rating colour. Colour goes on a mark beside the text.
- Roughly: the page is paper and ink, blue is a tenth of it, vermilion is a few pixels.
- A rating is never shown by colour alone. It always has a text label, and its mark fills a third, two thirds or all of its square. Keep that when adding anything that shows ratings.
- Dark mode is not an inversion: each colour has its own chosen dark value. The dark values appear twice in the stylesheet (device preference, and the toggle). Change both.
- Before changing `--primary` or the rating colours, check them for colour-blind separation against each other and against both grounds. The current set was checked with the validator in the `dataviz` skill.

## What can be changed, and what is a record

- **Outlined in ink: press or type here.** Ticks, buttons, text boxes, the rating, the day arrows.
- **Flat: just a record.** Squares, bars and figures have no outline.
- **Shaded: a section.** The habits, the day and each list sit on `--band`, with a gap of plain paper between them. The one-line record under the day is never shaded.
- **The pencil is the one bare icon that changes things.** It sits right after each list's heading. It is not outlined, so it stays quiet; everything it opens is outlined.
- The outlined column in the ledger is the day the ticks change.
- Underlined text opens more of the same (`.more`, `.link`).

Never outline a record, and never leave something that changes data without an outline (the pencil and its ✓ / + are the exception).

## Type

| Use | Face | Size | Notes |
| --- | --- | --- | --- |
| Headline (the date) | Fraunces 500 | 30px | One colour (ink), one weight. No italic or blue part. |
| Section heading | Fraunces 600 | 20px | Blue, upright, no rule under it. Muted in the record panel. |
| Habit names | Fraunces | 18px | Ink. |
| List items (people, tasks, to try) | Fraunces | 15px (16px on phones) | Ink. Smaller than habits so the habits read as the main thing. |
| Figures | Fraunces 380 | 15 to 32px | Ink, tabular figures (`font-variant-numeric: tabular-nums`) so columns line up. |
| Body, notes, inputs | Fraunces | 16px | Placeholders are upright and muted. |
| Labels, buttons, captions | IBM Plex Sans 500 | 13px (12px beside list items) | Sentence case, as written. Muted unless it is a control. |
| Day numbers over the ledger, chart axes | IBM Plex Mono 500 | 9 to 10px | Even-width digits keep the columns tidy. Nowhere else. |

Do not add sizes between these. Inputs must stay at 16px or more or phones zoom the page on focus.

## Layout

- **One screen from 760px wide, and the page itself never scrolls.** Top: one line with the date, the day arrows, the progress line, the count and the light/dark button, indented to line up with the headings inside the sections. Below it two columns: on the left the habits, the day (rating and note) and the one-line record; on the right People, Days since and To try. There is no top bar, key or Arrange.
- **Boxes scroll, not the page.** The habit list and each list scroll inside their own section once they are longer than it; a box with more below fades out at the bottom (`.scroll.more-below`), and the heading shows how many there are. The ledger's day heading stays put above the scrolling habits.
- **The lists share the right column by need** (`fitLists` in `script.js`): a list that fits keeps its full height, and only the longest give way and scroll, so a long People list never cuts a row off a short list. The last list takes whatever room is left.
- `tests/e2e/fit.py` checks the common sizes, every period, and a crowded tracker (25 habits, 14 people).
- Below 760px it is one column that scrolls: the date line, habits, the day, the record line, then the lists.
- A new section is a `.band` with a `.section-head`; give it `data-edit="<name>"` and an `EDIT_SECTIONS` entry if its list can be edited.
- Panels are `<dialog class="panel">`, full height on the right, with a rounded open edge. They hold each list's history and details (reached from **More** while the list is being edited) and the Full record. They may scroll. The sheet stays visible behind them.
- Lines: 1px ink frames a control; 1px `--rule` separates rows. Section headings have no rule. Nothing else draws a line.
- Lists are rows between hairlines with the name on the left and the figure and action on the right.

## Components to reuse

Use these classes before inventing a new control.

- `.label` — the small muted sans caption, in sentence case.
- `.box-button` — any action that changes something or moves the day (Done, In touch, Undo). `.box-button.danger` for Delete in a panel.
- `iconButton(icon, label, className, onClick)` — a bare icon button from `ICONS` (pen, check, plus, up, down, cross) with its label as `aria-label` and tooltip. `.pen-button` for the heading tools; add `.box-button` to outline one (the day arrows).
- `deleteButton(name, onDelete)` — the outlined vermilion ×; the first press arms it ("Delete"), the second within four seconds deletes.
- `.text-button` — a quiet action that changes nothing. Add `.link` when it opens more.
- `.cells` — a ledger row of days; fill it with `fillCells()`. Use it for anything shown per day on the sheet.
- Segmented control — a row of joined outlined buttons with the chosen one filled blue (`.periods`, `.rating`, `.area-choice`). Use for a choice among two to five options. Where "none" is allowed, pressing the chosen one again clears it; do not add a "None" segment. Do not use a `<select>`: it cannot be styled to match and zooms the page on phones.
- `.sorts` — a row of plain text choices with the chosen one underlined in blue; it wraps on narrow screens. Use it where a segmented control would be too wide for a phone (sort order, filters, kinds). Build it with `fillChoices()`.
- `fillRating()` — fills a `.rating` element with the Bad / Okay / Good buttons. Anything that gets rated uses this, with the same three levels.
- `.weekday` rows inside `.weekdays` — label, track, percentage. Use for any short list of shares (weekdays, areas); add `.wide` for longer labels.
- `.section-head` — upright blue heading, then `.edit-tools` (the pencil), then anything with `margin-left: auto` on the right (the period control, the count).
- `.rows` — a list separated by hairlines. `.actions` under a row in a panel holds its edit buttons.
- `.add` — an outlined text input joined to its button. Only inside panels now; on the sheet, adding is the pencil's +.
- `.track` — a thin horizontal bar for a share of 100%.
- `renderCalendar()` in `script.js` — the strip or week grid of day squares. Used in the full record.
- `[data-tip]` — any element with this attribute gets the hover tooltip.

## Behaviour

- **Ticking is the page's main job**: the name and the box are both targets (44px on phones), and it responds instantly (the save follows).
- **Nothing destructive happens on one press.** Delete asks for a second press within four seconds. Actions that are easy to trigger by accident get an Undo (tasks).
- **Editing happens in place, behind the pencil.** The pencil beside a heading turns that list into text boxes: type to rename (saved on Enter or leaving the box), ↑ ↓ to reorder habits, × to delete (pressed twice), + for a blank row at the bottom (Enter adds it and leaves a fresh blank row; leaving an empty one drops it). The ✓ or Escape finishes. One list is edited at a time. **More** opens the list's panel for history, areas and To try details. There are no add boxes on the sheet.
- **Text saves itself.** No Save buttons. Show a quiet status ("Saving…", "Saved") and never overwrite a box someone is typing in.
- **Errors appear in the banner at the top** using the server's own message. Never fail silently.
- **Remember view choices on the device** (period, sort, theme) with `saveSetting`. The theme choice only lasts until the next sunrise or sunset when a location is set.
- **Empty states** are one muted sentence saying what to do (usually: press the pencil).
- **Say what the numbers mean.** Where a chart exists to answer a question ("what am I neglecting?"), put the answer under it as one sentence, as the area breakdown does.

## Charts

- One series, one colour: blue on a faint track or faint grid. No legends for a single series; the heading names it.
- Thin marks, a 2px gap between bars, solid hairline grid, labels in muted mono. Label a few points, not every one.
- Every mark has a hover tooltip, and the exact numbers are also on the page as text.
- Too many days for the width become weekly bars. Do not draw bars thinner than about 3px.
- A habit's rate only counts days since the habit started.

## Phones

- Phones scroll down; fitting on one screen applies to wide screens only.
- Must work from 320px wide with no sideways scrolling. Only a calendar may scroll sideways, inside its own strip.
- Anything tappable is at least 40px tall on a phone or touch screen (the `pointer: coarse` / `max-width: 759px` block). The owner uses a touch-screen laptop in landscape, so check `has_touch` at 1280×800 too.
- On phones a habit's days sit under its name and tick; change, streak and best are hidden.

## Accessibility

- Real controls: buttons are `<button>`, ticks are checkboxes inside labels, the rating is a radio group, toggles carry `aria-pressed`.
- Visible focus ring (vermilion) on everything focusable.
- Respect `prefers-reduced-motion`. Motion is limited to the tick drawing itself and the progress line.
- User-entered text goes in with `textContent`, never `innerHTML`.

## Checking a change

```bash
pytest                 # backend
tests/e2e/run.sh       # the page, in a headless browser, on a throwaway instance
```

The browser checks cover behaviour, the exact colours, phone widths from 320 to 430px and both themes, and save screenshots to `tests/e2e/shots/`. Passing checks do not prove it looks right: open the screenshots (light, dark, desktop, phone) and look at them before calling a visual change done. Add a check to the matching script for any new behaviour.
