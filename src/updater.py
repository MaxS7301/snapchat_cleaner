"""Snap Cleaner launcher. Only the user's private feed directory or selected HTTPS origin is trusted."""
import hashlib, json, os, re, subprocess, sys, tempfile
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request

VERSION = 36
LIMIT = 16*1024*1024

class Direct(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None

def source(url):
    u=urlsplit(url)
    if (u.scheme!='https' or not u.hostname or u.username is not None
        or u.fragment or u.query or '\\' in url or any(c.isspace() for c in url)):
        raise ValueError('Nur eine feste HTTPS-Ordneradresse ist erlaubt.')
    return url.rstrip('/')+'/'

def read_feed(folder,url,name,limit):
    if url:
        req=Request(source(url)+name,headers={'Cache-Control':'no-cache'})
        stream=build_opener(Direct()).open(req, timeout=5)
    else:
        stream=(folder/name).open('rb')
    with stream:
        data=stream.read(limit+1)
    if len(data)>limit:
        raise ValueError('Update zu groß')
    return data

def manifest(data):
    m=json.loads(data)
    v,h=m['version'],m['sha256']
    if (m.get('product')!='SnapCleaner-x64' or type(v)!=int or not 1<=v<=999999
            or not re.fullmatch('[a-f0-9]{64}',h)):
        raise ValueError('Ungültige Versionsdatei')
    return v,h

def atomic(path,data):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as tmp:
        tmp.write(data)
    try: os.replace(tmp.name,path)
    finally: Path(tmp.name).unlink(missing_ok=True)

def validate(data,v,h):
    if hashlib.sha256(data).hexdigest()!=h:
        raise ValueError('SHA-256 stimmt nicht überein')
    offset=int.from_bytes(data[60:64],'little')
    if (not data.startswith(b'MZ') or data[offset:offset+6]!=b'PE\0\0d\x86'
        or not data.endswith(f'# SnapCleaner-x64 V{v}\n'.encode())):
        raise ValueError('Falsches Programm oder falsche Version')

def select(root,fetch=read_feed):
    folder=root/'Updates'
    current=root/'installed.json'
    chosen=None
    active=VERSION
    try:
        folder.mkdir(exist_ok=True,parents=True)
        if current.exists():
            v,h=manifest(current.read_bytes())
            if v>active:
                path=root/f'V{v}-{h}.exe'
                validate(path.read_bytes(),v,h)
                active,chosen=v,path
        cfg=root/'quelle.txt'
        url=cfg.read_text('utf-8-sig').strip() if cfg.exists() else 'https://raw.githubusercontent.com/MaxS7301/snapchat_cleaner/main/'
        if not url and not (folder/'latest.json').exists():
            return chosen,'Lokaler Update-Ordner leer. Keine Online-Quelle eingerichtet.'
        raw=fetch(folder,url,'latest.json',4096)
        v,h=manifest(raw)
        if v<=active:
            return chosen,('Online' if url else 'Lokal')+' geprüft. Kein neueres Update.'
        data=fetch(folder,url,f'SnapCleanerV{v}.exe',LIMIT)
        validate(data,v,h)
        target=root/f'V{v}-{h}.exe'
        atomic(target,data)
        atomic(current,raw)
        return target,f'Update auf V{v} installiert.'
    except Exception as exc:
        return chosen,'Updateprüfung fehlgeschlagen. '+str(exc)[:105]

def copy_missing(src,dst):
    if dst.exists() or not src.is_file(): return
    with dst.open('xb') as f: f.write(src.read_bytes())

def pick(name):
    import tkinter as tk
    from tkinter import filedialog
    root=tk.Tk()
    root.withdraw()
    try:
        path=filedialog.askopenfilename(parent=root,title='Bitte '+name+' auswählen',filetypes=[(name,name)])
        if not path: raise SystemExit(0)
        if Path(path).name.casefold()!=name: raise ValueError('Erwartet: '+name)
        return Path(path)
    finally: root.destroy()

def prepare(base,src):
    export=base/'friends.html'
    if not export.exists():
        original=src/'friends.html'
        if not original.is_file(): original=pick('friends.html')
        src=original.parent
        copy_missing(original,export)
    for n in ('erledigt.txt','in_pruefung.txt','nachpruefen.txt','schutzliste.txt'):
        copy_missing(src/n,base/n)
    done=base/'erledigt.txt'
    if not done.exists(): done.touch(exist_ok=False)
    safe=base/'schutzliste.txt'
    if not safe.exists():
        import ast
        for v in (33,32):
            old=Path(os.environ['LOCALAPPDATA'])/f'SnapCleanerV{v}'/'snap_cleaner.py'
            if not old.is_file(): continue
            for line in old.read_text('utf-8-sig').splitlines():
                if not line.startswith('WHITELIST = ['): continue
                names=ast.literal_eval(line.split('=',1)[1].strip())
                if isinstance(names,list) and names and all(isinstance(n,str) and re.fullmatch('[a-zA-Z0-9._-]+',n) for n in names):
                    with safe.open('x',encoding='utf-8') as out: out.write('\n'.join(names)+'\n')
                    return
    if not safe.exists(): copy_missing(pick('schutzliste.txt'),safe)

def mirror_window():
    import ctypes
    from ctypes import wintypes
    ps=Path(os.environ['SystemRoot'])/'System32'/'WindowsPowerShell'/'v1.0'/'powershell.exe'
    command="Get-Process -Name scrcpy -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 } | ForEach-Object { $_.MainWindowHandle.ToInt64() }; exit 0"
    out=subprocess.check_output([str(ps),'-NoProfile','-NonInteractive','-Command',command],
                                creationflags=subprocess.CREATE_NO_WINDOW,timeout=10)
    user=ctypes.windll.user32
    for line in out.splitlines():
        if not line.strip().isdigit(): continue
        hwnd=wintypes.HWND(int(line))
        if not user.IsWindowVisible(hwnd): continue
        if user.IsIconic(hwnd): user.ShowWindowAsync(hwnd,9)
        user.SetForegroundWindow(hwnd)
        return True
    return False

def open_mirror():
    import time
    if mirror_window(): return True
    exe=Path(os.environ['SC_MIRROR'])
    child=subprocess.Popen([str(exe)],cwd=str(exe.parent))
    end=time.monotonic()+15
    while time.monotonic()<end:
        time.sleep(.5)
        if mirror_window(): return True
        if child.poll() is not None: break
    return False

def start_mirror():
    from tkinter import messagebox
    while True:
        try:
            if open_mirror(): return
            reason='Kein scrcpy-Fenster gefunden.'
        except (OSError,subprocess.SubprocessError) as error:
            reason=str(error)
        if not messagebox.askretrycancel('Snap Cleaner – scrcpy',reason+'\nBitte ein Android-Gerät verbinden, entsperren und USB-Debugging auf dem Gerät erlauben. Danach erneut versuchen.'):
            raise SystemExit(0)


def launch():
    launcher=Path(os.environ['SNAP_CLEANER_EXE'])
    base=Path(os.environ['SC_DATA'])
    root=base/'Programm'/'Updatesystem'
    root.mkdir(exist_ok=True,parents=True)
    old=Path(os.environ['LOCALAPPDATA'])/'SnapCleaner'/'quelle.txt'
    copy_missing(old,root/'quelle.txt')
    if os.environ.get('SC_CHILD')!=str(launcher):
        target,msg=select(root)
        os.environ['SC_STATUS']=msg
        if target:
            env=dict(os.environ,SC_CHILD=str(target),SC_DATA=str(base))
            try:
                code=subprocess.call([str(target)],env=env)
                if code==0: return
            except OSError: pass
            os.environ['SC_STATUS']='Update konnte nicht starten. Eingebettete Version aktiv.'
    start_mirror()
    prepare(base,Path(os.environ['SC_SOURCE']))
    import runpy
    runpy.run_path(str(Path(__file__).with_name('snap_cleaner.py')),run_name='__main__')

if __name__=='__main__': launch()
