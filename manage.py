"""Back up and restore the database (NFR-10).

python manage.py backup
python manage.py restore backups/vehiclerent-2026-12-23-2130.db
"""
import sys
from pathlib import Path

from vehiclerent import create_app
from vehiclerent.database import backup, restore


def main(args):
    app = create_app()
    if args[:1] == ["backup"]:
        print("Saved", backup(app.config["DATABASE"], Path("backups")))
    elif args[:1] == ["restore"] and len(args) == 2:
        restore(app.config["DATABASE"], Path(args[1]))
        print("Restored", args[1])
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
