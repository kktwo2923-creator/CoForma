"""Assemble a standalone Android/browser lab, without npm or a network server.
Run with Python 3.9+: build.py power.bin /path/to/rp2040js/package output.html
"""
import base64
import hashlib
import html
import json
import posixpath
import re
import sys
from pathlib import Path

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]


def sha(data):return hashlib.sha256(data).hexdigest()


def modules(folder):
    if json.loads((folder/'package.json').read_bytes())['version']!='1.4.4':
        raise ValueError('expected rp2040js 1.4.4')
    root=folder/'dist/cjs'
    files=sorted(root.rglob('*.js'))
    digest=sha(b''.join(f.relative_to(root).as_posix().encode()+b'\0'+f.read_bytes() for f in files))
    if digest!='7dc21ba81a4db54a98ee50b3b404e4f3c8f225fa49093b6f64466de4558b8d48':
        raise ValueError('unexpected CJS source tree')
    seen={}
    def add(key):
        if key in seen:return
        code=(root/key).read_text(encoding='utf-8')
        seen[key]=''
        def relocate(m):
            src=m.group(1)
            if not src.startswith('.'):raise ValueError('external module '+src)
            dest=posixpath.normpath(posixpath.join(posixpath.dirname(key),src))
            if dest.startswith('..'):raise ValueError(dest)
            add(dest)
            return 'take('+json.dumps(dest)+')'
        code=re.sub(r'''require\(["'](.*?)["']\)''',relocate,code)
        if '</script' in code.lower():raise ValueError(key)
        seen[key]=code
    add('rp2040.js')
    print('rp2040js reachable modules:',len(seen),file=sys.stderr)
    body='\n'.join('defs['+json.dumps(k)+']=function(exports,take){\n'+v+'\n};' for k,v in seen.items())
    return ('const defs=Object.create(null),cache=Object.create(null);\n'+body+
            '\nfunction take(k){if(!cache[k]){const mod=cache[k]={};defs[k](mod,take)}return cache[k]}\n'+
            'const {RP2040}=take("rp2040.js");')


def build(image,package,dest):
    binary=image.read_bytes(); expected=json.loads((ROOT/'lab03/evidence/trace.json').read_bytes())['image']
    if sha(binary)!=expected:raise ValueError('power.bin differs from the verified Lab 03 model')
    def text(p):return (HERE/p).read_text(encoding='utf-8')
    terms=(folder_text(package/'LICENSE','77d3a0da51ea87f2f9a6cb420c7a9414b9d3017ceb15182b02fce69aa94f99f8')+
           '\n\nFreeRTOS Kernel V11.2.0 (including ARM_CM0)\nCopyright (C) 2021 Amazon.com, Inc. or its affiliates. All Rights Reserved.\n'+
           (ROOT/'vendor/FreeRTOS-Kernel/LICENSE.md').read_text(encoding='utf-8')+
           '\nZig 0.13.0 runtime helpers\n'+text('zig-notice.txt'))
    sys.path.insert(0,str(HERE.parent))
    from scheduler import route
    routes={kind:{key:route(kind,40,fast_allowed=(key=='fast')) for key in ('fast','normal')}
            for kind in ('recognition','navigation','graphics')}
    script=('"use strict";\n'+modules(package)+'\nconst rom=Uint8Array.from(atob("'+
            base64.b64encode(binary).decode()+'"),s=>s.charCodeAt(0));\nconst routeTable='+
            json.dumps(routes,separators=(',',':'))+';\n'+text('device.js')+'\n'+text('ui.js'))
    page=text('layout.html').replace('@@TERMS@@',html.escape(terms)).replace('@@MODEL@@',expected)
    page=page.replace('@@TOWN@@',text('city.svg')).replace('@@STYLE@@',text('style.css')).replace('@@BUNDLE@@',script)
    if '@@' in page:raise ValueError('template placeholder missing')
    dest.write_bytes(page.encode('utf8'))
    print('HUD bytes',dest.stat().st_size,'sha256',sha(dest.read_bytes()))


def folder_text(p,h):
    v=p.read_bytes()
    if sha(v)!=h:raise ValueError('missing notice')
    return 'rp2040js 1.4.4 | browser bundle: static module references relocated\n'+v.decode()


if __name__=='__main__':
    if len(sys.argv)!=4:sys.exit('build.py power.bin rp2040js-package-dir output.html')
    build(*map(Path,sys.argv[1:]))
