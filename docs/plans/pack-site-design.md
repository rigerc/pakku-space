# Design concept: public modpack page

> Replaced on 2026-12-23 by [`pack-site-redesign.md`](pack-site-redesign.md) and [`DESIGN.md`](../../DESIGN.md). Kept for its reasoning about data and metadata.

Companion to [`pack-site.md`](pack-site.md). Visual concept:
[`docs/design/pack-site-concept.html`](../design/pack-site-concept.html) — self-contained markup/CSS/JS built from LunarShore's real lock data, live Modrinth metadata (372 exported projects, 349 icons, 351 descriptions, categories) and its override folders (4 curated config highlights over the 516 listed config files). Copy and external links in the mockup are illustrative; icon URLs point at the Modrinth CDN.

## Direction

**Field guide, not storefront.** Editorial typography, hairline rules and one accent colour carry the layout; mod icons and one-line descriptions now give each row identity without turning the list into a card grid.

- Warm paper background, near-black ink, deep-green accent. Hairline rules, nearly square corners (2–6px), no shadows or gradients.
- Serif for the pack name and monogram fallbacks, system sans for names/descriptions/controls, small mono for metadata and counts.
- Light and dark themes are peers via `prefers-color-scheme`. System fonts only; no runtime API calls.

## Layout

### Desktop

- **Left rail (sticky when viewport is at least 760px tall; internally scrollable if needed):** kicker (`Modpack · v0.1.0`), pack name, tagline, primary download + quiet external links, ruled facts (Minecraft, loader, platforms, config file count, project counts), optional about paragraphs.
- **Configuration panel:** sits at the top of the main column, bordered by strong hairlines, open on desktop. Curated highlights in a two-column grid (name, tag chips, short description, mono file-path chip), then a nested `<details>` file browser. It scrolls away with the page; the control bar sticks once it reaches the top.
- **Sticky control bar:** search, type tabs with total counts, side select, **Category** trigger, result count. The Category trigger opens a 420px popover anchored under it with single-select chips (sorted by count descending, then alphabetically) and an “All categories” chip. The trigger shows `Category · All` or the active category name in accent; selecting a chip applies immediately and closes the popover; outside click, Escape, scroll or resize closes it and focus returns to the trigger.
- **Grouped list:** Mods, Resource packs, Shaders, Data packs, Worlds (non-empty only).
- **Row (60px):** 42px icon tile · name (15px semibold) with one-line description below (13px soft, ellipsis, full text in `title`) · side badge · platform links right-aligned. Columns `42px | 1fr | 74px | 160px` so icons, badges and links line up across every row. Numbered indexes were dropped; the icon replaces them.
- **Colophon:** pack/version + MC/loader, plus attribution: “Descriptions and icons from Modrinth · links to Modrinth and CurseForge”.

### Mobile (≤620px)

- **Compact hero:** 40–50px title, tighter margins, 2×2 facts grid + Projects spanning both columns, 14px about copy. First project row is visible just below a 844px-tall viewport's fold.
- **Configuration panel collapses** to a 44px summary row (`Configuration · 4 highlights · 516 files` + `+`) on load at ≤620px via JS; expanding shows single-column highlights and the file list. Without JS it stays open and readable.
- **File browser:** grouped by override folder (`config 514`, `kubejs 1`, `.pakku/server-overrides 1`), relative paths in 10.5px mono, one full-width column (no wrapping mid-path), max-height 280px desktop / 260px mobile with its own scroll, `tabindex="0"` + `role="region"` for keyboard scrolling. Collapsed by default behind “Browse 516 included config files”.
- **Sticky 112px control bar:** 16px search input (avoids iOS focus zoom), single-row horizontally scrollable type tabs with a right-edge fade mask, and a **Filters** button replacing the inline side select. The button carries an accent count badge for active side/category filters. It opens a bottom sheet (backdrop, serif title, Reset, × close, Side chips, Category chips, full-width “Show N projects” button); body scroll locks while open and focus returns to the button on close. Clear “×” button in search appears when the query is non-empty.
- **Row anatomy:** 3-line grid on a 40px icon column — name + right-aligned badge / up-to-2-line description / platform links. Text input and buttons are 38–44px tall; links get 5px vertical padding for tap targets. No horizontal page overflow.
- **Smaller type rules:** group headers and result count tighten; description clamps to 2 lines with `-webkit-line-clamp`; external-link arrows stay.

## Mod metadata

- **Build-time enrichment only.** `just site` resolves names/sides from the lock file, then fills descriptions and icon URLs from Modrinth metadata for each project that has a Modrinth ID (batched requests, e.g. 100 IDs per call).
- **Cache:** store fetched metadata under the pack's ignored `build/` tree (e.g. `build/site-meta.json`), keyed by Modrinth project ID. Reuse when the project set is unchanged; refetch missing entries automatically and add `--refresh-meta` to force. If the network fails and a cache exists, render from cache and warn; if no cache exists, render without metadata rather than failing.
- **CurseForge-first projects:** shown with a CSS monogram tile (“AM” for AllTheLeaks) and “No description available” until optional CurseForge enrichment (using the existing `.env` key, cached the same way). The concept shows 20 such fallbacks.
- **Icons:** reference platform CDN URLs (`loading="lazy"`, `decoding="async"`, `width/height=42`, `referrerpolicy="no-referrer"`, `alt=""`). The monogram sits behind the image; `onerror` removes the image to reveal it. This keeps the HTML light (~363KB for LunarShore incl. 372 rows) — embedding icons as data URIs would add ~7.5MB raw for this pack, so lazy CDN loading is recommended. Offline, icons fall back to monograms; names, descriptions, filters and links still work.
- **Search index:** descriptions are searchable; the script builds the index from rendered name/description text at startup instead of duplicating it in `data-*` attributes.
- Platform descriptions are plain text and always escaped before rendering. No per-mod versions, file names or internal IDs appear.

## Category filters

- **Data:** Modrinth’s project responses already include `categories`; store them in the same build-time metadata cache (`build/site-meta.json`) as a list of lowercase slugs per project. Labels are derived by replacing hyphens with spaces and title-casing each word (`game-mechanics` → “Game Mechanics”, `worldgen` → “Worldgen”). Projects without Modrinth metadata (CurseForge-first) simply have no categories and remain visible under “All categories”.
- **Desktop UI:** single-select `Category` trigger sits beside the Side select and opens the chip popover described above. Selecting the active category again clears it; “All categories” clears it explicitly. Active state is shown on the trigger in accent green.
- **Mobile UI:** category and side filters live together in the bottom sheet opened by **Filters**, keeping the sticky bar at the same height as before. Chips are 38px tall with 13.5px text; the sheet scrolls if categories overflow and shows a live “Show N projects” label on the apply button.
- **Semantics:** filters combine with AND: search (name + description) ∧ type ∧ side ∧ category. Category counts are faceted against the current search, type and side (ignoring the category itself); zero-count categories are hidden unless currently active, so the chip list shrinks from 30 to the relevant ones (e.g., 11 visible for Shaders). “All categories” shows the count matching the other filters.
- **Accessibility:** chips are real buttons with `aria-pressed`; the panel is a labelled `role="dialog"` with `aria-expanded` on the trigger, focus moved to the active/first chip on open and returned to the trigger on close; Escape closes; on mobile the backdrop closes and background scroll is locked while open.

## Pack configuration

The page shows what a pack preconfigures without exposing raw config values (config files can contain tokens or server settings).

- **Automatic inventory (no `site.json` needed):** scan the override folders declared in `pakku.json` (`config`, `defaultconfigs`, `kubejs` by default, plus `.pakku/overrides`, `.pakku/client-overrides`, `.pakku/server-overrides` when present), skipping `.gitkeep`, hidden files, and bundled projects in the `.pakku` folders (`mods`, `resourcepacks`, `shaderpacks` and so on). Counts per top-level folder feed the `Configs` fact (`516` / `514 config · 1 kubejs · 1 .pakku/server-overrides` for the current LunarShore snapshot) and the panel meta. If the pack ships no config files, both the fact and the panel are omitted.
- **Curated highlights (optional `site.json`):**

```json
"configs": [
  {
    "name": "Distant Horizons",
    "description": "LOD radius and update distance tuned for smooth exploration on mid-range GPUs.",
    "tags": ["Client", "Performance"],
    "file": "config/DistantHorizons.toml"
  }
]
```

  `name` and `description` are required non-empty strings; `tags` is an optional list of short labels; `file` is optional and must resolve inside one of the pack's override folders (reject traversal, absolute paths and missing files). Unknown keys fail validation. Each item renders as a highlight card with mono uppercase tag pills and a small mono path chip; text is escaped. Without curated entries the panel header becomes `Configuration · 516 files` and shows only the file browser.
- **Rendered file browser:** every shipped config path is listed relative to its override folder, sorted. Only paths and curated descriptions are published — never file contents, sizes or hashes. The panel does not require network access.
- In the concept, the four highlights are grounded in real LunarShore files (`DistantHorizons.toml`, `NoChatReports/NCR-Client.json`, `almostunified/startup.json`, `bettergamerules/presets/Relaxed Survival.json`); the browser lists all 516 non-hidden files from `config/`, `kubejs/` and `.pakku/server-overrides/`.

## Refinements

- Search field has a clear button that replaces the `/` hint while typing; `/` still focuses, `Escape` clears or blurs.
- Side badge wording stays Both / Client / Server. Fallback rows use the same neutral card language, never broken images.
- Empty state keeps the serif message + reset button; result count is `aria-live`.
- Rail stickiness only applies on tall desktop viewports so its bottom is never unreachable.

## Tokens

| Token | Light | Dark | Use |
|---|---|---|---|
| `--paper` | `#f4f1e7` | `#0f1210` | page background |
| `--paper-raised` / `--paper-hover` | `#ebe6d7` / `#ede8d9` | `#171c18` | inputs, icon tiles, hover rows |
| `--ink` | `#191b18` | `#e8e6dc` | text, active tab fill |
| `--ink-soft` | `#5b6155` | `#a2aa9c` | descriptions, secondary text, links |
| `--line` / `--line-strong` | `#d3ccba` / `#a8a18d` | `#2a312b` / `#4b554c` | row and section rules |
| `--accent` / `--accent-ink` | `#1e5c40` / `#f6f4ec` | `#7fcca3` / `#0e1a13` | primary button, “Both” badge |
| `--badge-client` | `#2f4f8f` | `#9fb8ff` | Client badge |
| `--badge-server` | `#8a4b12` | `#e0a36a` | Server badge |
| `--focus` | `#b45309` | `#e0a36a` | focus rings |

Type: serif stack (Iowan Old Style/Palatino/Georgia), system sans, system mono. Pack name `clamp(3rem, 5.4vw, 4.4rem)` (mobile `clamp(2.5rem, 11vw, 3.2rem)`), tagline ~17px (15.5px mobile), row name 15px/600, description 13px (12.5px mobile), metadata 9.5–11px tracked mono, links 12.5px underlined.

## Accessibility and states

- No-JS readers get the complete list with metadata and no inert controls (`html.js` gates the control bar).
- Icons are decorative (`alt=""`, wrapper `aria-hidden`); project names carry meaning. Badge meaning is text + dot, never colour alone.
- External links use `rel="noopener noreferrer"` and `↗`. Focus rings are always visible; reduced-motion disables transitions.
- Transitions stay 120–150ms on colour/background only. Hover rises to raised paper; links shift to accent.

## Open choices before implementation

1. **Icon delivery:** lazy CDN icons + monogram fallback (recommended, concept) vs downloading/resizing icons into the HTML at build time for fully offline icons.
2. **CurseForge metadata:** leave CurseForge-first rows on monogram + no description (v1) or add optional enrichment via the existing CurseForge key.
3. **Mobile description:** keep a 2-line clamp (concept) or drop to 1 line to fit more rows per screen.
4. **Config file browser:** keep the full collapsible path list (concept, useful for players and server admins) or show only curated highlights + the file count on the public page?
5. **Config highlights without `site.json`:** show only the automatic count and file browser, or derive highlights from top-level config groups? Recommend curated copy only, since raw config values are not safe to auto-publish.
6. **Category selection:** single-select (concept, simpler provenance) or multi-select with OR within categories?
7. **Category source:** Modrinth categories only (concept) or merge CurseForge categories when that enrichment exists.
8. **Accent colour:** one fixed green accent for all packs (recommended) or an optional `accent` key in `site.json` with a safe palette.
