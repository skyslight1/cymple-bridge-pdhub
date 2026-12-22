# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from cymple_bridge.cli import main
if __name__ == '__main__':
    raise SystemExit(main())
