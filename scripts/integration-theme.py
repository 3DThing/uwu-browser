"""Export only the four RGB tokens needed inside the sandbox."""
import json
from pathlib import Path

root = Path("/usr/share/uwu-os/Design/PinkPie")
try:
    session = json.loads((Path.home() / ".config/uwu-os/session.json").read_text())
    path = Path(session.get("theme") or root / "theme.json")
    if path.parent not in (root, root / "Themes") or path.suffix != ".json":
        raise ValueError
    theme = json.loads(path.read_text())
    colors = [theme[key] for key in ("surface", "on_surface", "accent", "panel_surface")]
    if all(isinstance(rgb, list) and len(rgb) == 3 and
           all(type(c) is int and 0 <= c <= 255 for c in rgb) for rgb in colors):
        print(" ".join(bytes(rgb).hex() for rgb in colors))
except (OSError, ValueError, TypeError, KeyError, AttributeError):
    pass
