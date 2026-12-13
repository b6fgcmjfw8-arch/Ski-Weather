# Design A: "Alpine sky"

## Direction
- **Weather-app atmosphere.** The page sits on a sky gradient with a faint snowy ridge silhouette in the header: pale glacier blue by day, deep night navy in dark mode (no more neutral grey). Cards are soft, rounded (22px) and slightly translucent.
- **Glanceable first.** Big thin numerals for snow totals, a score ring per day, Apple-Weather-style temperature range bars and custom SVG weather icons. Your eye gets the answer before reading any text.
- **Calm chrome.** Small-caps section labels with line icons replace the bold headings. Secondary text and gridlines are quiet, so the data is the loudest thing on the page.
- **Thumb-first on phones.** There's a floating frosted bottom tab bar with icons, on the iOS pattern. On desktop it becomes a centred segmented control in a sticky frosted header, with a two-column layout.
- **Each data type keeps its colour on every chart** (checked with the dataviz validator in both modes): snow = blue, temperature and freezing level = orange, feels-like = violet, gusts = teal, ridge wind = amber.

## Key changes
- `index.html`: an inline SVG icon sprite, the ridge silhouette, and tab buttons with icons. The nav moved into the header row (fixed bottom bar on phones), and the cards are wrapped in `.col` columns for the desktop grid. The Summary headline now sits outside the cards as a hero line. Theme `meta` tags for light and dark. All IDs, `data-tab` attributes and `?v=__V__` strings are unchanged.
- `style.css`: full rewrite with light and dark tokens. Tap targets are at least 40px: 44px theme and radar buttons, a 52px tab bar, 46–60px rows. Custom radar slider, rounded Leaflet controls, and dark-mode map tiles (CSS filter on the tile pane only, so radar colours are unaffected).
- `app.js` (rendering only):
  - SVG sky icons in place of emoji, and score rings in place of rating badges.
  - A temperature range bar on a scale shared by all days, coloured by temperature.
  - Best bet and storm potential shown as inset insight tiles.
  - Weather-event icon tiles, calendar-chip event dates, and open-share bars for lifts, runs and run areas.
  - Typographic minus sign (−) on temperatures.
- `charts.js`: faint vertical day gridlines (at labelled days), soft gradient washes under freezing level and gusts, and hover dots that follow each series at the crosshair. A frosted tooltip.
- `map.js`: the play/pause button uses SVG icons, and the marker colour matches the accent.

## Round 2 refinements
- **Denser day list.** It now uses a fixed grid (borrowed from C): 68 / 26 / 44 / flexible snow column / 100px temperature. Rings are 34px, rows are about 54px with 6px vertical padding, and "% great" is tucked in tight under the ring. The snow column is the flexible one, so "20% 5+cm" plus the storm chip fit at 390px. There are breakpoints for ≤374px and ≥600px, and a wider temperature bar on tablet and desktop.
- **Dimmed zero-snow days** (from C). Non-snowy days use secondary colour at 500 weight. Snowy days (≥0.5 cm, or ≥50% chance of 5+ cm at long range) use bold "snow ink" blue.
- **Score tiers.** Epic (≥88) and Great (≥78) are now solid discs: navy and blue in light mode, ice disc with dark ink and blue in dark mode. Good is a blue arc. Fair and Poor are muted arcs with muted numbers.
- **Snow report "board"** (idea from B, kept calm). The Snow report and Lifts & runs open cards get a tinted gradient surface with a faint ridge silhouette. The treatment is stronger in dark mode, with a deep alpine blue and an inner highlight.
- **Summary.** C's "Today" pill and a "Best day" callout with a block label and an accent edge. The headline stays on the sky gradient and has high contrast in both modes.
- **Tab bar clearance.** Body padding is 100px plus the safe-area inset, so the last card always clears the floating bar. On desktop the bar becomes header tabs.
- **Polish.** Chart reference labels are now 11px.

## Round 3 (final polish, from B and C's critique)
- **Day rows:**
  - Grid is now 78 / 22 / 50 / flexible / 106 with a 6px gap, and day names don't wrap.
  - Below 400px, "5+cm" sits on its own line.
  - Below 380px, the temperature bar is hidden and only the numbers show.
  - Low and high temperatures are fixed at 34px with a 6px gap.
  - "% great" is 11px, weight 500.
- **Score rings for every day:**
  - Epic and Great get a thicker ring with a tinted fill.
  - Fair and Poor arcs are ≥3:1 against the card in both modes.
  - Numbers are primary colour, 700 weight, on all tiers.
- **Charts:**
  - Ridge wind is a 1.5px slate context line drawn under the teal gusts.
  - The light-mode temperature and freezing-level orange is now #e0661f (≥3:1 contrast).
- **Hierarchy:**
  - Card titles are sentence case, 16.5px, weight 650, with an accent icon. Small-caps overlines are kept only for small labels.
  - h1 is weight 750.
  - The header ridge now has 3 layers, with the front ridge in the page colour so the sky blends into the page.
  - The Summary headline uses a system serif.
- **Board:** a light gradient (#e3effc→#c9def7) with a blue 1px border, numbers at weight 450, and a matching deep-blue board in dark mode.
- **Tab bar:** the selected tab is a solid accent with white text.
- **Lifts and radar:**
  - Lift names truncate with an ellipsis, and the hours are 11.5px.
  - The radar loading pill moved to the top-right, the attribution has readable contrast, and the phone map is shorter so the legend clears the tab bar.

## Would still improve
- At 360px, "Tomorrow" sits close to the weather icon.
- The freezing-level wash goes across the gap where data is missing. Splitting the wash into separate segments would be cleaner.
- The "Now" marker on the 14-day charts could get a small label pill. I left it out to avoid adding text.
- The hover crosshair and dots stay on screen after the tooltip hides on scroll. This behaviour was already there in the original.
