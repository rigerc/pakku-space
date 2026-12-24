# Plan: public modpack pages

Status: built. Last updated 2026-12-23. The page itself was redesigned: [`pack-site-redesign.md`](pack-site-redesign.md) replaces the "Page" section, the category filter, the single-file rule and the file layout below.

## Goal

`just site <slug>` reads a Pakku pack and writes one self-contained HTML page for players. It needs no network, server, frontend build or downloaded jars.

The page describes what players get: the pack name, version, summary, Minecraft and loader versions, supported platforms, links, a searchable list of included projects, and the configuration the pack ships (curated highlights plus an optional list of included config files).

## Decisions

- **Input:** Pakku packs in `packs/<slug>/` only. `.mrpack` and CurseForge archives do not hold project names, so they would need platform API calls.
- **Audience:** players. Do not show internal mod metadata such as jar file names, hashes, IDs, export flags, licence notes or platform differences. Config file paths are shown only in the configuration section; config contents are never published.
- **Source of truth:** `pakku.json` for name, version and override folders; `pakku-lock.json` for Minecraft, loader, platforms and projects; pack override folders for the config inventory.
- **Configuration:** a `Configuration` panel above the project list, plus a `Configs` fact. It combines curated player-facing highlights from `site.json` (`configs` entries with name, description, optional tags and an existing file path) with an automatic inventory of files in the pack's override folders (counts per folder and a collapsible path browser). Packs with no config files hide both.
- **Included projects:** only projects with `Project.exported` true.
- **Icons and descriptions:** included from cached build-time Modrinth metadata (description + icon URL per project), with a CSS monogram fallback and "No description available" when missing. Icons lazy-load from the platform CDN; the page makes no runtime API calls and shows attribution in the colophon. CurseForge-only enrichment is optional and deferred.
- **Category filters:** a single-select category filter built from Modrinth `categories` metadata, combined with search, type and side using AND. Desktop shows a `Category` trigger beside the Side select that opens an anchored 420px popover with chips; mobile replaces the inline Side select with a `Filters` button (active count badge) that opens a bottom sheet containing Side and Category chips plus a “Show N projects” apply button. Chips are sorted by count descending then alphabetically; labels replace hyphens with spaces and title-case each word (`game-mechanics` → “Game Mechanics”). Counts are faceted against search, type and side (ignoring the active category); zero-count chips are hidden unless active. Projects without category metadata remain visible under “All categories” and never match a specific category.
- **Output:** `site/<slug>/index.html` at the repository root by default, with `--output PATH` to write elsewhere. The pack's `build/` folder is already ignored and holds only the metadata cache (`build/site-meta.json`).
- **Publishing:** separate work. Generated HTML is not committed unless a site deployment later needs it.

## Inputs

| Source | Fields used |
|---|---|
| `packs/<slug>/pakku.json` | `name`, `version`, `overrides` folder list |
| `packs/<slug>/pakku-lock.json` | `mc_versions`, `loaders`, `target`, each project's names, slugs, type and files |
| `Pack.projects` | Resolved `side` and `exported` |
| Pack override folders | File inventory and existence checks for config paths (skip `.gitkeep` and hidden files) |
| `packs/<slug>/site.json` | Optional public copy, links and curated `configs` |
| Modrinth API (build time, cached) | Project descriptions, icon URLs and `categories` slugs, looked up by Modrinth project ID |
| `packs/<slug>/build/site-meta.json` | Ignored metadata cache; allows offline and deterministic rebuilds |

Optional `packs/<slug>/site.json`:

```json
{
    "tagline": "One short line.",
    "description": "One or two paragraphs for players.",
    "links": [
        {"label": "Download", "url": "https://example.com/lunarshore"}
    ],
    "configs": [
        {
            "name": "Distant Horizons",
            "description": "LOD radius and update distance tuned for smooth exploration.",
            "tags": ["Client", "Performance"],
            "file": "config/DistantHorizons.toml"
        }
    ]
}
```

Rules for the optional file:

- It stays repository-only and is not added to exported folders.
- Reject unknown keys, wrong types and URLs that are not `https`.
- `configs` entries: `name` and `description` are required non-empty strings; `tags` is an optional list of short non-empty strings; `file` is optional. A `file` must be a relative path that resolves inside one of the pack's override folders and exists on disk (reject absolute paths, `..` traversal and missing files). Limit description/tag lengths so cards stay compact.
- Never render `README.md`; it holds internal decisions and licensing notes.
- Without `site.json`, fall back to the pack name, generated metadata and the automatic config inventory. The page still works.

## Data rules

- Pick project names deterministically, for example Modrinth, then CurseForge, then slug. Do not use `Project.name` directly: it prefers slugs and is meant for logs.
- Keep a project visible when it exists on only one platform. Link to each platform where that project exists.
- Map project type to platform URL paths in one table, verified during implementation. Skip the link rather than guessing an unknown type or missing slug.
- Treat `side` as where a project is required, not as proof of what a download installs. A server-side project can still be shipped to clients when the pack enables `export_server_side_projects_to_client`. Label badges "Client", "Server" or "Both"; do not write "server only".
- Do not show per-mod versions. The lock file stores jar names, not a normalised version. Show the pack version and the project links instead.
- Sort by case-folded display name, then a stable identifier. Omit timestamps from the output so repeated runs produce identical bytes.
- Metadata comes from batched Modrinth lookups (`/v2/projects?ids=[…]`), stored in `build/site-meta.json` keyed by project ID with title, description, icon URL and normalized `categories` (lowercase slugs, deduplicated, sorted). Reuse the cache when the project set is unchanged, refetch missing IDs automatically, and allow `--refresh-meta`. Network failure with a cache warns and renders from cache; without a cache, render without metadata rather than fail.
- Descriptions are untrusted plain text and must be escaped. Prefer Modrinth title over lock names; expect missing metadata for CurseForge-first projects and render the monogram + "No description available" fallback. Projects with no metadata (or an empty `categories` list) have no category slugs and appear only under “All categories”.
- Category labels are derived from the slugs, never hardcoded; the category chip list is the union of categories on included projects, sorted by initial count descending then label alphabetically. Each project row carries its normalized slugs in `data-cats` (space-separated) and the initial counts are rendered in the HTML so the chips work before the script runs; the script recomputes faceted counts against search, type and side.
- Icons are `https` CDN URLs rendered lazy with fixed 42×42 dimensions, empty `alt`, `referrerpolicy="no-referrer"` and an error handler that removes the image to show the monogram tile behind it. Each row also carries a deterministic monogram from the project name.
- Config inventory: collect files from the folders listed under `overrides` in `pakku.json` plus `.pakku/overrides`, `.pakku/client-overrides` and `.pakku/server-overrides` when present; ignore `.gitkeep`, hidden files, empty folders, and bundled projects in the `.pakku` folders (`mods`, `resourcepacks`, `shaderpacks` and so on). Sort folders in override order and files alphabetically. Counts feed `Configs` (total and per-folder breakdown, e.g. `516` / `514 config · 1 kubejs · 1 .pakku/server-overrides` for the current LunarShore snapshot) and the panel meta. Publish only relative paths and counts; never read or render config file contents (they may contain tokens or server settings).
- Curated config highlights are trusted-field-validated but still escaped like all other copy. A referenced `file` must exist in the inventory; validation fails otherwise. Without curated entries, the panel shows meta `Configuration · N files` and only the file browser. With zero config files, omit the panel and the `Configs` fact.

## Layout

Visual concept and tokens: [`pack-site-design.md`](pack-site-design.md) and [`../design/pack-site-concept.html`](../design/pack-site-concept.html).

New and changed files:

| Path | Purpose |
|---|---|
| `scripts/packtools/site.py` | Collect page data, merge cached metadata, inventory config files, render HTML, write the file |
| `scripts/packtools/site_meta.py` | Fetch/cache Modrinth descriptions, icon URLs and category slugs (pure merge step testable offline) |
| `templates/site/page.html` | Page structure, inline CSS and progressive-enhancement script |
| `scripts/packtools/cli.py` | `site` subcommand |
| `justfile` | `just site <slug> [--output PATH]` |
| `tests/test_site.py` | Data, escaping, URL and determinism tests |

Split the module into pure steps so tests need no browser:

- `load_page(pack: Pack) -> Page`
- `render_page(page: Page) -> str`
- `write_page(slug: str, output: Path | None) -> Path`

## Page

1. Sticky left rail: kicker, pack name, tagline, external links, ruled facts (Minecraft, loader, platforms, configs, projects), optional description from `site.json`.
2. Configuration panel at the top of the main column: curated highlights grid (name, tag pills, description, mono file chip) when present, then a nested `<details>` “Browse N included config files” browser grouped by override folder with relative paths in a focusable scroll region. Open on desktop; collapsed to a 44px summary row on load at ≤620px via JS (stays open without JS).
3. Controls: search (name + description), type tabs with counts, side select, Category trigger (desktop), Filters button (mobile), clear button, result count. The Category trigger and mobile Filters button open the same filtered dialog (`role="dialog"`, labelled, chips with `aria-pressed` and live counts): desktop as an anchored popover beside the Side select, mobile as a bottom sheet with backdrop, Reset, close and “Show N projects”. Escape, backdrop/outside click, Apply/close and chip selection on desktop close it and restore focus to the trigger; mobile locks body scroll while open. All content is present and readable without JavaScript; the script only hides non-matching rows and updates counts.
4. Groups for mods, resource packs, shaders, data packs and worlds, showing only non-empty groups. Each row has a 42px icon (or monogram), project name, one-line description (2-line clamp on mobile), side badge and platform links.
5. Colophon: pack version, Minecraft/loader and metadata attribution. No machine or build metadata.

Visual reference: [`pack-site-design.md`](pack-site-design.md) and [`docs/design/pack-site-concept.html`](../design/pack-site-concept.html).

Implementation constraints:

- One HTML file with inline CSS and script; no external fonts or runtime API calls. Only icons load from the platform CDN, lazily, with monogram fallback. Everything except icons works offline and from `file://`.
- Responsive, keyboard accessible, labelled inputs, visible focus styles, readable contrast and light/dark colours from `prefers-color-scheme`. Mobile: 16px inputs to avoid iOS zoom, 38–44px controls, single scrollable type-tab row, compact 2×2 facts grid, no horizontal overflow.
- Escape every dynamic value with `html.escape(..., quote=True)`, including descriptions, config highlights, tags, file paths and titles.
- Allow only `https` URLs. External links get `rel="noopener noreferrer"`.
- The script filters existing rows with `hidden` and updates counts; it never inserts markup with `innerHTML`. Build the description search index from row text at startup instead of duplicating it in `data-*` attributes. Category filtering reads `data-cats` slugs; faceted counts recompute from rows matching search, type and side, hiding zero-count chips unless active. With no matches, show the empty state and a button that clears search and filters (including category).
- Popover positioning must not be broken by ancestor `backdrop-filter`; render the dialog as a direct child of `body` and position it in document coordinates on desktop (fixed bottom sheet on mobile), closing the popover on outside click, Escape, scroll or resize.
- Large packs are expected (`lunarshore` has 372 exported projects), so keep rows compact and icons lazy-loaded. Embedding icons as data URIs would add megabytes.

## Commands

```bash
just site my-pack
just site my-pack --output /tmp/my-pack.html
```

- `just site` reads pack files, updates the metadata cache when needed and never downloads mods, runs Pakku or requires `just check` first. Add `--refresh-meta` to refetch Modrinth metadata.
- Missing packs and malformed lock or config files fail with the existing error handling.
- Write through a temporary file and replace the destination atomically.
- Print the path written.

## Tests and acceptance

- Only exported projects are listed.
- Missing sides and missing names or slugs on one platform are handled.
- Names, descriptions and optional copy containing HTML characters render as text; unsafe URLs are rejected.
- Metadata cache merge is tested offline: reuse, missing IDs, network failure fallback, and monogram/no-description fallback for projects without metadata.
- Categories: projects with metadata render normalized slugs and chips sorted by count then label; projects without metadata or an empty category list render no chips and stay visible only under “All categories”; repeated renders keep chip and row order byte-identical; unknown category slugs are labelled deterministically (hyphen → space, title case).
- Config inventory: counts and folder order match a fixture pack; `.gitkeep`, hidden files and empty folders are ignored; side-specific override folders are included; a pack with no config files hides the panel and fact; config file contents never appear in the HTML.
- Curated config validation: unknown keys, missing/empty name/description, bad tags and missing or traversing `file` paths fail with `SetupError`; valid entries render escaped with tag pills and file chips; without `configs`, the panel shows only the count and file browser.
- Repeated renders from the same cache are byte-identical.
- Page data hides hashes, mod jar file names, internal IDs and export flags.
- `just lint` passes.
- Manual check on `trial-a` and `lunarshore`: open the file without a server, confirm search/type/side/category filtering combines with AND (including description search), empty state and clear-all reset, icons fall back to monograms when offline, config panel expands/collapses and lists all shipped config files, and `lunarshore` omits the project with `export: false`.
- Browser interaction checks (desktop and 390px mobile): category facets update from search/type/side, zero-count chips are hidden unless active, selecting the active category clears it, “All categories” clears it, desktop outside click/Escape/scroll closes the popover and restores focus, the mobile Filters sheet opens with backdrop/scroll lock, badge count is correct, “Show N projects” applies and returns focus, Reset clears side/category, Escape closes, and there are no console errors or horizontal overflow.
- No change to `just check`, exports or pack archives.

## Later, not in this plan

- CurseForge metadata enrichment (using the existing CurseForge key) for CurseForge-first projects, including merged CurseForge category names.
- Multi-select category filters (OR within categories) or an optional category grouping if players need it.
- Downloaded/resized icons embedded for fully offline icon display.
- Filtering the included config-file browser and linking config highlights to external docs.
- An index page at `site/index.html` listing all generated packs.
- A deployment workflow that publishes generated pages.
- Per-project name or description overrides in `site.json` if platform text proves unsuitable.
