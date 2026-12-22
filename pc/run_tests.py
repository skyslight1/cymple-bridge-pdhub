# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
import sys
import unittest
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
if __name__ == '__main__':
    suite = unittest.defaultTestLoader.discover(str(ROOT/'tests'))
    if suite.countTestCases() == 0:
        raise SystemExit('EMPTY_TEST_SUITE')
    raise SystemExit(0 if unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful() else 1)
