-- Paper trail of cells written directly to world.db (gitignored).
-- One section per approved block; SQL is replayable against an empty cells table.

-- Block: west of town, x[-4..-2], y[-1..1] — band 1 (d 2-4)
INSERT INTO cells (x, y, region, terrain, cell_type, discovered) VALUES
(-2, -1, 'Windswept Plains', 'Wren''s Farmstead, farmhouse, two cottages, hay barn', 'residential', 0),
(-3, -1, 'Windswept Plains', 'dry hollow with a dead oak in the middle, bramble scatter', 'wilderness', 0),
(-4, -1, 'Windswept Plains', 'western stubble fields past the last farm, hedgerow and stone fence line', 'wilderness', 0),
(-2,  0, 'Windswept Plains', 'the river narrows here, willow bank, old ferry stones', 'water', 0),
(-3,  0, 'Windswept Plains', 'western reach of the river, gravel bar, fishing weirs', 'water', 0),
(-4,  0, 'Windswept Plains', 'Barnowl Camp on the high river terrace above the western crossing, bandits holding the west road', 'quest', 0),
(-2,  1, 'Windswept Plains', 'northwestern fields, drainage ditches, hayricks', 'wilderness', 0),
(-3,  1, 'Windswept Plains', 'Westgate Waystation, roadside inn at the edge of town', 'residential', 0),
(-4,  1, 'Windswept Plains', 'broken mill wheel and shattered dam on the creek that feeds the river', 'ruins', 0);

-- Block: SW corner of home region, x[-4..-2], y[-4..-2] — band 1 (d 2-4)
INSERT INTO cells (x, y, region, terrain, cell_type, discovered) VALUES
(-2, -2, 'Windswept Plains', 'junction of the west road and south road, signpost and wayshrine', 'crossroads', 0),
(-3, -2, 'Windswept Plains', 'marsh-fed creek winding in from the southeast, willow islands', 'water', 0),
(-4, -2, 'Windswept Plains', 'old fen shrine, half-buried standing stones with moss-covered offerings', 'sacred', 0),
(-2, -3, 'Windswept Plains', 'a slow oxbow of the creek, silt banks', 'water', 0),
(-3, -3, 'Windswept Plains', 'old marsh causeway gone to rotting pilings, something patrols the crossing at dusk', 'monsters', 0),
(-4, -3, 'Windswept Plains', 'marsh grass begins, heron perches', 'wilderness', 0),
(-2, -4, 'Windswept Plains', 'Reed Row, stilt houses of the ferry families over the western crossing', 'residential', 0),
(-3, -4, 'Windswept Plains', 'mudflats at the mouth of the marsh channel', 'water', 0),
(-4, -4, 'Windswept Plains', 'sunken wagon bridge over the marsh channel, one wheel left on the deck', 'ruins', 0);

-- Block: NW corner of home region, x[-4..-2], y[2..4] — band 1 (d 2-4)
INSERT INTO cells (x, y, region, terrain, cell_type, discovered) VALUES
(-2,  2, 'Windswept Plains', 'northwestern hillside pasture, sheep folds', 'wilderness', 0),
(-3,  2, 'Windswept Plains', 'the north road forks; a track heads west toward the foothills', 'crossroads', 0),
(-4,  2, 'Windswept Plains', 'stone ring of an abandoned cattle market, arches fallen', 'ruins', 0),
(-2,  3, 'Windswept Plains', "weavers' houses along the north lane, drying racks", 'residential', 0),
(-3,  3, 'Windswept Plains', 'heather moorland sloping toward the foothills', 'wilderness', 0),
(-4,  3, 'Windswept Plains', 'old quarry pit on the western edge, something nests in the deep cuts', 'monsters', 0),
(-2,  4, 'Windswept Plains', 'a spring-fed brook running down from the foothills to join the river', 'water', 0),
(-3,  4, 'Windswept Plains', 'last flat before the foothill scarp, waystone', 'wilderness', 0),
(-4,  4, 'Windswept Plains', 'talus fields at the base of the foothill scarp', 'wilderness', 0);

-- Blocks: north strip x[-1..1], y[2..4] + south strip x[-1..1], y[-4..-2] — band 1 (d 2-4)
INSERT INTO cells (x, y, region, terrain, cell_type, discovered) VALUES
(-1,  2, 'Windswept Plains', 'green lane with elms lining the north road', 'wilderness', 0),
( 0,  2, 'Windswept Plains', "the miller's row, houses with grinding stones in their yards", 'residential', 0),
( 1,  2, 'Windswept Plains', 'apple orchard gone to seed, birch windbreak', 'wilderness', 0),
(-1,  3, 'Windswept Plains', 'a hollow with an old barrow mound and fallen ringstones', 'ruins', 0),
( 0,  3, 'Windswept Plains', 'clover pasture with a lone linden', 'wilderness', 0),
( 1,  3, 'Windswept Plains', 'heather and gorse on a low knoll', 'wilderness', 0),
(-1,  4, 'Windswept Plains', "the north brook's head, mossy spring stones", 'water', 0),
( 0,  4, 'Windswept Plains', 'rolling fields toward the mountain road', 'wilderness', 0),
( 1,  4, 'Windswept Plains', 'the north road meets an eastern track here, signpost', 'crossroads', 0),
(-1, -2, 'Windswept Plains', 'fields between the stables and the marsh slant, sunken lanes', 'wilderness', 0),
( 0, -2, 'Windswept Plains', "coopers' houses, barrels drying in the yards", 'residential', 0),
( 1, -2, 'Windswept Plains', 'gravel pits worked for road stone, cart tracks on the rim', 'wilderness', 0),
(-1, -3, 'Windswept Plains', 'a slow bend of the marsh-fed creek', 'water', 0),
( 0, -3, 'Windswept Plains', 'an old sluice house, brick gone to half-collapsed', 'ruins', 0),
( 1, -3, 'Windswept Plains', 'reedy lowland between the creeks', 'wilderness', 0),
(-1, -4, 'Windswept Plains', 'last flat before the marsh channel, leaning fence posts', 'wilderness', 0),
( 0, -4, 'Windswept Plains', 'a wide slow stretch of the creek, sandbars', 'water', 0),
( 1, -4, 'Windswept Plains', 'slough edge, black mud under reeds', 'wilderness', 0);

-- Block: completion ring of the home region — west column x=-5, y[-4..4] + south row y=-5, x[-5..4]
-- (resizes C to 10x10: x[-5..4], y[-5..4]) — band 1 (d=5)
INSERT INTO cells (x, y, region, terrain, cell_type, discovered) VALUES
(-5, -4, 'Windswept Plains', 'marsh grass along the western channel, driftwood piles', 'wilderness', 0),
(-5, -3, 'Windswept Plains', 'an old scarp watch post, stone footing only', 'ruins', 0),
(-5, -2, 'Windswept Plains', 'a foothill creek mouth feeding the marsh, willow fringe', 'water', 0),
(-5, -1, 'Windswept Plains', "the scarp's foot, black stone veins showing through grass", 'wilderness', 0),
(-5,  0, 'Windswept Plains', 'the old western gate, gatehouse stub and fallen palisade', 'ruins', 0),
(-5,  1, 'Windswept Plains', 'ash grove along the scarp foot', 'wilderness', 0),
(-5,  2, 'Windswept Plains', 'a pair of boundary standing stones, worn smooth by offerings', 'sacred', 0),
(-5,  3, 'Windswept Plains', 'the scarp face begins, ledges and talus', 'wilderness', 0),
(-5,  4, 'Windswept Plains', 'a collapsed cairn circle on the scarp bench', 'ruins', 0),
(-5, -5, 'Windswept Plains', 'the old southern gate, leaning waypost and fallen palisade', 'ruins', 0),
(-4, -5, 'Windswept Plains', 'dry grassland beginning, first warm winds from the desert side', 'wilderness', 0),
(-3, -5, 'Windswept Plains', 'a slow drainage channel heading south, silted banks', 'water', 0),
(-2, -5, 'Windswept Plains', 'grassy slope to the channel bank', 'wilderness', 0),
(-1, -5, 'Windswept Plains', 'the south road forks; a track west toward the caverns', 'crossroads', 0),
( 0, -5, 'Windswept Plains', 'sandbars where two creeks meet before heading south', 'water', 0),
( 1, -5, 'Windswept Plains', 'an old ferry landing, rotted pilings in the mud', 'ruins', 0),
( 2, -5, 'Windswept Plains', 'the marsh slant ends, dry ground begins', 'wilderness', 0),
( 3, -5, 'Windswept Plains', 'a marsh-edge watch cabin, rope bridge to the bank', 'quest', 0),
( 4, -5, 'Windswept Plains', 'drained fields down toward the desert windbreaks', 'wilderness', 0);

-- ============================================================
-- 2025-07-14 — settlement conversions + Ringstead ghoul infestation
-- (user-approved: three mid-sized towns to break up one-stop shopping;
--  cattle town made ghoul-ridden)
-- ============================================================

UPDATE cells SET cell_type='market',
  terrain='Reed Row, stilt-town on the western crossing; chandler''s shop, boat-gear stalls, ferry landing'
WHERE x=-2 AND y=-4;

UPDATE cells SET cell_type='market',
  terrain='Millgate, small mill town by the creek; grain market, cider press yard, cart stop, alehouse'
WHERE x=3 AND y=-1;

UPDATE cells SET cell_type='market',
  terrain='Ringstead, fallen cattle market; ring of stone arches, dead streets — ghoul-ridden'
WHERE x=-4 AND y=2;

INSERT INTO attack_moves (name, damage) VALUES ('raking claw', 6);

INSERT INTO monsters (name, description, cell, location_in_cell, max_hp, current_hp, attack_moves, drops, agility) VALUES
('Ringstead Ghoul', 'A risen cattle-market worker in rotted leather apron, jaw hung loose, fingers ended in blackened claws.', '-4,2', 'the dead high street between the fallen arches', 40, 40, '["raking claw", "stab"]', '[]', 3),
('Ghoul Matron', 'An old ghoul in the bones of a drover''s coat; the stock-ring pit is hers. She moves slow and hits like a falling gate.', '-4,2', 'the stock-ring pit, where cattle were once driven', 65, 65, '["raking claw", "stab"]', '[]', 3);

-- ============================================================
-- 2025-07-14 — fog of war: persistent "seen" column
-- seen = adjacent to a visited cell (glimpse); discovered = visited (contents)
-- ============================================================

ALTER TABLE cells ADD COLUMN seen INTEGER NOT NULL DEFAULT 0;
UPDATE cells SET seen=1 WHERE EXISTS (
  SELECT 1 FROM cells v WHERE v.discovered=1
  AND ABS(v.x - cells.x) <= 1 AND ABS(v.y - cells.y) <= 1
);  -- backfilled 18 cells around existing visited cells

-- ============================================================
-- 2025-07-14 — world grown 30x30 -> 45x45 (nine 15x15 regions)
-- 1925 husk cells inserted by database/batches/make_husks.py
-- (idempotent; region + generic terrain, cell_type NULL until vetted).
-- Home region now x[-7..7], y[-7..7]; all 100 existing cells unchanged.
-- ============================================================

-- ============================================================
-- 2025-07-14 — (0,0) reworked into the waking glade
-- cells(0,0): sacred; open glade, stream, four paths; mermaid layout added
-- cells(0,-1): Stonebridge heart moved here (market square south of the ford)
-- cells(1,0): terrain no longer references the removed bridge
-- +3 crafting_materials: faun fur, glowpollen, dreamthistle seed
-- +3 critters: Glade Faun (catchable/tameable), Sun-Bee (catchable), Glow-Moth
-- +2 plants: Glowblossom, Dreamthistle
-- +3 ground_clutter: Worn flat stone (the waking spot), Humming pebbles, Soft moss carpet
-- player (Matthias) moved back to (0,0)
-- ============================================================

-- 2025-07-14 — player location text refreshed for the glade
UPDATE npcs SET location_in_cell='on the worn flat stone at the center of the glade',
  idle_state='Watching the faun and the bees.' WHERE is_player=1;

-- ============================================================
-- 2025-07-14 — critter system rework: catch system removed
-- ALTER TABLE critters DROP COLUMN catchable / drops / agility
-- DELETE crafting_materials 'faun fur' (orphaned critter drop)
-- critters are now two tiers: display (tameable=0), companions (tameable=1)
-- ============================================================

-- ============================================================
-- 2025-07-14 — layout grammar change: pairwise area relationships
-- (player enters --> A, A --> B passable, A -X-> B no passage; no stubs/letters)
-- cells(0,0) glade layout converted to the new grammar
-- ============================================================

-- ============================================================
-- 2025-07-14 — schema fixes (live DB -> canonical DDL parity)
-- ALTER TABLE monsters ADD COLUMN gold INTEGER NOT NULL DEFAULT 0
-- ALTER TABLE npcs ADD COLUMN known INTEGER NOT NULL DEFAULT 0
-- UPDATE npcs SET known=1 WHERE is_player=1
-- ALTER TABLE random_events DROP COLUMN region  (legacy, 0 rows)
-- ALTER TABLE random_events ADD COLUMN cell TEXT
-- ============================================================

-- ============================================================
-- 2025-07-14 — cardinal cells batch: (0,1) N quarrel meadow,
-- (0,-1) S slime glade, (1,0) E fisherman's bank, (-1,0) W hill house shop,
-- (-1,-1) Stonebridge heart relocated here
-- UPDATE cells x5: cell_type/terrain/layout as in this log's commit message
-- INSERT attack_moves 1: slime lash (dmg 5)
-- INSERT crafting_materials 7: meadowmint leaf, cloverbloom petal, glowcap moss,
--   watercress sprig, reedgrass fiber, hill sage leaf, slime core
-- INSERT critters 7: Sorrel(0,1 t=1), Pebble(0,1 t=1), Field Wren(0,-1),
--   Biscuit(1,0), River Heron(1,0), Ink(-1,0), Eave Swallows(-1,0)
-- INSERT monsters 2: Dewdrop(0,-1 gold 2), Puddle(0,-1 gold 3) — slime lash, drop slime core
-- INSERT plants 6: Meadowmint, Cloverbloom (0,1); Glowcap Moss (0,-1);
--   Watercress, Reedgrass (1,0); Hill Sage (-1,0)
-- INSERT npcs 2: Pell (1,0 fisherman), Maren (-1,0 shopkeeper, arcana 5)
-- INSERT buildings 1: Hillhouse General Store (-1,0, owner Maren)
-- INSERT items 9: Brass Compass/Old Coin Purse/Sealed Vial floor at (1,0);
--   Healing Tonic/Damp Ward Salve/Honest Bitters/Wool Socks/Flint Kit/Cord Rope held by Maren
-- INSERT ground_clutter 14: 4 per cardinal cell
-- INSERT random_events 8: 2 per cardinal cell
-- INSERT weather 5: Calm Morning, Grass Wind, River Fog, Light Rain, Dry Spell (Windswept Plains)
-- ============================================================

-- ============================================================
-- 2025-07-14 — data fix: normalize all block-table cell strings and
-- movable-row holder coordinates to plain "x,y" (snapshot key format).
-- 38 rows affected: monsters 2, critters 7, plants 6, buildings 1,
-- ground_clutter 14, random_events 8, items 3, crafting_materials 7.
-- (Import had used "(x,y)"; scene renderer + _edge_target_block expect "x,y".)
-- ============================================================
