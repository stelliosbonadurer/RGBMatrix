// Longer explanations for the Cellular automata page: how each automaton works,
// and what each setting does. The short help under each field stays as it is;
// these fold out under it (program.js `details`, applied by `applyRules`). Text
// that depends on the chosen automaton follows it.

// How each automaton works, a few short paragraphs each.
export const AUTOMATON_ABOUT = {
  life: [
    'Every cell on the 64×64 board is alive or dead. Each generation, every cell counts its eight neighbors (the cells touching it, diagonals included), and all cells change at once. The rule says which counts bring a dead cell to life (B, for birth) and which keep a live cell alive (S, for survival). Any other count leaves the cell dead.',
    "Conway's Game of Life is B3/S23: a dead cell with exactly 3 live neighbors is born, and a live cell with 2 or 3 survives. From that alone come patterns that sit still (the block), blink (the blinker, the pulsar), travel (the glider), and build travelers (the glider gun). Other rules make different worlds: see Rule.",
    'The edges wrap: a glider leaving the right side comes back on the left, and one leaving the top returns at the bottom. When a generation comes out exactly like the one before, the run pauses on it, and you can still step, edit, or press play from there. A random start instead begins again with a new seed when its board empties or settles into a loop that repeats three times (see Seed).',
  ],
  'brians-brain': [
    'Each cell is off, firing, or dying. A firing cell always becomes dying in the next generation, and a dying cell always turns off. An off cell starts firing when exactly 2 of its eight neighbors are firing.',
    "Because a cell must rest for a generation after firing, activity can't stay in one place; it has to move. Small groups of firing and dying cells fly across the board as spaceships, one cell per generation. When they collide they spawn more, so the board fills with a churning swarm that rarely dies out.",
    'A random start makes the chosen percentage of cells fire. On this wrapping board the swarm often thins out to a few spaceships circling the edges forever; once that loop has repeated three times (or the board empties), the run starts again with a new seed. Age mode adds a fading trail where cells have just gone off.',
  ],
  cyclic: [
    'Every cell holds one of N colors, numbered in a loop: after the last color comes the first again. A cell moves on to the next color when at least the threshold number of its neighbors already hold that next color. Otherwise it keeps its color. Since the colors form a loop, none of them wins for good: each color is eaten by the next one.',
    'From a random board, the colors first clump into patches. Wherever a ring of patches holds every color in order, it keeps feeding itself and becomes a spiral, spinning outward until spirals cover the board.',
    'More colors or a higher threshold make advances rarer, so patterns organize more slowly. Past a point, a random board never organizes at all and freezes; the run then pauses on the still board. The random start gives every cell a random color, so density does not apply.',
  ],
  wireworld: [
    'A circuit simulator. Each cell is empty, wire, an electron head, or an electron tail. Empty cells never change. A head becomes a tail, a tail becomes wire again, and a wire cell becomes a head when exactly 1 or 2 of its eight neighbors are heads.',
    'So an electron (a head with its tail behind it) runs along a wire one cell per generation, and the tail keeps it from turning back. Where a wire branches, the electron splits; where electrons meet at the wrong moment, they cancel. That is enough to build clocks, diodes, and logic gates, and people have built whole computers out of it.',
    'There is no random start: begin with a starter circuit, or draw your own in the pattern editor. Draw the wire, then place a head with a tail just behind it; the tail sets which way the electron goes.',
  ],
  'langtons-ant': [
    'Ants walk on a board of colors. Each generation, every ant looks at the color of its cell, turns the way the rule says for that color, changes the cell to the next color, and steps forward one cell. With the classic rule, RL, there are two colors: on the background the ant turns right, on the other color it turns left.',
    'The classic ant draws small symmetric shapes for a few hundred steps, then makes a mess for about 10,000 steps. Then it suddenly starts building a highway: a diagonal road that repeats every 104 steps. On this wrapping board the highway comes back around and runs into the mess again. Each ant moves once per generation, so at 30 generations per second the highway takes about 5½ minutes to appear.',
    'Longer rules (often called turmites) use more colors and draw other shapes: LLRR grows a symmetric pattern, LRRRRRLLR fills a square around itself, and RRLLLRLLLRRR builds a filled triangle that grows and moves.',
  ],
  elementary: [
    'A one-dimensional automaton: a single row of 64 cells, each on or off. Each new row comes from the row before it. A cell\'s next state depends on three cells: its left neighbor, itself, and its right neighbor. Three on/off cells make 8 possible combinations, and the rule number (0 to 255) is 8 bits, one answer for each combination.',
    'The panel shows the history as a waterfall: the newest row is at the bottom and older rows scroll up, so you see the rule\'s whole picture through time. The row wraps, so the cell at the left edge has the right-edge cell as its left neighbor.',
    'Rule 30 looks random (it has been used to generate random numbers). Rule 90 draws nested Sierpiński triangles from one cell. Rule 110 sends gliders across a regular background, and it is powerful enough to compute anything. Rule 184 behaves like traffic on a one-lane road.',
  ],
};

// Settings whose explanation is the same for every automaton.
const FIXED = {
  pattern: [
    'Patterns for Life-like rules, each placed in the middle of the board. Only patterns that fit 64×64 are listed; nothing is cropped.',
    'The classics: the glider (the smallest spaceship), the lightweight spaceship (LWSS), the Gosper glider gun (fires a glider every 30 generations), the R-pentomino and the acorn (tiny starts that churn for over 1,000 and over 5,000 generations on an unbounded board; here their debris wraps around and collides sooner), diehard (vanishes after 130 generations), and two oscillators, the pulsar (period 3) and the pentadecathlon (period 15).',
    'The rest come from a pattern collection and keep its folder names: osc and osc-supported are oscillators, velocity-… are spaceships and puffers grouped by speed, c2-extended are more spaceships at half the speed of light (c/2), fuses burn along a line, wicks are long repeating lines that hold still or blink, and interactions, synthesis, and applications are collisions and constructions.',
  ],
  starter: [
    'Clock: a 12-cell loop with one electron circling it. Each lap, the electron also goes down the 40-cell output wire, so the wire carries an electron every 12 generations.',
    'Diode: a clock feeds a wire that splits in two. The top branch goes through a diode pointing forward, so every electron gets through. The bottom branch meets a diode pointing backward, and nothing gets past it.',
    'OR gate: two clocks, one firing every 12 generations and one every 18, feed a junction. The output carries every pulse from either input. Pulses that arrive together leave as one.',
    'To change a circuit, load it in the pattern editor below, edit it, and save it as your own pattern.',
  ],
  saved_pattern: [
    'Patterns you drew in the pattern editor below, or kept from a paused run with "Save frame as pattern". Each automaton has its own list.',
    "A saved pattern is placed in the middle of the board. A Life pattern keeps the rule it was saved with (use Rule: pattern), and a Langton's Ant pattern keeps its ants.",
  ],
  rule: [
    'Pattern: use the rule written in the library or saved pattern. A random start has no pattern, so it runs Life.',
    'Life (B3/S23): the classic; gliders, guns, and oscillators.',
    'HighLife (B36/S23): Life plus birth on 6, which allows a small replicator that copies itself.',
    'Day & Night (B3678/S34678): live and dead cells follow the same rule, so dark shapes on a light background act like light shapes on a dark one. It grows large blobs with moving edges.',
    'Seeds (B2/S): every live cell dies at once, and a dead cell with exactly 2 live neighbors is born. Nearly anything explodes into noise.',
    'Maze (B3/S12345): live cells survive easily, so growth fills the board with maze-like corridors that then hold still.',
    'Custom: write your own in the Custom rule field.',
  ],
  custom_rule: [
    'B then the neighbor counts (0–8) that bring a dead cell to life, a slash, then S and the counts that keep a live cell alive. B3/S23 is Life. Leave a side empty for none: B2/S means nothing survives.',
    'To try: B3/S012345678 (Life without death: nothing ever dies), B1357/S1357 (Replicator: every pattern copies itself), B368/S245 (Morley: many small spaceships), B36/S125 (2×2: patterns build from 2×2 blocks).',
    'A birth on 0 (B0) lights every empty area at once, so the board flashes. The rule is checked again on the Pi when you launch.',
  ],
  cyclic_colors: [
    'How many colors (states) each cell cycles through, from 3 to 16. A cell can only move to the next color in the loop, so more colors make longer chains of color around each spiral.',
    'With few colors the board turns into busy, fast waves almost at once. With many colors it takes longer to organize, and the spirals come out larger and smoother. The classic look is around 12 to 16 colors with threshold 1.',
  ],
  cyclic_threshold: [
    'How many neighbors must already hold the next color before a cell moves on to it. 1 is the classic setting: a single neighbor is enough, and spirals form quickly.',
    'Raising it makes each advance harder. Patterns grow more slowly and become blockier. Too high, and almost nothing on a random board can advance, so it freezes within a few generations. It can be at most 4 with von Neumann neighbors and at most 8 with Moore.',
  ],
  cyclic_neighborhood: [
    'Which cells count as a neighbor. Von Neumann uses the 4 cells sharing a side (up, down, left, right). Moore adds the 4 diagonals, for 8.',
    'The shape of the neighborhood shows in the spirals: von Neumann spirals come out diamond-shaped, Moore spirals square. Moore also allows higher thresholds.',
  ],
  ant_rule: [
    'One letter per color, from 2 to 16 letters. The ant turns by the letter of the color it stands on: L turns left, R turns right, N goes straight on, and U turns around. Then the cell moves on to the next color, and after the last color comes the first again.',
    'RL is the classic ant. Try LLRR (a symmetric pattern), LRRRRRLLR (fills a square), RRLLLRLLLRRR (a growing triangle), or LLRRRLRLRLLR (a winding highway).',
  ],
  ant_count: [
    'How many ants walk the board, up to 16. The first starts in the middle facing up, as in the classic setup. The seed puts the others on random cells facing random directions, so the same seed gives the same ants.',
    "Ants move one after another each generation, all on the same colors. They can't see each other, but they do run into each other's trails: one ant's highway can be cut off by another's mess, or start because of it.",
  ],
  elementary_rule: [
    'The rule number written in binary gives the next state for each combination of left, center, and right cells, read from 111 down to 000.',
    'Rule 30 is 00011110 in binary: the combinations 111, 110, and 101 give off; 100, 011, 010, and 001 give on; and 000 gives off. Rule 90 makes a cell on when exactly one of its two neighbors is on, ignoring the cell itself.',
    'Worth trying: 30 and 45 (chaos), 90 and 150 (fractal triangles), 110 and 54 (gliders), 184 (traffic), 73 (walls). Even-numbered rules keep a blank row blank; odd ones turn it fully on.',
  ],
  seed: [
    'The number the random start is drawn from. The same seed with the same settings gives exactly the same run, so you can return to one you liked; write the number down. New seed picks a fresh one.',
    'When a random board empties, or falls into a loop that repeats three times in a row (up to 333 generations long), the run starts over on a new board. The cyclic automaton is the exception: its finished spirals are themselves a loop, so they keep turning. Each new seed is worked out from the first, so the same seed still replays the same run, restarts and all. The live controls show how many times it has restarted and the current seed, and Step back can still show the loop that ended it.',
  ],
  speed: [
    'Generations per second, from 1 to 30. Slow speeds make single steps easy to follow; 30 is the fastest setting.',
    'The run keeps the last 1,000 generations for Step back: about 33 seconds at speed 30, or over 16 minutes at speed 1. Stepping while paused works at any speed.',
  ],
};

// What each built-in palette's colors stand for, by automaton.
const PALETTE_ROLES = {
  life: 'Each palette sets the background, the live-cell color, and for age mode a newborn color, an old color, and a trail color.',
  'brians-brain': 'Each palette sets the background, a firing color, a dying color, and for age mode a trail color.',
  cyclic: 'Each palette is a gradient of four colors in a loop. The run spreads its N colors evenly around that loop, so neighboring states get neighboring colors.',
  wireworld: 'Each palette sets the background, the electron head, the electron tail, and the wire. The wire is always lit, so it is dimmer than the electrons.',
  'langtons-ant': 'Each palette sets the background, a first and a last color (the colors in between are spread evenly from one to the other), and an ant color drawn on top of the cell each ant stands on.',
  elementary: 'Each palette sets the background and the color of cells that are on.',
};

const AGE_MODE = {
  life: [
    'Cells are colored by how long they have been alive: a cell is born in the newborn color and shifts toward the old color over 32 generations. A cell that dies leaves a trail that fades to the background over 4 generations.',
    'Stable parts of a pattern settle into the old color, so new activity stands out. It also shows the paths moving things have taken.',
  ],
  'brians-brain': [
    'A cell that has just gone off after dying leaves a trail that fades to the background over 4 generations, so the swarm leaves streaks behind its spaceships.',
  ],
};

function startDetails(automaton) {
  const lines = [];
  if (automaton === 'wireworld') {
    lines.push('Starter: one of the built-in circuits (see Starter). Saved: a circuit you drew in the pattern editor.');
    lines.push('Wireworld has no random start: random wire would carry nothing.');
  } else if (automaton === 'elementary') {
    lines.push('One cell: a single lit cell in the middle of the first row, the classic way to see a rule\'s shape. Random: the first row lit at the density you choose, from the seed.');
    lines.push('Saved: a first row you drew in the pattern editor.');
  } else {
    lines.push(automaton === 'langtons-ant'
      ? 'Random: an empty board with the ants placed from the ant count and seed.'
      : 'Random: a fresh board from the density and seed. The same seed gives the same board.');
    if (automaton === 'life') lines.push('Library: one of the 42 Life patterns that fit 64×64 (see Library pattern).');
    lines.push('Saved: a pattern you drew in the pattern editor below, or kept from a paused frame.');
  }
  lines.push('Starts that don\'t apply to this automaton are grayed out.');
  return lines;
}

function densityDetails(automaton) {
  if (automaton === 'brians-brain') {
    return ['The percentage of cells that start firing. Almost any density grows into the same churning swarm; very low densities take longer to fill the board and can die out first.'];
  }
  if (automaton === 'elementary') {
    return ['The percentage of cells lit in the first row. Most rules look much the same at any density; rule 184 (traffic) shows jams at high densities and free flow at low ones.'];
  }
  return ['The percentage of cells alive at the start. For Life, around 30–40% gives the liveliest boards; very low densities die out quickly, and very high ones mostly die of overcrowding in the first generation.'];
}

// The fold-out text for each field, for the draft `values`: {summary, paragraphs}.
// Every field gets one; a hidden field's is simply not seen.
export function fieldDetails(values) {
  const automaton = values.automaton in AUTOMATON_ABOUT ? values.automaton : 'life';
  const more = paragraphs => ({summary: 'More', paragraphs});
  const details = {
    automaton: {summary: 'How it works', paragraphs: AUTOMATON_ABOUT[automaton]},
    start: more(startDetails(automaton)),
    density: more(densityDetails(automaton)),
    palette: more([
      PALETTE_ROLES[automaton],
      'Custom uses colors you set in the Colors section of the pattern editor, one for each kind of cell. Palette changes show on the panel at once, without a restart.',
    ]),
  };
  for (const [name, paragraphs] of Object.entries(FIXED)) details[name] = more(paragraphs);
  if (AGE_MODE[automaton]) details.age_mode = more(AGE_MODE[automaton]);
  return details;
}
