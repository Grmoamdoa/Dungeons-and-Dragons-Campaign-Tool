# VTT Market Comparison

Snapshot date: **2026-08-31**

This report compares the current `1.2.4` source tree of D&D Campaign Presenter with **28 active or still-accessible VTT products**, plus two important discontinued or closing products. Hosted products often use continuous delivery and do not expose a conventional version number; a version is listed only where the vendor publishes one.

There is no authoritative registry of every hobby VTT. The census therefore covers products that are publicly usable, commercially offered, actively released, or still materially relevant, and separately identifies products with uncertain maintenance or announced closure. Prices are USD before tax unless noted and can change by region or billing cycle.

## Conclusion

**Foundry Virtual Tabletop is the most comprehensive VTT overall.** It has the highest combined ceiling in maps, lighting and vision, journals, sheets, rules systems, automation, media, APIs, modules, premium content, self-hosting, and player browser access. The current stable release is **14.367** and a GM licence is **$50 one time**. [Official release notes](https://foundryvtt.com/releases/) · [purchase page](https://foundryvtt.com/purchase/) · [features and systems](https://foundryvtt.com/)

The answer changes under narrower definitions:

- **Best free, automation-heavy VTT:** Fantasy Grounds `5.1.13`. The core VTT became free for hosting and play in version 5.0.0; paid books, adventures, rulesets, art, and dice remain optional. [Official patch notes](https://www.fantasygrounds.com/filelibrary/patchnotes_v4.html) · [store](https://www.fantasygrounds.com/store/)
- **Best turnkey hosted ecosystem:** Roll20. It combines hosting, LFG, marketplace content, sheets, compendia, A/V, maps, and paid scripting without server administration. [Official tier comparison](https://help.roll20.net/hc/en-us/articles/360037774633-Feature-Breakdown)
- **Best official D&D integration:** D&D Beyond Maps. It is free to host and join, is integrated with D&D Beyond characters and owned content, and remains narrower than a system-agnostic full-stack VTT. [Maps](https://www.dndbeyond.com/games) · [subscriptions](https://www.dndbeyond.com/en/subscribe)
- **Best cinematic / narrative VTT:** Alchemy `1.34.0`. Its core is free and unlimited, with supporter subscriptions and paid marketplace content. [Official site and pricing](https://alchemyrpg.com/)
- **Best in-person digital-table suite:** Arkenforge. It is a $35 one-time offline toolkit with animated map building, dynamic lighting/fog, soundscapes, touch support, and a dedicated player display. [Official pricing and features](https://arkenforge.com/)
- **Best Apple-focused offline GM/VTT suite:** Encounter+. The free core includes campaigns, compendia, encounters, dice and import/export; the $10.99 US Battle Map purchase adds tokens, walls, lighting and LOS, while $3.99/month or $24.99/year Premium adds remote play and animated/weather features. [Official documentation](https://docs.encounter.plus/about/intro/) · [US App Store](https://apps.apple.com/us/app/encounter-virtual-tabletop/id1170693487)

## What the local application is today

D&D Campaign Presenter is best classified as a **local, presentation-first D&D encounter runner**, not yet a conventional multi-user VTT.

Implemented strengths:

- An authored image/audio timeline with encounter markers, playback, runtime clip overrides, skip ranges, and return to presentation after combat.
- A separate fullscreen player display intended for a second monitor on the same computer.
- Up to 12 map stages per encounter, grids, tokens, manual fog squares, difficult terrain, battle music, large or rectangular token footprints, and persistent encounter state.
- D&D-oriented initiative and turns, teams, HP and death saves, conditions and durations, concentration, reactions, opportunity attacks, AOE target selection, visibility, and a battle log.
- Fine-grained manual overrides for initiative, turn enforcement, movement, action restrictions, and combat automation.
- Portable `.dcp` packages that bundle referenced assets.

The in-app manual is the clearest inventory of these capabilities: [user_manual_content.py](./ui/user_manual_content.py:4). The runtime identifies itself as `1.2.4`: [main.py](./main.py:27).

Major completeness gaps:

- No remote or LAN player clients, synchronized multiplayer, accounts, invitations, or player permission model.
- No integrated dice roller, player character sheets, inventory/spells, text chat/whispers, journals/handouts, searchable rules compendium, or official-content importer.
- No walls, doors, token vision, line of sight, dynamic lighting, persistent explored fog, rulers, or cone/line/radius templates.
- Square-grid focus; no hex/gridless play.
- No public macro, scripting, plugin, module, or marketplace architecture.
- No map authoring, animated map/video layer, weather, layered ambience, or soundboard.
- No browser/mobile/tablet client or integrated voice/video.

The absence of network and VTT service dependencies is visible in the very small desktop-only dependency set: [requirements.txt](./requirements.txt:1).

## Head-to-head breadth matrix

Ratings describe product breadth, not ease of use. `Strong` can include vendor-supported modules or rulesets; `Limited` means the capability exists only in a narrow/manual form.

| Product | Remote players | Sheets, dice, chat | Campaign / content | LOS / lighting | Rules automation | Cinematic media | Extensions / ecosystem | Offline / in-person |
|---|---|---|---|---|---|---|---|---|
| **Foundry VTT 14.367** | Strong | Strong | Strong | Strong | Strong by system/modules | Strong | **Market-leading** | Strong self-hosted |
| **Fantasy Grounds 5.1.13** | Strong desktop clients | Strong | **Market-leading** | Strong | **Market-leading native rulesets** | Limited–moderate | Strong | Strong GM-hosted |
| **Roll20 current SaaS** | **Turnkey** | Strong | Strong | Strong on paid tiers | Strong by sheet/Mods | Moderate | Strong marketplace/API | Weak |
| **Alchemy 1.34.0** | Turnkey | Strong | Strong | Developing | Moderate | **Market-leading** | Moderate marketplace/builders | Weak |
| **Quest Portal current SaaS** | Turnkey + mobile | Strong | Strong notes/PDF/AI | Strong basics | Moderate | Strong scenes/music | Moderate marketplace | Weak |
| **D&D Beyond Maps beta** | Turnkey | Strong D&D integration | Strong D&D-only | Manual fog; no advanced LOS documented | Moderate and improving | Limited | Closed D&D ecosystem | Limited |
| **Role 0.43.6** | Turnkey | Strong custom sheets/A/V | Moderate | Light native maps; Owlbear integration | Light–moderate | Strong social/A/V | Indie marketplace | Weak |
| **Owlbear Rodeo 2.4** | Turnkey + mobile | Extension-based | Light | Strong map/fog, extensions | Extension-based | Moderate | Strong extension SDK | Weak |
| **Encounter+ current** | Premium web client | Strong GM tools | Strong | Strong paid map module | Moderate | Strong external display/weather | Game-system packages | **Strong** |
| **Arkenforge current** | No online player system | None | Moderate notes | Strong | None | **Strong** | Paid asset packs | **Market-leading** |
| **D&D Campaign Presenter 1.2.4** | **None** | **None** | Limited local packages | Manual square fog only | Moderate D&D encounter state | **Strong, unique timeline** | **None** | **Strong** |

## Direct comparison with the local application

### Where the local application is genuinely differentiated

The strongest differentiator is not “more VTT features.” It is the **linear show-control workflow**: authored images and audio play on a timeline, combat launches at a marker, and the presentation resumes after the encounter. Foundry, Alchemy, and Arkenforge all handle rich scenes or sound, but this repository's timeline-plus-encounter flow is unusually explicit and operator-oriented.

It also has a useful middle ground between no automation and rigid automation. A DM can track opportunity attacks, reactions, conditions, concentration, death saves, large footprints, and difficult terrain, then disable individual rule groups live. That is more encounter-state depth than lightweight map canvases such as Owlbear or Tableplop provide natively.

### Where direct competitors are ahead

- **Arkenforge** is ahead for in-person map creation, animated maps, dynamic lighting/LOS, soundscapes, touch/mini interaction, multi-grid support, and content packs. The local application is ahead in structured D&D combat state and the presentation timeline.
- **Encounter+** is ahead for compendia, system packages, dice, roll tables, campaign pages/handouts, square/hex/custom grids, walls/LOS/lighting, animated maps, weather, local backups, iCloud, and optional browser remote play. The local application retains the clearer authored show timeline and works on Windows as well as macOS.
- **Alchemy** is ahead for cloud multiplayer, A/V, sheets, campaign/world data, marketplace content, animated overlays, and general-system creation. The local application has more explicit DM-operated tactical state and offline ownership.
- **Fantasy Grounds** is far ahead in D&D rules automation, sheets, targeting, effects, dice, compendia, official adventures, module authoring, and multiplayer. It is the closest answer to “most automated complete rules engine.”
- **Foundry** is ahead in every general VTT platform category except the local application's specialized show-control workflow and lower operational complexity for a single-machine table.

## Current market census

### Full-stack or broad hosted/self-hosted VTTs

| Product | Current cost/status | Market position |
|---|---|---|
| [Foundry VTT](https://foundryvtt.com/) | 14.367; $50 one-time; players free | Broadest overall and most extensible |
| [Fantasy Grounds](https://www.fantasygrounds.com/) | 5.1.13; core VTT free; paid content optional | Deepest native rules automation |
| [Roll20](https://roll20.net/) | Rolling SaaS; free, Plus $5.99/mo, Pro $10.99/mo, Elite $14.99/mo | Broadest zero-admin hosted ecosystem |
| [Alchemy](https://alchemyrpg.com/) | 1.34.0; unlimited core free; supporter tiers from $8/mo | Cinematic/narrative leader |
| [Quest Portal](https://www.questportal.com/) | Rolling SaaS; core VTT free; paid AI/PDF plans | Mobile-friendly campaign workspace, maps, notes, music, AI |
| [D&D Beyond Maps](https://www.dndbeyond.com/games) | Active beta; free host/join; Master from $4.58/mo for custom uploads/homebrew | Best official D&D integration |
| [Role](https://www.playrole.com/) | 0.43.6; free or Patron $6.67/mo billed yearly | Social/A/V and no-code sheets; Owlbear integration |
| [Let's Role](https://lets-role.com/) | Free platform; optional store cosmetics/content | Browser VTT with system builder and JavaScript customization |
| [Shard Tabletop](https://www.shardtabletop.com/) | Free access plus GM subscription/content; GM tier advertised at $5.99/mo | D&D/5E-family character and content focus |
| [One More Multiverse](https://playmultiverse.com/) | Community-maintained after the original shutdown plan; one GM Verse free, expanded GM access via Patreon | Cinematic pixel-art maps/worlds, sheets, dice, chat, notes, and asset library |
| [Hedron / Tabletop Mirror](https://www.projecthedron.com/) | Active hosted platform with a free tier; current paid quotas not clearly indexed | Deep no-code rules/entities/sheets plus VTT, 3D maps, worldbuilding, publishing |
| [Tableplop](https://new.tableplop.com/) | 18.1.4 exposed by live app; free/ad-free; maintenance cadence uncertain | Simple hosted maps, sheets, chat, initiative |

### Lightweight, open-source, offline, and specialist products

| Product | Current cost/status | Market position |
|---|---|---|
| [Owlbear Rodeo](https://www.owlbear.rodeo/) | 2.4; free, $3.99/mo, or $7.99/mo tiers | Best lightweight hosted map canvas and extension ecosystem |
| [MapTool](https://www.rptools.net/toolbox/maptool/) | Stable 1.18.6; 2026 nightly builds; free/open source | Mature macro-heavy self-hosted map VTT |
| [PlanarAlly](https://www.planarally.io/) | 2026.1.2; free/open source/self-hosted | Lighting, vision, floors, notes, dice, and data ownership |
| [Cauldron VTT](https://www.cauldron-vtt.net/) | 4.1; free/open source; hosted service available | Lightweight multi-system browser VTT with lighting/LOS and combat tooling |
| [AboveVTT](https://chromewebstore.google.com/detail/abovevtt/ipcjcbhpofedihcloggaichibomadlei) | 1.58 current; free/open source browser extension | Rich D&D Beyond overlay with scenes, walls, vision, stat blocks |
| [Encounter+](https://encounter.plus/) | 5.0.7; free core; $10.99 US maps; Premium $3.99/mo or $24.99/yr | Most comprehensive Apple-first offline GM/VTT suite |
| [Arkenforge](https://arkenforge.com/) | $35 one-time, 30-day trial; optional content packs | In-person display, animated map builder, audio, touch |
| [DMHub](https://dmhubapp.com/) | Free active beta; optional support tiers | Realtime map editor, lighting/LOS, floors/pathfinding, 5E automation, Lua modules |
| [Harpy](https://harpy.gg/) | Free essentials; optional supporter tier | System-agnostic 2D/3D, Hero Forge, asynchronous play, world codex, custom rules |
| [3D Virtual Tabletop](https://www.3dvtt.com/) | Free limits or $4.99/mo | Simple cross-device 3D stand-up minis and fog |
| [Fari](https://fari.app/support) | Legacy app free/open source; current reboot is pre-release alpha | Narrative/Fate-oriented block sheets, cards, clocks, scenes, and dice |
| [MythLayer](https://mythlayer.itch.io/mythlayer) | Emerging 2026 beta; offline-first single-file build | P2P remote play, physical-mini touch frame, WebGL effects, integrated 5E combat |

### 3D VTTs and 3D-adjacent platforms

| Product | Current cost/status | Market position |
|---|---|---|
| [TaleSpire](https://talespire.com/) | Early Access; $24.99; free Guest Edition requires a purchased seat | Polished collaborative 3D terrain/minis; limited native rules/sheets |
| [The RPG Engine](https://store.steampowered.com/app/1818180/The_RPG_Engine/) | Base client free; Builder $19.99; GM Edition $39.99 | 3D world building, VFX, custom minis, multiplayer, Workshop sharing |
| [RPG Stories](https://www.rpgstories.net/) | 0.15.3 advertised in 2026; $29.99 base, demo available | 3D map creation, 7,000+ models, minis, multilevel scenes, exports |
| [SceneGrinder](https://www.scenegrinder.com/) | Browser-based 3D VTT with free/paid access | 3D scenes with character/rules tooling |

### Products not suitable as long-term winners

- **D&D Sigil:** development has ended; servers are scheduled to shut down at the end of October 2026 and created content will become inaccessible. [Official announcement](https://www.dndbeyond.com/posts/2086-closing-the-chapter-on-sigil-and-thanking-the)
- **Astral TableTop:** discontinued; it should not be included as a current purchasing recommendation.
- **One More Multiverse:** the original company shutdown was followed by a small community/maintenance continuation. It is usable, but its support and product trajectory are less durable than the major commercial platforms. [Current Patreon](https://www.patreon.com/OneMoreMultiverse/about)
- **Fari:** the legacy open-source application remains available, while the current reboot is a pre-release alpha rather than a mature hosted competitor.
- Products that are primarily play-by-post/chat services, such as Role Gate, or only map builders, character managers, video-call services, and generic 3D sandboxes were treated as adjacent rather than full VTT competitors unless they provide an actual shared play surface.

## Recommended product strategy

Trying to match Foundry feature-for-feature would mean building an entirely different product: server architecture, player clients, synchronized data, permissions, sheets, dice/chat, compendia, extensions, and a content ecosystem. That is a multi-year platform effort.

The more defensible path is to become the best **local cinematic D&D session runner**:

1. Complete and verify the `1.2.4` installers; reconcile the README's download claim with the release checklist, which still says the builds and public release are pending: [PLAN.md](./PLAN.md:13) and [RELEASE_CHECKLIST.md](./packaging/RELEASE_CHECKLIST.md:60).
2. Add walls, LOS, dynamic lighting, persistent explored fog, rulers, AOE templates, and hex support.
3. Add animated maps/video and layered soundscapes or a soundboard while retaining the timeline as the central workflow.
4. Improve external-display and touch-table operation before adding internet accounts or cloud infrastructure.
5. Add automated tests and address package safety: `.dcp` manifests currently retain original absolute asset paths, and loading extracts the archive before validation. [project_io.py](./core/project_io.py:313)

If the actual objective is instead to become a comprehensive online VTT, the first milestone should be a networked player-client and permissions architecture—not additional combat rules. Dice/chat/sheets, journals/handouts, content import, and an extension API would then follow.

## Primary sources

- [Foundry releases, pricing, hosting, D&D system, and core features](https://foundryvtt.com/)
- [Fantasy Grounds patch notes, store, and product overview](https://www.fantasygrounds.com/)
- [Roll20 feature tiers and current platform documentation](https://help.roll20.net/)
- [D&D Beyond Maps, subscriptions, changelog, and Sigil status](https://www.dndbeyond.com/)
- [Owlbear Rodeo documentation, extensions, and pricing](https://docs.owlbear.rodeo/)
- [Alchemy product and support documentation](https://alchemyrpg.com/)
- [Quest Portal features and pricing](https://www.questportal.com/)
- [Arkenforge product/pricing pages](https://arkenforge.com/)
- [Encounter+ documentation and App Store listing](https://docs.encounter.plus/)
- [PlanarAlly releases and documentation](https://www.planarally.io/)
- [MapTool / RPTools downloads](https://www.rptools.net/toolbox/download-rptools-products/)
