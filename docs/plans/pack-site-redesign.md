# Plan: redesign the pack pages as a metro map

Status: built on 2026-12-23. Its layout was replaced on 2026-12-24: the map beside every row became theme lines above the list. [`DESIGN.md`](../../DESIGN.md) records the current look. Product facts: [`PRODUCT.md`](../../PRODUCT.md).

Replaces the look and layout in [`pack-site-design.md`](pack-site-design.md) and the "Page" section of [`pack-site.md`](pack-site.md). Their data, privacy, escaping and determinism rules stay.

Sketches, with real pack data (static first screens, not the build):

- [Desktop](../design/pack-site-metro-desktop.html), 1440×900
- [Phone](../design/pack-site-metro-phone.html), 390×844
- [Front page](../design/pack-site-metro-front-page.html), 1440×900

## Job

People who already play a pack look up what is in it, or find one mod and open its page. Everything comes from generated data; `site.json` stays optional.

## What is wrong now

- Categories, the best answer to "what is in this pack?", are hidden behind a button.
- A panel for 517 config files comes before the first mod.
- On desktop the left column is empty below the facts, for the whole length of the list.
- Every pack opens with the same filler tagline, because no pack has a `site.json`.

## Idea

Every category is a coloured line. Every mod is a stop. A mod in several categories is an interchange.

This shows something true about the data: 200 of LunarShore's 366 mods have two or three Modrinth categories. Sorting each mod into one section was tested and dropped, because it put 3D Skin Layers under world generation.

The map only lends colour, type and this one drawing. Search, tabs, links and the list stay ordinary web controls.

## Pack page

Desktop, top to bottom:

1. **Header:** link to all packs, pack name, one line of facts (version, Minecraft, loader), and search at the right. Tagline, description and links appear only when `site.json` has them. The generated tagline goes, because the facts line says the same.
2. **Tabs:** Mods, Resource packs, Shaders, Data packs, Worlds, Config files, each with a count. Empty ones are left out.
3. **Line names:** slanted above the lines, each a button with its count. They stay visible while the list scrolls, together with search.
4. **List, A to Z:** the drawing, then icon, name, one-line description, side and links. About 12 rows fit on the first screen.

Lines:

- The 13 most common categories get a line, then "Other" collects the rest. With 14 or fewer categories, each gets its own.
- Colours are fixed per category, so Technology is red in every pack.
- Mods without Modrinth categories (39 projects in LunarShore) have no stop. They show in the full list and in search.
- Only the Mods tab has the drawing. The few shaders and resource packs are a plain list.

Below 1180 px, where the lines do not fit:

- One line runs beside the list instead of 14. It takes the colour of the chosen category, or white for all mods.
- Each mod names its categories, with a coloured dot.
- Two standard selects, beside or below search, choose the category and the side.

### Behaviour

| Action | Result |
|---|---|
| Choose a line | Only its stops stay. The line thickens and the others dim. Choosing it again shows all mods |
| Search | Matches name and description, in all tabs. Tab and line counts update. Exact names and whole words come first |
| Choose a side | Combines with search and line |
| No match | "No mods match 'xyz'", with buttons to clear the search and the filters |
| Open a filtered link | Search, tab, line and side are in the URL hash, so a result can be shared |

One main movement: a chosen line runs down the list and thickens. With reduced motion it is instant.

### Config files tab

The full path list and any `site.json` highlights move here, unchanged in content. File contents are never shown.

## Front page

`site/index.html` uses the same drawing with packs as lines and mods as stops, so it answers "which pack has this mod?". LunarShore, NeoFrontier and Neomized Horizons hold 455 different projects, and 83 are in two or more packs.

- One coloured block per pack, with name, version, Minecraft, loader and number of projects. It links to the pack page.
- Below it, search and the A to Z list over all packs, with the pack names in text on each row.
- Projects are matched between packs by Modrinth ID, then by CurseForge slug, never by name.
- `just site-index` also rewrites the page of every listed pack, so that links work both ways. `just site <slug>` links back only if the front page exists.

## Look

- **Ground:** deep blue `#0a1a4a`, white text, `#c9d4f5` for secondary text. The light theme is a printed map: white ground, blue text, darker line colours.
- **Labels on a line colour** use dark ink `#0a0f24`. White on the red line reaches only 3.55:1, dark ink 5.35:1.
- **Type:** Cabin, one variable font file, committed with its licence. Confirm the licence when adding it.
- **Shapes:** round stops, round icons, pill-shaped controls. No shadows, gradients or small capital labels.

Line colours. Each reaches at least 4.5:1 on its ground.

| Category | Dark | Light | Category | Dark | Light |
|---|---|---|---|---|---|
| Utility | `#8fa3c8` | `#51658f` | Optimization | `#3d9bff` | `#0b62c4` |
| Decoration | `#ff5fa2` | `#c21f6a` | Transportation | `#ff9f1c` | `#a35400` |
| Technology | `#ff3b30` | `#c9200f` | Equipment | `#e8505b` | `#a32440` |
| Library | `#b9c2d3` | `#5d687d` | Storage | `#d6a35c` | `#7d5a1c` |
| Adventure | `#38c172` | `#0f7a3d` | Management | `#7f8ea8` | `#46556f` |
| Game mechanics | `#a78bfa` | `#6a42d6` | Mobs | `#b5d334` | `#5a6e00` |
| Worldgen | `#19c3c9` | `#0b7479` | Food | `#ff7ab8` | `#b0307a` |

The other categories and the pack colours are in `scripts/packtools/site_pages.py`. A test checks the contrast of each colour.

## Accessibility

- The drawing is decoration for screen readers. Each row also carries its categories as text.
- Line names are real buttons with a pressed state. A stop is read from its position under a named line, not from colour alone.
- Without JavaScript the page shows every section in full and hides the controls.
- Slanted names are 24 px apart, and work by keyboard from left to right.

## Build steps

Each step leaves `just lint` passing and `just site` working.

1. **Data** (`site.py`): line selection, fixed colours, "Other", and category text per project. Unit tests first.
2. **Template** (`templates/site/`): split into `page.html`, `site.css` and `site.js`, still written into one HTML file. Only the font is a separate file, copied next to each page, so a page folder still opens offline.
3. **Pack page:** header, tabs, list and drawing. Draw the stops per row, so hiding rows never breaks a line.
4. **Behaviour:** search, lines, side, URL hash, empty state and phone sheet.
5. **Front page:** new command `just site-index`, sharing the row and line code. It includes every pack except those with `"listed": false` in `site.json`.
6. **Tests:** update the markup checks in `tests/test_site.py` for categories, config panel and tagline. Add tests for line selection, "Other", mods without categories, matching between packs and unlisted packs. Keep the escaping, privacy and identical-output tests.
7. **Check by eye:** all four packs at 1440, 1000 and 390 px, in both themes, without JavaScript, by keyboard, and with an empty search.
8. **Documents:** mark the old design plan and concept as replaced, update `README.md`, and record the final look in `DESIGN.md`.

## Done when

- A mod can be found by typing, with the first match visible without scrolling, on a phone and on a desktop.
- The page looks finished for `trial-a` (3 projects) and LunarShore (373 in the lock file, 372 shown).
- LunarShore's HTML is no larger than today (about 418 KB).
- Repeated runs give identical files.

## Not in this work

Publishing, per-pack themes, screenshots, download counts, CurseForge descriptions, and local copies of the mod icons, which stay on Modrinth's servers.

## Assumptions, accepted on 2026-12-23

1. `trial-a` is left off the front page with `"listed": false`.
2. The front page is a separate command. `just site <slug>` does not refresh it.
3. Both themes stay, following the reader's system setting.
4. The front page is titled "Modpacks", because the collection has no public name.
