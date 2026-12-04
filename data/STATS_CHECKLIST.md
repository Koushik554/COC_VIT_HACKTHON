# Game stats checklist (TH5 first: the demo base `demo_04` depends on these)

Open each wiki link in a browser, compare, write the wiki value next to ours. When a row matches
(or you fixed it in `data/game_stats.json`), tick it. When a whole item is done, set its
`"verified": true` in the JSON. Then run `python -m tests.test_backend` (the demo story test
tells you if the TH5 verdict changed) and tell the leader.

Damage in our file is **damage per second**. If the wiki gives damage per shot, divide by attack speed.

## Defenses at TH5 (max level a TH5 can build)

| ✓ | Defense | Wiki | Count (ours) | DPS (ours) | HP (ours) | Range (ours) | Wiki values |
|---|---|---|---|---|---|---|---|
| ☐ | cannon | [Cannon](https://clashofclans.fandom.com/wiki/Cannon) | 3 | 31 | 560 | 9 | |
| ☐ | archer_tower | [Archer_Tower](https://clashofclans.fandom.com/wiki/Archer_Tower) | 3 | 35 | 580 | 10 | |
| ☐ | mortar | [Mortar](https://clashofclans.fandom.com/wiki/Mortar) | 1 | 7 | 500 | 4–11 | |
| ☐ | air_defense | [Air_Defense](https://clashofclans.fandom.com/wiki/Air_Defense) | 1 | 140 | 850 | 10 | |
| ☐ | wizard_tower | [Wizard_Tower](https://clashofclans.fandom.com/wiki/Wizard_Tower) | 1 | 14 | 680 | 7 | |

## Troops at TH5 (max level the TH5 laboratory allows)

| ✓ | Troop | Wiki | HP (ours) | DPS (ours) | Housing | Speed | Unlock TH | Wiki values |
|---|---|---|---|---|---|---|---|---|
| ☐ | barbarian | [Barbarian](https://clashofclans.fandom.com/wiki/Barbarian) | 85 | 18 | 1 | 16 | 1 | |
| ☐ | archer | [Archer](https://clashofclans.fandom.com/wiki/Archer) | 33 | 16 | 1 | 24 | 1 | |
| ☐ | giant | [Giant](https://clashofclans.fandom.com/wiki/Giant) | 520 | 24 | 5 | 12 | 2 | |
| ☐ | wall_breaker | [Wall_Breaker](https://clashofclans.fandom.com/wiki/Wall_Breaker) | 24 | 0 | 2 | 24 | 3 | |
| ☐ | balloon | [Balloon](https://clashofclans.fandom.com/wiki/Balloon) | 280 | 72 | 5 | 10 | 4 | |
| ☐ | wizard | [Wizard](https://clashofclans.fandom.com/wiki/Wizard) | 90 | 70 | 4 | 16 | 5 | |

## Army and spells

| ✓ | Item | Wiki | Ours | Wiki value |
|---|---|---|---|---|
| ☐ | Army camp capacity at TH5 | [Army_Camp](https://clashofclans.fandom.com/wiki/Army_Camp) | 135 | |
| ☐ | lightning spell: first Town Hall | [Spell_Factory](https://clashofclans.fandom.com/wiki/Spell_Factory) / [Dark_Spell_Factory](https://clashofclans.fandom.com/wiki/Dark_Spell_Factory) | TH5 | |
| ☐ | healing spell: first Town Hall | [Spell_Factory](https://clashofclans.fandom.com/wiki/Spell_Factory) / [Dark_Spell_Factory](https://clashofclans.fandom.com/wiki/Dark_Spell_Factory) | TH6 | |
| ☐ | rage spell: first Town Hall | [Spell_Factory](https://clashofclans.fandom.com/wiki/Spell_Factory) / [Dark_Spell_Factory](https://clashofclans.fandom.com/wiki/Dark_Spell_Factory) | TH7 | |
| ☐ | poison spell: first Town Hall | [Spell_Factory](https://clashofclans.fandom.com/wiki/Spell_Factory) / [Dark_Spell_Factory](https://clashofclans.fandom.com/wiki/Dark_Spell_Factory) | TH8 | |
| ☐ | earthquake spell: first Town Hall | [Spell_Factory](https://clashofclans.fandom.com/wiki/Spell_Factory) / [Dark_Spell_Factory](https://clashofclans.fandom.com/wiki/Dark_Spell_Factory) | TH8 | |
| ☐ | jump spell: first Town Hall | [Spell_Factory](https://clashofclans.fandom.com/wiki/Spell_Factory) / [Dark_Spell_Factory](https://clashofclans.fandom.com/wiki/Dark_Spell_Factory) | TH9 | |
| ☐ | haste spell: first Town Hall | [Spell_Factory](https://clashofclans.fandom.com/wiki/Spell_Factory) / [Dark_Spell_Factory](https://clashofclans.fandom.com/wiki/Dark_Spell_Factory) | TH9 | |
| ☐ | skeleton spell: first Town Hall | [Spell_Factory](https://clashofclans.fandom.com/wiki/Spell_Factory) / [Dark_Spell_Factory](https://clashofclans.fandom.com/wiki/Dark_Spell_Factory) | TH9 | |
| ☐ | freeze spell: first Town Hall | [Spell_Factory](https://clashofclans.fandom.com/wiki/Spell_Factory) / [Dark_Spell_Factory](https://clashofclans.fandom.com/wiki/Dark_Spell_Factory) | TH10 | |
| ☐ | clone spell: first Town Hall | [Spell_Factory](https://clashofclans.fandom.com/wiki/Spell_Factory) / [Dark_Spell_Factory](https://clashofclans.fandom.com/wiki/Dark_Spell_Factory) | TH10 | |
| ☐ | bat spell: first Town Hall | [Spell_Factory](https://clashofclans.fandom.com/wiki/Spell_Factory) / [Dark_Spell_Factory](https://clashofclans.fandom.com/wiki/Dark_Spell_Factory) | TH10 | |
| ☐ | invisibility spell: first Town Hall | [Spell_Factory](https://clashofclans.fandom.com/wiki/Spell_Factory) / [Dark_Spell_Factory](https://clashofclans.fandom.com/wiki/Dark_Spell_Factory) | TH11 | |
| ☐ | overgrowth spell: first Town Hall | [Spell_Factory](https://clashofclans.fandom.com/wiki/Spell_Factory) / [Dark_Spell_Factory](https://clashofclans.fandom.com/wiki/Dark_Spell_Factory) | TH12 | |
| ☐ | recall spell: first Town Hall | [Spell_Factory](https://clashofclans.fandom.com/wiki/Spell_Factory) / [Dark_Spell_Factory](https://clashofclans.fandom.com/wiki/Dark_Spell_Factory) | TH13 | |

## After TH5
Same check for the demo bases' Town Halls (TH12–14) using the base values in `defenses` / `troops`, and the upgrade times in `data/upgrade_catalog.json`. Lower priority.
