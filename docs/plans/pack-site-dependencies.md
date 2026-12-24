# Plan: group mods by what they need

Status: built on 2026-12-24, except step 7, which waits for approval. Extends [`pack-site-redesign.md`](pack-site-redesign.md); everything not named here stays as it is.

## Goal

On a pack page, a player can see which mods belong together because they run on the same mod: every Create addon, everything that uses Sable, and what a library is there for.

## What the data gives

Measured on 2026-12-24 in the lock files, exported projects only.

| | LunarShore | NeoFrontier | Neomized Horizons |
|---|---|---|---|
| Mods | 364 | 104 | 79 |
| Dependency links between projects | 279 | 62 | 37 |
| Mods or libraries that 3 or more others need | 30 | 7 | 3 |
| Mods in a group, with the rules below | 148 (41%) | 43 (41%) | 13 (16%) |

What follows from this:

- **Grouping cannot replace the A to Z list.** More than half of the mods in every pack belong to no group. It is a second view.
- **`required_dependencies` is the source, not `pakku_links`.** Pakku's own links hold only 98 of LunarShore's 279.
- **A single parent per mod loses information.** In LunarShore 62 mods need two or more others directly. The map can show that as an interchange.
- **Some authors forget to declare a dependency.** Create Deco does not list Create on either platform. See "Missing links".

## Idea

The map gets a second set of lines. A switch above it chooses between **Categories** (as now, and the default) and **Dependencies**. In the Dependencies view, each line is a mod that others need, and every mod that cannot run without it is a stop.

In that view the list is also sorted into groups, so the stops on a line stand together:

1. **Create**, 53 rows, starting with Create itself
2. **Create Aeronautics**, 20 rows, whose stops also sit on the Create and Sable lines
3. The other lines, then **Everything else**, A to Z

Each mod appears once. The stops show its other lines.

### Rules

| Question | Rule |
|---|---|
| What does a mod need? | Its `required_dependencies` on either platform plus its `pakku_links`, where the target is in the pack. Indirect needs count: an addon of an addon of Create needs Create |
| Which mods get a line? | Those that at least 3 others need, at most 14. Real mods come before mods with Modrinth's `library` category, so Farmer's Delight gets a line before a config library does. No "Other" line |
| Which group is a mod listed in? | The nearest line, preferring real mods over libraries. If two are equally near, the one that more mods need. LunarShore has 4 such ties |
| Which order do groups have? | Most needed first, the same as the lines from left to right |
| What if links form a circle? | Each mod counts once and never needs itself. The lock files have no circle today, but one LunarShore pair declares one inside its jars |
| What if no mod qualifies? | The switch is left out, as in `trial-a` |

A dependency that is not in the pack is never shown. Most of these are Fabric API or an equivalent under another project ID, so "missing" would often be false.

### On each row

In the Dependencies view, one line of text takes the place of the description, so rows keep their height:

- **Needs** Create, Sable: direct needs only. Each name is a link that shows that mod's group.
- **Needed by 39 mods**: shows those mods, also those that need it through another mod.

Both work for every mod in the pack, also for one without a line, such as Athena. The list then shows a heading, "Built on Athena", with a button to go back.

Each group has such a heading. If some mods on a line are listed under a nearer one, the heading has a button for all of them: "Built on Create 53", "Show all 77". Counts on lines and headings include the mod itself.

### Behaviour

- Search, side, tabs and choosing a line work the same in both views. Search results keep today's best-match order, without group headings.
- The address stores the view (`view=needs`), so a link to "everything that needs Create" can be shared. Links made before this change keep working.
- **Phone:** the switch sits above the two selects, and the first select lists the mods that others need. Group headings divide the list.
- **Without JavaScript:** the page shows the Categories view as now, plus each mod's needs as text.
- **Screen readers:** groups are real headings, and needs are text on the row. The drawing stays hidden.

### Look

Line colours follow position, taken from the existing tested set, because mods have no fixed colour. `DESIGN.md` gets that exception to the Fixed Line Rule, which stays for categories.

## Missing links

LunarShore's jars declare 41 links that the lock file lacks. They would move 15 mods, mostly into the Create group, and none in the other two packs.

The page should not read the jars. Only 314 of LunarShore's 370 projects had one in `build/`, so the result would depend on the machine.

Instead, record the missing links in the pack with Pakku's own command. Tried on a copy: it adds only the link, and the link was still there after an update that found nothing newer. **Not tested:** whether it survives an update to a newer version.

```
bin/pakku lunarshore link create create-deco    # Create Deco needs Create
```

The needed mod comes first, which is the reverse of what `--help` suggests. This changes `pakku-lock.json`, so it is a separate step that needs your approval, with `just check lunarshore` afterwards.

## Build steps

Each step leaves `just lint` passing.

1. **Data** (`site.py`): add each project's direct needs to `ProjectEntry`, as positions or public slugs, never Pakku IDs. Tests: both platforms, `pakku_links`, unexported and absent targets, circles.
2. **Lines and groups** (`site_pages.py`): `need_lines()` and the placement rule, returning the existing `LineMap`. Tests: the 3-mod threshold, mods before libraries, nearest line, ties, identical output.
3. **Page:** the switch, needs text and group headings. The script draws the second set of stops from the row's data, so the HTML does not carry two drawings.
4. **Behaviour:** view, group order, "Needs X" for mods without a line, address.
5. **Check in a browser:** three listed packs at 1440, 1000 and 390 px, both themes, keyboard, no JavaScript, high contrast.
6. **Documents:** `DESIGN.md`, `PRODUCT.md`, this plan's status.
7. **With approval:** add LunarShore's missing links.

## Done when

- Choosing Create in LunarShore shows Create first, then all 76 mods that need it.
- Any library's row tells in one click which mods need it.
- The Categories view looks and works as before.
- LunarShore's page stays under 480 KB. It is 415 KB now, 59 KB compressed. The old limit of 418 KB cannot hold; the new text is estimated at 40 KB.
- Repeated runs give identical files.

## Not in this work

Optional dependencies, version ranges, warnings about missing dependencies, a node graph, groups on the front page, and hand-made groups such as "Magic" in `site.json`.

## Assumptions to confirm

1. "Grouping" means the public pack pages, not folders or order inside the pack itself.
2. Categories stays the default view.
3. Libraries may have lines. Without them Sable would have none, and Neomized Horizons no groups at all.
