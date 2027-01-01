# Evolvi Studio

Runs the panel's own code on a computer, in two parts:

- **Screen**: the panel's picture at any size, on any display, with the phone's control
  pages beside it.
- **Lab**: one sound through two analyzer pipelines, side by side. Seek anywhere and see
  what each one had in its buffer, its spectrum, and its bars at that moment.

There are two forms of it. Both use the code in this repository, not a copy of it.

| | Desktop app | Website |
| --- | --- | --- |
| For | your own computer | sharing a link |
| Needs | Python 3.11 or newer, and a browser | a browser |
| Programs | Evolvi Music, sorts, graph traversal, cellular automata, flight tracker | Evolvi Music |
| Versions in the Lab | this folder, worktrees, branches, the last 25 commits | the ones it was built with |

## Desktop app

```sh
python3 studio/start.py        # macOS and Linux
py studio\start.py             # Windows
```

Or double-click `Evolvi Studio.command` (macOS) or `Evolvi Studio.bat` (Windows). If NumPy
and Pillow are missing, the first start installs them in `studio/.venv`.

It opens in a window of its own if Chrome, Edge, Brave, or Chromium is installed, and
otherwise in the usual browser. It ends a few seconds after its last page closes.
`--no-window` only prints the address and runs until Ctrl-C. The server listens on
127.0.0.1 only, and other sites' pages can't use it.

## Website

```sh
.venv/bin/python studio/web/build.py --version main
python3 -m http.server 8811 --bind 127.0.0.1 --directory studio/web/dist
```

Each `--version` adds a branch or commit that visitors can choose in the Lab. To share it,
put `studio/web/dist` (about 2 MB) on any static host with HTTPS, which the microphone and
the controls need. It holds this project's Python source, uncommitted edits included.
Visitors' browsers load Python and NumPy from the jsDelivr CDN. The sound stays in the
browser, and so do saved scenes.

## Screen

**Mixels** sets how many squares the picture has, from 16 to 512 on each side:

- 32, 64, 128, or 256 square, or a number of your own;
- **Fill the screen**: choose how many screen pixels make one mixel, and the grid takes the
  shape of the screen. On a 3840 × 2160 screen, 20 pixels make 192 × 108 mixels.

The computer draws each mixel in Python, and the browser only enlarges the picture. So the
number of mixels costs time, and the resolution of the screen hardly does. At one mixel per
pixel, 4K would be 8.3 million of them; the limit is 512 × 512. So the finest
full-screen grid at 4K is 8 pixels a mixel, 480 × 270. The line below the picture
shows the real rate.

**Shape** draws each mixel as a circle, a square with a gap, or a flush square. Circles and
gaps need at least 4 screen pixels for each mixel.

**Detach picture** moves the picture to a window of its own. Drag it to another display and
double-click it (or press F) for full screen. The controls and the sound stay in the main
window, which has to stay open, and the picture goes on while you use the Lab. With "Fill
the screen" the mixels follow the display that the picture is on.

The sound can be the demo track, a microphone, an audio file, or the computer's own sound
where the browser can share it. The panel's brightness setting isn't applied, and colors on
a screen differ from those on LEDs.

## Lab

Choose the test track, open an audio file, or record. Both pipelines go through the whole
clip with a clock that follows the sound, not the computer. So the same settings always give
the same result, and seeking is instant.

- **Seeking**: click or drag on the timeline, step by one analysis with the arrow keys,
  Shift-drag for a loop, Ctrl-scroll to zoom.
- **For each pipeline**: the version of the code, the analyzer's settings, and the layer's
  settings.
- **At the time you seek to**: the panel's picture, the samples in the analyzer's buffer, the
  spectrum, and the bars.
- **Comparison**: hits of both on one line, both sets of bars and their difference, and what
  one analysis costs. The test track has known hits, so the table also counts the ones found,
  missed, and extra.

The cost is measured on this computer; it says nothing exact about the Pi. For that, see
`docs/development.md`.

## Limits

- Not tried yet: Windows, Linux, Safari, Firefox, phones, and a 4K screen.
- Song recognition, Network Watcher, System Info, and the Pi's own settings aren't here.
- On Windows the programs other than Evolvi Music can't be changed while they run; launch
  them again with new settings.

## Code

| Folder | What |
| --- | --- |
| `engine/` | what both forms run: the controller for a screen, the canvas, the Lab's pipelines |
| `desktop/` | the app: local server, processes, versions, and a stand-in for the panel's driver |
| `web/` | the website: Python in web workers, and its build |
| `ui/` | the page both forms show |
| `tests/` | `.venv/bin/python -m unittest discover -s studio/tests -t .` |

The website reuses `tools/browser_demo`.
