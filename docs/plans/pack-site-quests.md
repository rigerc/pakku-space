# Plan: show Ember's Questing quests on the pack pages

Status: built on 2026-12-24. Extends [`pack-site-redesign.md`](pack-site-redesign.md) and [`pack-site-dependencies.md`](pack-site-dependencies.md); everything not named here stays as it is.

## Goal

On a pack page, a player can read the pack's quests, chapter by chapter: what to do, what it gives, and what comes before it. The data comes from the pack's own quest files.

## What the data gives

Measured on 2026-12-24 in `packs/lunarshore/config/embersquesting`. No other pack has quests.

| | LunarShore |
|---|---|
| Chapters | 4: Create, Taking Flight, Oritech, Refined Storage |
| Quests | 127, of which 51 are optional |
| Tasks | 137: 74 advancements, 54 items, 9 item tags |
| Rewards | 401: 274 items, 127 experience |
| Links to an earlier quest | 138, all within one chapter and all of the "all of these" kind |
| Hidden quests, colour codes, markup | none |

What follows from this:

- **The files hold IDs, not names.** A name made from the ID is wrong for 38 of 178 items: `create:belt_connector` is "Mechanical Belt" and `oritech:augment_application_block` is "Cybernetic Augmentation Center".
- **More than half of the tasks are advancements.** Their ID says little to a player. The mod's own description does: "Obtain a Blaze Burner".
- **Descriptions are the content.** They have up to 254 characters, so they are shown in full and not cut to one line like mod descriptions.
- **The format allows far more than this pack uses**: over 30 task types, about 25 reward types, hidden quests, several books. The page has to stay correct when a pack uses them.

## Idea

A **Quests** tab, directly after Mods. Each chapter is a line on the map and each quest is a stop on it, in the order of play. Choosing a chapter works like choosing a category does now.

A tab rather than a page of its own, because one search then finds both a mod and its quests.

### On each row

| Part | Example |
|---|---|
| Title | Real Alloys |
| Description | in full |
| Task | Create Brass Ingots by alloying Copper and Zinc Ingots in your Blaze-heated Mechanical Mixer |
| Rewards | 450 XP, 32 × Zinc Ingot, 32 × Copper Ingot |
| After | Sentient Fireplace, as a link to that quest |
| At the right | "Optional" for side quests |

### Rules

| Question | Rule |
|---|---|
| When does the tab appear? | When the pack exports Ember's Questing, and its exported `config` folder has at least one quest to show |
| Which files are read? | `books/<book>/chapters/<chapter>/`, `book.json`, `reward_tables/`, and the older `chapters/` folder for the main book |
| Which order? | Books and chapters by `order`, then by ID. In a chapter, a quest never comes before one it depends on; otherwise by `x`, then `y`, then ID |
| What about hidden quests? | Left out: every quest or chapter with a visibility other than the default, or with an `invisible_until_…`, `show_flag` or `hide_text_until_complete` field, also when a book or chapter sets it as a default. The command prints how many. Links to them are left out too |
| Which links are named? | "After A and B", "After A or B", "After 2 of A, B, C", and "Not together with X" for exclusive quests |
| What about other task and reward types? | The common ones get their own wording. Any other shows its `title`, or else its type in plain words, and the command prints a note |
| What is never published? | Commands, answers to `answer` tasks, item components, the contents of reward tables with `hide_contents`, file paths, and any field that is not listed here |
| What about markup? | Colour codes and tags are removed and the text is kept. Images and other blocks are left out |
| What if a file is broken? | `just site` stops and names the file |

## Names

Item names and advancement descriptions are in the mods' jars, and those are not in Git. If the page read the jars, the result would depend on the machine. That is the reason why the Dependencies plan rejected it.

So the names go into a small file in the pack, `packs/<slug>/site-names.json`, which is committed:

- `just site <slug> --refresh-names` reads the English names from the jars in `packs/<slug>/mods/` and from the Minecraft server jar in `.run/`. It writes only the names that the quests use, about 250 for LunarShore, in a fixed order.
- A normal `just site` reads only this file. If a name is missing, it uses the ID in plain words, and prints which names are missing.
- A missing jar is an error that says which command to run: `just check <slug>` for mods, `just test <slug> --only server` for Minecraft.

Tried by hand: LunarShore's jars hold a name for all 128 modded items and all 74 advancements, some in jars inside other jars.

Tags such as `refinedstorage:autocrafters` have no reliable name, so they become "Any of: autocrafters".

## Behaviour

- Search also covers quest titles, descriptions and tasks. Rewards are left out, or "iron" would find half the book.
- On the Quests tab, the line names and the first select show chapters. The Categories/Dependencies switch and the side select are hidden. Moving between Mods and Quests clears the chosen line.
- Each quest has an address, `#quest/create/brass`. It opens the tab, clears filters that hide the quest, and moves the focus there. "After" links use it, so they also work without JavaScript.
- **Phone:** one line beside the list in the chapter's colour, as for mods.
- **More than 14 chapters:** the first 13 get a line, and the rest share one called Other chapters.
- **Screen readers:** chapters are headings, and the task, rewards and "After" are labelled text.

Chapters have no fixed colour, so they take `NEED_COLORS` in order, the same exception to the Fixed Line Rule as the Dependencies view.

## Build steps

Each step leaves `just lint` and the tests passing.

1. **Data:** new `scripts/packtools/site_quests.py` with `Chapter`, `Quest`, `Task` and `Reward`, and a `load_chapters(pack)`. It reads a fixed list of fields. `site.py` only adds `chapters` to `Page` and calls it. A separate module because `site.py` already has 459 lines. Tests: order, short and full quest IDs, all link kinds, circles, hidden quests and defaults, unknown types, broken JSON, two books, no Ember's Questing.
2. **Names:** `site-names.json` and `--refresh-names` for `site` and `site-index`. Tests with small made-up jars: item, block, jar in a jar, missing name, identical output on a second run.
3. **Page** (`site_pages.py`, `site.css`): the tab, `chapter_lines()` returning the existing `LineMap`, chapter headings and rows. Tests: escaping, never-published fields, unchanged output for a pack without quests.
4. **Behaviour** (`site.js`): this is the riskiest step. The script assumes that one tab has a map (`mapped`) and that a chosen line belongs to it. Give each tab its own lines first, without changing what the page does, and add quests after that.
5. **LunarShore:** create its `site-names.json`, then run `just check lunarshore` and `just site-index`.
6. **Check in a browser:** 1440, 1000 and 390 px, both themes, keyboard, no JavaScript, high contrast. Mods, Dependencies and shared links must work as before.
7. **Documents:** `README.md`, `DESIGN.md`, this plan's status, and `PRODUCT.md`, which now says "Never publish config file contents" and that no gameplay descriptions exist. Quest text becomes the one named exception.

### What changed while building

- Quest files are no longer listed under Config files, because the name of a file can give a hidden quest away.
- Book macros and item tags in descriptions are replaced by their text.
- The wording of tasks follows the game's own quest book, such as "Gather 16 × Andesite Alloy".
- An "any of" or "2 of" link is left out as a whole if one of its quests is hidden. A shorter list would be wrong.
- The fields were checked against the installed version, 1.12.0.

## Done when

- The Quests tab shows LunarShore's 4 chapters and 127 quests, and every item and advancement has the name that the game shows.
- One search finds both: "create" has matches in Mods and in Quests. "brass" is only in quests, and the Mods tab then points there.
- A quest marked `always_hidden` appears nowhere in the HTML, also not as a link.
- LunarShore's page stays under 560 KB, or 85 KB compressed. It is 459 KB now, 66 KB compressed. Quests add an estimated 82 KB, 15 KB compressed. The old limit of 480 KB cannot hold.
- Repeated runs give identical files, also on a computer without the jars.

## Not in this work

- **Boundless quests.** No pack has any.
- **The branching tree from the game.** It could be drawn: turned on its side, it fits the width of the map, and only 2 of the 138 links would run through an unrelated stop. But it needs a second kind of drawing that breaks in a search. Worth a separate plan if the list proves too plain.
- Item pictures, links from a quest to its mod, quest counts on the front page, player progress, and languages other than English.

## Assumptions, accepted on 2026-12-24

1. Rewards may be public. Players see them in the game before they start a quest.
2. Hidden quests stay off the page, instead of appearing as "?".
3. Mods stays the first tab.
4. Short advancement descriptions written by mod authors may be shown, as the Modrinth descriptions already are.

## Sources

- Quest format: [quests](https://tysontheember.dev/embers-questing/data/quests/), [links](https://tysontheember.dev/embers-questing/data/quests/dependencies/), [chapters](https://tysontheember.dev/embers-questing/data/chapters/), [books](https://tysontheember.dev/embers-questing/data/books/), [tasks](https://tysontheember.dev/embers-questing/data/tasks/) and [rewards](https://tysontheember.dev/embers-questing/data/rewards/), read on 2026-12-24. The site names 1.9.0 as the current version, and the pack has 1.12.0.
- Counts, names and sizes: measured in this repository.
