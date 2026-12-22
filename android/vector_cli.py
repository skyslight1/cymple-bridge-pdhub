# SPDX-License-Identifier: GPL-3.0-or-later
import sys,json,argparse,subprocess
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from _build import jvm
p=argparse.ArgumentParser();p.add_argument('--vectors',required=True);p.add_argument('--out',required=True);a=p.parse_args()
f=json.loads(Path(a.vectors).read_text(encoding='utf-8')); rows=[]; metadata=[];unsupported=[]
for v in f['packets']:
    if v['codec']=='cymple':continue # outside Android wire responsibilities
    rows.append(v['codec']+'\t'+v['wire_hex']);metadata.append(v)
for v in f['c3_streams']:
    rows.append('c3\t'+'\t'.join(v['chunks_hex']));metadata.append(v)
cp=jvm();r=subprocess.run(['java','-cp',str(cp),'org.cymple.ch347bridge.cli.Main','codec'],input='\n'.join(rows)+'\n',text=True,encoding='utf-8',capture_output=True,check=True)
results=[]
for v,line in zip(metadata,r.stdout.splitlines()):
    result=json.loads(line);result['id']=v['id'];results.append(result)
    if result['error']!=v['expected_error']:unsupported.append(v['id']+': error mismatch '+str(result['error']))
    if result['error'] is None and result['encoded_hex']!=v.get('wire_hex',v.get('expected_hex')):unsupported.append(v['id']+': reencode mismatch')
if len(results)!=len(metadata):unsupported.append('result count')
result={'schema':'cymple-bridge-vector-result-v1','implementation':'android-java','results':results,'unsupported':unsupported}
Path(a.out).parent.mkdir(parents=True,exist_ok=True);Path(a.out).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print('JAVA_VECTORS',len(results),'failures',unsupported)
sys.exit(bool(unsupported))
