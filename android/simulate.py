# SPDX-License-Identifier: GPL-3.0-or-later
import sys,subprocess
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from _build import jvm
cp=jvm();sys.exit(subprocess.call(['java','-cp',str(cp),'org.cymple.ch347bridge.cli.Main',*sys.argv[1:]]))
