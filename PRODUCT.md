# Product

<!-- impeccable:product-schema 1 -->

Covers the public pages that `just site` generates. The packs and command-line tools have no visual surface of their own.

## Platform

web

## Users

- Primary: people sent a link to a pack who want to know what kind of pack it is.
- Equally served: people who already play a pack and want to find one mod and open its page.

## Product Purpose

`just site <slug>` turns a Pakku pack into a static page that shows what the pack is about and lists what it contains. Success: a visitor can say what kind of pack it is after one screen, and a player finds a mod, or learns that the pack does not have it, in seconds, and reaches its Modrinth or CurseForge page.

## Positioning

The page is generated from the pack's own lock file, so it lists exactly what the pack exports. It is not a hand-kept mod list.

## Operating Context

- A push to `main` builds the pages and publishes them on GitHub Pages, for anyone to read. The maintainer can build them locally first.
- Readers open the page in a browser, on a desktop or a phone.
- Packs live in `packs/<slug>/` and are independent of each other.

## Capabilities and Constraints

- Pages must look finished from generated data alone. `site.json` (tagline, description, links, configs) is optional, and few packs have one.
- Data per project: name, type, side, platform links, and from Modrinth a one-line description, icon and categories. Projects without Modrinth metadata have none of those three. The lock file also says which projects a mod cannot run without, as far as its author declared it.
- Pack sizes on 2026-12-23: 3, 81, 104 and 373 projects.
- No screenshots and no pack artwork exist. The only descriptions of gameplay are the quests of packs with Ember's Questing.
- Quests are the one kind of config file whose contents are published: title, description, tasks, rewards, whether it is optional, and what comes before it. Hidden quests, commands, answers and the contents of closed reward tables are never published, and neither are the paths of quest files.
- Never publish other config file contents, jar names, hashes, internal IDs, licence notes, `README.md` or `NOTES.md`. Config file paths are published.
- A dependency that is not in the pack is not shown: most are met by an equivalent project, so "missing" would often be false.
- `side` says where a project is required. Label it Client or Server, never "server only", and say on the page that no label means both.
- No runtime API calls. Output has no timestamps, and repeated runs give identical bytes.
- The full list is readable without JavaScript.
- All packs share one look.
- Images and fonts may be separate files next to the page. Before 2026-12-23 the page had to be a single file.
- `just site-index` writes a front page that links to every pack's page, except packs with `"listed": false` in `site.json`.

## Evidence on Hand

- Pack data: `packs/*/pakku.json`, `packs/*/pakku-lock.json`, the Modrinth cache in `packs/*/build/site-meta.json`, the quests in `packs/*/config/embersquesting`, and the names of their items in `packs/*/site-names.json`.
- Modrinth download counts, only to put mods in order. Never show them: they are out of date the next day.
- Absent, do not invent: player counts, reviews, download links, screenshots.

## Product Principles

1. The first screen says what kind of pack it is. Search is on that screen too, and typing replaces everything else with results.
2. Generated data carries the page. Written copy only improves it.
3. Say only what the pack files prove.
4. The same page works for 3 projects and for 373.

## Accessibility & Inclusion

Keyboard operation, visible focus, readable contrast, light and dark themes, reduced motion, and meaning never carried by colour alone.
