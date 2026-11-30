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
