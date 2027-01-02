"""`hoi4-live status`, `stop` and `uninstall` ask here about hidden games: list, stop or purge. One JSON line."""

import json
import shutil
import sys

from .. import config
from . import folder, game


def main(action):
    cfg = config.get()
    if action == "list":
        found = game.listed(cfg)
    elif action in ("stop", "purge"):
        found = game.stop_all(cfg)
        if action == "purge":
            base = folder.root(cfg)
            if not folder.runs(base):
                # Only what hidden play itself keeps there.
                shutil.rmtree(base / "saves", ignore_errors=True)
                try:
                    base.rmdir()
                except OSError:
                    pass
    else:
        return 2
    print(json.dumps({"games": found}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) == 2 else ""))
