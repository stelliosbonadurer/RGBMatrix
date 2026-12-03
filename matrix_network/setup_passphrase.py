"""Generate and manage the setup AP passphrase.

The passphrase is a 3-word hyphen-separated phrase (e.g. ``race-lamp-bolt``)
stored at 0600 in the network state directory.  It doubles as the ``/setup``
page password.  The service owns its lifecycle; ``system_info`` reads it
before the privilege drop so it can be shown on the LED panel.
"""

from __future__ import annotations

import os
import re
import secrets
import tempfile
import time
from pathlib import Path


DEFAULT_PASSPHRASE_FILE = Path(
    os.environ.get("RGBMATRIX_NETWORK_STATE_DIR", "/var/lib/rgb-matrix-network")
) / "setup-passphrase"

_PASSPHRASE_RE = re.compile(r"^[a-z]+-[a-z]+-[a-z]+$")

# 509 common four-letter English words, easy to type and read on a small display.
_WORDS = (
    "able", "acid", "aged", "aide", "also", "arch", "area", "army", "arts", "away",
    "baby", "back", "ball", "band", "bank", "bare", "barn", "base", "bath", "beam",
    "bear", "beat", "bell", "belt", "bent", "bird", "blue", "bold", "bolt", "bone",
    "book", "bore", "born", "bowl", "bulk", "burn", "bush", "busy", "call", "calm",
    "card", "care", "cart", "case", "cash", "cave", "chat", "chip", "city", "clam",
    "clap", "claw", "clay", "clip", "club", "clue", "coal", "coat", "coil", "cold",
    "cone", "cook", "cool", "copy", "cord", "corn", "cost", "cozy", "crab", "crop",
    "crow", "cure", "curl", "cute", "damp", "dark", "daze", "deal", "dear", "deck",
    "deed", "deer", "deny", "desk", "dial", "dirt", "disk", "dock", "dome", "done",
    "door", "dose", "down", "draw", "drum", "dual", "dusk", "dust", "each", "earn",
    "ease", "east", "edge", "else", "even", "ever", "fail", "fair", "fall", "fame",
    "farm", "fast", "feel", "fill", "film", "find", "fine", "fire", "fish", "fist",
    "flaw", "flee", "flip", "flow", "foam", "fold", "fond", "food", "foot", "fork",
    "form", "fort", "four", "free", "fuel", "full", "fund", "fuse", "game", "gave",
    "gaze", "gear", "gift", "give", "glad", "glow", "glue", "goal", "goat", "gold",
    "golf", "gone", "good", "grab", "grew", "grey", "grim", "grip", "grit", "gulf",
    "gust", "half", "hall", "halt", "hand", "hang", "hard", "hare", "harm", "hate",
    "have", "haze", "head", "heal", "heap", "heat", "heel", "held", "help", "herb",
    "here", "hide", "high", "hill", "hint", "hire", "hold", "hole", "home", "hood",
    "hook", "hope", "horn", "hose", "host", "hunt", "hurt", "iced", "idea", "idle",
    "iron", "item", "jade", "jury", "just", "keen", "kept", "kick", "kind", "king",
    "knit", "knob", "lack", "laid", "lamb", "lamp", "land", "lane", "last", "late",
    "lava", "lawn", "lead", "leaf", "leak", "lean", "leap", "left", "lend", "lens",
    "lick", "lift", "lime", "line", "link", "lion", "list", "loan", "loft", "loop",
    "lore", "lose", "loud", "love", "luck", "lung", "made", "mail", "make", "male",
    "malt", "mark", "mast", "maze", "meal", "mean", "meat", "melt", "mend", "mere",
    "mild", "mill", "mine", "mint", "mist", "mock", "mode", "mood", "moon", "moor",
    "more", "most", "move", "much", "musk", "nail", "name", "navy", "need", "nest",
    "news", "next", "nice", "node", "none", "norm", "nose", "note", "noun", "obey",
    "only", "open", "pace", "pack", "page", "pain", "palm", "park", "part", "past",
    "path", "pave", "peak", "peel", "peer", "pick", "pier", "pipe", "plan", "play",
    "plow", "plug", "plum", "plus", "poem", "poet", "pole", "poll", "pond", "pool",
    "poor", "pose", "post", "pour", "prey", "prim", "prod", "prop", "pull", "pump",
    "pure", "push", "quit", "race", "rail", "rain", "ramp", "rank", "rare", "rate",
    "read", "real", "reed", "reef", "reel", "rely", "rent", "rest", "rice", "rich",
    "ride", "ring", "rink", "rise", "risk", "roam", "role", "roll", "roof", "rose",
    "rude", "rule", "rune", "ruse", "rush", "rust", "sail", "sake", "sale", "salt",
    "same", "sand", "sane", "save", "seal", "seam", "seat", "seed", "sell", "shed",
    "ship", "shop", "shot", "show", "sign", "silk", "slim", "slip", "slow", "snap",
    "snow", "soar", "sock", "soft", "soil", "sole", "song", "soot", "sort", "soul",
    "sour", "soup", "span", "spin", "spit", "spot", "star", "stay", "stem", "step",
    "stew", "stir", "stop", "stud", "suit", "sure", "surf", "swan", "swap", "taxi",
    "tell", "tent", "text", "tide", "tied", "till", "time", "tire", "toad", "toil",
    "tomb", "tone", "tool", "torn", "toss", "tour", "town", "tram", "trap", "tree",
    "trek", "trim", "trio", "trip", "true", "tube", "tuck", "tuna", "tune", "turf",
    "turn", "tusk", "twin", "type", "upon", "used", "vain", "vale", "vary", "vast",
    "veil", "vein", "verb", "vest", "vine", "void", "volt", "vote", "wade", "wake",
    "walk", "wall", "wand", "wane", "ward", "ware", "warm", "warn", "wavy", "weak",
    "weed", "well", "went", "whim", "wide", "wife", "wild", "will", "wind", "wine",
    "wing", "wire", "wish", "wolf", "wood", "word", "wore", "work", "worm", "worn",
    "wrap", "yarn", "year", "yell", "yolk", "zero", "zinc", "zone", "zoom",
)


def generate_wordlist_passphrase() -> str:
    """Return a new ``word-word-word`` passphrase chosen from the bundled list."""

    n = len(_WORDS)
    return "-".join(_WORDS[secrets.randbelow(n)] for _ in range(3))


def is_wordlist_passphrase(value: str) -> bool:
    """Return True when *value* looks like a ``word-word-word`` passphrase."""

    return bool(_PASSPHRASE_RE.match(value))


def read_setup_passphrase(path: Path = DEFAULT_PASSPHRASE_FILE) -> str:
    """Read the passphrase from *path*.

    Raises :class:`RuntimeError` when the file is missing, unreadable, or
    empty.  The caller (``system_info``) handles this gracefully.
    """

    try:
        value = path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise RuntimeError(f"could not read setup passphrase from {path}") from exc
    if not value:
        raise RuntimeError(f"setup passphrase file is empty: {path}")
    return value


def wait_for_setup_passphrase(
    path: Path = DEFAULT_PASSPHRASE_FILE,
    *,
    timeout: float = 5.0,
    retry_interval: float = 0.05,
) -> str:
    """Wait briefly for the network service to create *path*, then read it.

    The network and web services are both ``Type=simple`` units.  On first boot,
    the boot display can therefore start before the network service has created
    its protected passphrase file.  The display calls this function before its
    matrix initialization drops root privileges.

    Raises the last :class:`RuntimeError` from :func:`read_setup_passphrase`
    when the timeout expires.  No passphrase value is included in the error.
    """

    if timeout < 0:
        raise ValueError("timeout must be non-negative")
    if retry_interval <= 0:
        raise ValueError("retry_interval must be positive")

    deadline = time.monotonic() + timeout
    while True:
        try:
            value = read_setup_passphrase(path)
            if is_wordlist_passphrase(value):
                return value
            raise RuntimeError(f"setup passphrase is not ready: {path}")
        except RuntimeError:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise
            time.sleep(min(retry_interval, remaining))


def ensure_setup_passphrase(path: Path = DEFAULT_PASSPHRASE_FILE) -> str:
    """Return the current passphrase, creating or migrating the file if needed.

    If the file is missing, a new wordlist passphrase is written.  If the file
    exists but does not match the ``word-word-word`` format (i.e. it holds the
    legacy 20-character random token), it is replaced atomically.
    """

    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        existing = path.read_text(encoding="utf-8").strip()
    except OSError:
        existing = ""

    if existing and is_wordlist_passphrase(existing):
        os.chmod(path, 0o600)
        return existing

    value = generate_wordlist_passphrase()
    _write_secret(path, value)
    return value


def _write_secret(path: Path, value: str) -> None:
    """Atomically write *value* to *path* at mode 0600."""

    temporary_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            delete=False,
        ) as temporary:
            temporary_name = temporary.name
            os.chmod(temporary.fileno(), 0o600)
            temporary.write(value + "\n")
            temporary.flush()
            os.fsync(temporary.fileno())
        os.replace(temporary_name, path)
    finally:
        if temporary_name is not None:
            try:
                Path(temporary_name).unlink()
            except FileNotFoundError:
                pass
