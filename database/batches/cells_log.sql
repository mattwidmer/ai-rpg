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
