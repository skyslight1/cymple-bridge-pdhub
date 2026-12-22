# SPDX-License-Identifier: GPL-3.0-or-later
import sys,subprocess
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from _build import ROOT,OUT,run
sources=sorted((ROOT/'core').rglob('*.java'))+sorted((ROOT/'jvm').rglob('*.java'))+sorted((ROOT/'tests').rglob('*.java'))
dest=OUT/'jvm-tests';dest.mkdir(parents=True,exist_ok=True)
run(['javac','--release','8','-encoding','UTF-8','-d',dest,*sources])
run(['java','-cp',dest,'org.cymple.ch347bridge.tests.CoreTests'])
