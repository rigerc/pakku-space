---
name: Pack pages
description: Public pages that show what a modpack is about, as bright metro lines over a mesh of its own colours
colors:
  night: "#0a1a4a"
  ground-dark: "#0a1a4a"
  ground-light: "#ffffff"
  ink-dark: "#ffffff"
  ink-light: "#0a1a4a"
  soft-dark: "#c9d4f5"
  soft-light: "#41507f"
  tab-quiet: "#dfe6fa"
  rule-dark: "#27407f"
  rule-light: "#d3dcf3"
  hover-dark: "#14286a"
  hover-light: "#eef2fd"
  field-dark: "#ffffff"
  field-light: "#e6ecfb"
  field-ink: "#0a1a4a"
  on-line-dark: "#0a0f24"
  on-line-light: "#ffffff"
  shadow: "#040a22"
  technology-dark: "#ff3b30"
  technology-light: "#c9200f"
typography:
  display:
    fontFamily: "Cabin, Gill Sans, Trebuchet MS, sans-serif"
    fontSize: "clamp(3rem, 8vw, 6rem)"
    fontWeight: 700
    lineHeight: 0.95
    letterSpacing: "-0.035em"
  summary:
    fontFamily: "Cabin, Gill Sans, Trebuchet MS, sans-serif"
    fontSize: "clamp(1.125rem, 1.7vw, 1.375rem)"
    fontWeight: 600
    lineHeight: 1.3
  heading:
    fontFamily: "Cabin, Gill Sans, Trebuchet MS, sans-serif"
    fontSize: "1.5rem"
    fontWeight: 700
    lineHeight: 1.1
  title:
    fontFamily: "Cabin, Gill Sans, Trebuchet MS, sans-serif"
    fontSize: "1.125rem"
    fontWeight: 700
    lineHeight: 1.2
  body:
    fontFamily: "Cabin, Gill Sans, Trebuchet MS, sans-serif"
    fontSize: "1rem"
    fontWeight: 500
    lineHeight: 1.3
  description:
    fontFamily: "Cabin, Gill Sans, Trebuchet MS, sans-serif"
    fontSize: "0.96875rem"
    fontWeight: 500
    lineHeight: 1.3
  small:
    fontFamily: "Cabin, Gill Sans, Trebuchet MS, sans-serif"
    fontSize: "0.9375rem"
    fontWeight: 600
    lineHeight: 1.15
  path:
    fontFamily: "ui-monospace, Cascadia Mono, Menlo, Consolas, monospace"
    fontSize: "0.875rem"
    lineHeight: 1.7
rounded:
  stop-target: "14px"
  pill: "20px"
  field: "24px"
  sheet: "28px"
  bar: "32px"
  stop: "50%"
spacing:
  gutter-narrow: "16px"
  gutter: "32px"
  line-gap: "12px"
components:
  search:
    backgroundColor: "{colors.field-dark}"
    textColor: "{colors.field-ink}"
    rounded: "{rounded.field}"
    height: "48px"
    padding: "0 20px"
  line-pill:
    backgroundColor: "{colors.technology-dark}"
    textColor: "{colors.on-line-dark}"
    rounded: "{rounded.pill}"
    height: "40px"
    padding: "0 18px"
  stop:
    size: "60px"
    rounded: "{rounded.stop}"
  glass-bar:
    textColor: "{colors.ink-dark}"
    rounded: "{rounded.bar}"
    height: "64px"
    padding: "8px 20px 8px 8px"
---

# Design System: Pack pages

## Overview

**Creative North Star: "The Metro Map at Night"**

A pack is its lines. Each of its themes runs across the page as a bright line, and the mods that define the theme are the stops. The lines stand on midnight blue, lit by a mesh of the pack's own theme colours. Below them, the full list is a calm sheet in the reader's own theme.

On the front page the packs are the lines. Search, tabs, selects and links stay ordinary web controls.

**Key Characteristics:**

- A dark opening in both themes, with the mesh, bright lines and big type.
- A frosted bar with search and tabs that everything passes under.
- Icons of mods that players know, before any list.
- Dense, quiet rows of about 66px, or 35px when compact.

## Colors

Two tones carry the page, and the line colours carry the meaning.

### Primary

- **Midnight** (#0a1a4a): the ground of the opening, the ground of the list in the dark theme, and the ink in the light theme.
- **White** (#ffffff): the reverse.

### Secondary

- **Line colours**: one fixed pair per Modrinth category. The bright one belongs on Midnight, the deep one on white and in the mesh. They live in `CATEGORY_COLORS` in `scripts/packtools/site_pages.py`; packs use `PACK_COLORS`.

### Neutral

- **Soft ink** (#c9d4f5 dark, #41507f light): descriptions and other secondary text in the list.
- **Rule** (#27407f dark, #d3dcf3 light): lines between rows and the ground behind icons.
- **Field** (#ffffff dark, #e6ecfb light): search and selects, with Midnight text in both themes.

### Named Rules

**The Fixed Line Rule.** A category has the same colour in every pack. A category without a colour of its own uses the colour of Other. Quest chapters have no fixed colour, so they take `NEED_COLORS` in order.

**The Line Means Something Rule.** Line colours appear only where they identify a category, a quest chapter or a pack. The mesh follows the same rule: it mixes the colours of the page's first five lines and no others. Tabs, focus rings and buttons use the ink colour.

**The Contrast Rule.** Every line colour reaches 4.5:1 on its ground, and so does text on it. On a bright line that text is dark (#0a0f24), never white. The mesh uses the deep colours only, because white reaches 4.5:1 on each of them and so on every mix. A test checks the colours.

## Typography

**Display and Body Font:** Cabin (Gill Sans, Trebuchet MS), variable, 400 to 700, shipped as `cabin.woff2` next to each page.
**Path Font:** the system monospace, only for file paths.

### Hierarchy

- **Display** (700, clamp(3rem, 8vw, 6rem), 0.95, -0.035em): the pack name.
- **Summary** (600, clamp(1.125rem, 1.7vw, 1.375rem)): the one generated sentence below it.
- **Heading** (700, 1.5rem): letters, groups and the chosen line.
- **Title** (700, 1.125rem, 1.2): project names and line pills.
- **Body** (500, 1rem, 1.3): facts, links and controls. Chosen or pressed text is 600 to 700.
- **Description** (500, 0.96875rem, 1.3): one line on wide screens, up to two lines below 1180px.
- **Small** (600, 0.9375rem, 1.15): names of stops, categories and sides.
- **Path** (0.875rem, 1.7): config file paths.

Counts use weight 400 and tabular figures beside a heavier label.

## Layout

From top to bottom: name, summary and facts; the glass bar; the lines; the sheet with the filters, the letters and the list.

- **1180px and wider:** a row is icon, name with description, categories, side and links in columns. A line is its pill and nine equal columns, for eight stops and the count of the rest.
- **1000px to 1180px:** search and tabs share one row, and a line may scroll sideways.
- **640px to 1000px:** tabs below the search, pills above their lines, categories below the description.
- **Below 640px:** the same, with side and links below the text and a 16px gutter. The filters scroll sideways in one row.
- The lines introduce the pack, so they make way as soon as someone searches, filters or opens another tab. Clearing the search brings them back.
- The bar and the letters stay in view while the list scrolls. Their height is `--zone`, and everything that scrolls to a row stops short of it.
- Rows out of view are skipped by the browser (`content-visibility`). Their estimated heights in `site.css` must follow the real ones, or the letters jump to the wrong place.

## Elevation & Depth

Depth has three layers: the mesh at the back, lines and stops on it, and the glass bar above everything.

- **Mesh:** five blurred ellipses (40px blur) that fade out before the lines need the plain ground. It does not move.
- **Glass:** `blur(22px) saturate(1.7)` over Midnight at 50%, or 78% once it covers the list, so that white text stays readable on a white sheet. A 1px inner edge at 22% white. Readers who ask for less transparency get a solid bar.
- **Shadows:** only under the bar and the stops, dark blue, offset downwards and soft. Never coloured.

The list is flat.

## Shapes

Round stops and icons, pill-shaped controls, and a sheet with 28px corners at the top. Lines are 10px thick and run off the right edge. A gap of 4px in the ground colour cuts the line around each stop.

## Components

### Line (signature)

A pill with the category and its count, then up to eight stops, then the number of other mods. The pill and that number both filter the list. At most seven themes with three mods or more get a line. Utility, library, management and optimization are not themes, because every pack has them.

`scripts/packtools/site_themes.py` picks the stops. It leaves out mods that only the client needs, libraries, management and optimization mods. First come mods that at least three others need, then the rest by Modrinth downloads, with utilities last and no more than two of one series ahead of the others. Downloads only set the order and are never shown.

The pointer or the keyboard focus on a line throws its colour on the ground behind it.

### Stop

A 60px disc: the icon, then a 5px ring with an equal part for every line the mod is on. On the front page those lines are packs. The name below it leaves out what authors add after a dash or a bracket. It links to the mod's page.

**Hover or focus:** the disc grows, the same mod lights up on its other lines, and lines without it fade to 42%. This waits 90ms, so that crossing the lines does not flicker.

### Quest line

The last line, if the pack has quests. Its stops are the chapters in the order of play, with the number of quests in each, and it runs through their colours. A stop opens its chapter.

### Chosen line

A chosen line goes on at the top of the list: its pill, the line, and a button that shows everything again. Where the browser can, the pill moves there from the map (0.5s, ease-out), and the line runs out from it (0.8s). This is the one authored movement. Reduced motion turns it off.

### Pack line

On the front page the pill leads to the pack. Beside it stand what the pack holds, its tagline or else its three most common themes, and the versions.

### Glass bar

Search and tabs. On the front page it holds only the search and is as wide as that.

### Rows

The name leads to the first platform's page. A click elsewhere on a row whose text is cut off opens the row in full. Categories are written out with a dot in their colour.

Platform links are quiet: soft ink with an underline in the rule colour, and ink on hover or focus. On the front page the links are the answer, so they keep the ink colour. A side is only shown when it is Client or Server; the first letter heading says "No mark: needed on both", and screen readers hear "Both" on every such row.

### Letters

A list of 40 projects or more has a heading per letter. What sorts before A is under #, and what sorts after Z under Other. The strip below the search jumps to a letter and fills the current one; letters without results are disabled. The headings stand only in a list from A to Z: not in a search, and not in the Dependencies view. In a search the strip stays, disabled, so that the search field does not move.

### View switch

An outlined pill with two choices, Categories and Dependencies. **Chosen:** filled with the ink colour. It appears only if at least one mod is needed by three others.

### Dependencies view

Rows say what a mod needs in place of its description and categories, as links to that mod's group. Group headings start with "Built on" and give the number of mods that need it. If some of them are listed under a nearer mod, the heading says how many and has an outlined button that shows all.

### Quests tab

Quests are in the order of play. Rows have no icon, side or platform links, and nothing is cut short unless the list is compact. Below the description, Task, Rewards and After are a two-column list with labels in soft ink. "Optional" follows the title in soft ink. Chapter headings are pills in the chapter's colour and disappear in a search, where the best match comes first.

### Config files

Paths run in columns of at least 17rem. A folder with three files or more has a heading, and its files are listed below it without the folder's name. Other files come first, with their whole path.

### Tabs

Plain text buttons with counts. **Hover:** a 2px underline. **Chosen:** a 4px underline in the ink colour.

### Search and selects

Pills in the field colour, 48px for the search and 44px for the selects. The first select holds every category, also those without a line.

Projects are found by name only, so that no result means that the pack does not have it. Case, accents, punctuation and spaces do not matter. Quests are also found by their description and tasks, and last by their rewards. Exact names come first, also short ones in brackets such as "(JEI)". If another tab has results too, a button below the list says so. Enter and Down go from the search to the first result.

The side filter gives what one side needs: Client and Server both include the projects needed on both.

The address holds the search and the filters. Back undoes a choice, but not each letter typed. Each list remembers its chosen line while another tab is open.

### Compact switch

An outlined pill with a checkbox, beside the view switch, because both change how the list looks. It is a checkbox so that it cannot be taken for a field or a filter. The browser remembers the choice for all pages; the address does not carry it. The first row in view stays in place when it changes.

Compact rows take one line: a 24px icon in its usual column, the name, and the description beside it where at least 520px is free, or else no description. Below 640px a mod is its name and side, and an opened row has the platform links; on the front page the links stay. Categories are left to the select. In the Dependencies view the needs stay complete. A quest shows its title, and its description where there is room. The title is a button that opens the task, rewards and the rest; a link to a quest opens it too.

### Empty state

One bold sentence that names the search and the filter. The outlined buttons below it offer the same search without the filters first, then the tabs that have results, then clearing the search.

### Focus

A 3px ring in the ink colour with a 2px gap; white in the opening.

## Do's and Don'ts

### Do:

- **Do** give a new Modrinth category a deep and a bright colour that pass the contrast test.
- **Do** keep every row readable without its colours.
- **Do** build the mesh from the page's own lines.
- **Do** say "Unnamed mod" when a platform gives no name. Never show an ID.

### Don't:

- **Don't** use a line colour for buttons, tabs or decoration.
- **Don't** put gradients, blur or shadows in the list. They belong to the opening and the bar.
- **Don't** use the bright line colours in the mesh: white text would fail on them.
- **Don't** show download counts. They only put mods in order.
- **Don't** sort a mod into a single category; most belong to several.
- **Don't** add map ornaments such as keys, compasses or trains, or small capital labels above headings.
