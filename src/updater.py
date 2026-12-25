"""Fixed GitHub release feed, integrity check, staged startup and rollback."""
import hashlib,json,os,re,subprocess,sys,tempfile,time,uuid,runpy
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.parse import urlsplit
VERSION=37
LIMIT=16*1024*1024
REPO="https://github.com/MaxS7301/snapchat_cleaner"
API="https://api.github.com/repos/MaxS7301/snapchat_cleaner/releases/latest"
def read_url(url,limit):
    req=Request(url,headers={"User-Agent":"SnapCleaner/37","Accept":"application/vnd.github+json" if url==API else "*/*"})
    with urlopen(req,timeout=15) as result:
        if urlsplit(result.geturl()).scheme!="https": raise ValueError("Unsichere Umleitung.")
        data=result.read(limit+1)
    if len(data)>limit: raise ValueError("Update zu groß.")
    return data
def manifest(data):
    m=json.loads(data); v,h=m["version"],m["sha256"]
    if m.get("product")!="SnapCleaner-x64" or type(v)!=int or not 1<=v<=999999 or not re.fullmatch("[a-f0-9]{64}",h):
        raise ValueError("Ungültige Versionsdatei.")
    return v,h
def validate(data,v,h):
    if hashlib.sha256(data).hexdigest()!=h: raise ValueError("SHA-256 stimmt nicht überein.")
    offset=int.from_bytes(data[60:64],"little")
    if not data.startswith(b"MZ") or data[offset:offset+6]!=b"PE\0\0d\x86" or not data.endswith(f"# SnapCleaner-x64 V{v}\n".encode()):
        raise ValueError("Falsches Programm oder falsche Version.")
def atomic(path,data):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        f.write(data); name=f.name; f.flush(); os.fsync(f.fileno())
    try: os.replace(name,path)
    finally: Path(name).unlink(missing_ok=True)
def select(base,fetch=read_url):
    root=base/"Programm"/"Updatesystem"; root.mkdir(parents=True,exist_ok=True)
    if (root/"updates-aus").exists(): return None,"Automatische Updateprüfung deaktiviert."
    try:
        release=json.loads(fetch(API,512*1024)); tag=release["tag_name"]
        if release.get("draft") or release.get("prerelease") or not re.fullmatch("[vV][1-9][0-9]{0,5}",tag): raise ValueError("Kein stabiler Release.")
        version=int(tag[1:])
        if version<=VERSION: return None,"Keine neuere stabile Version."
        assets={a["name"]:a["browser_download_url"] for a in release.get("assets",[])}
        prefix=REPO+"/releases/download/"+tag+"/"
        exe=f"SnapCleanerV{version}.exe"
        for name in ("latest.json",exe):
            if assets.get(name)!=prefix+name: raise ValueError("Release-Datei fehlt: "+name)
        v,h=manifest(fetch(assets["latest.json"],4096))
        if v!=version: raise ValueError("Release und Manifest stimmen nicht überein.")
        data=fetch(assets[exe],LIMIT); validate(data,v,h)
        target=base/exe
        if target.exists():
            validate(target.read_bytes(),v,h)
        else: atomic(target,data)
        return target,f"Update V{v} validiert."
    except Exception as e: return None,"Updateprüfung: "+str(e)[:140]
def prepare(base,src):
    base.mkdir(parents=True,exist_ok=True)
    for name in ("friends.html","erledigt.txt","in_pruefung.txt","nachpruefen.txt","schutzliste.txt"):
        target=base/name; original=src/name
        if not target.exists() and original.is_file():
            with target.open("xb") as f: f.write(original.read_bytes())
    for name in ("erledigt.txt","nachpruefen.txt","schutzliste.txt","debug_snap.log"):
        (base/name).touch(exist_ok=True)
def start_mirror():
    try:
        import pygetwindow as gw
        if any("scrcpy" in w.title.casefold() for w in gw.getAllWindows()): return
        exe=Path(os.environ["SC_MIRROR"])
        subprocess.Popen([str(exe)],cwd=str(exe.parent),creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    except Exception: pass
def finish_update(base):
    marker=os.environ.get("SC_READY_FILE")
    if marker: Path(marker).touch()
    previous=os.environ.get("SC_PREVIOUS_EXE")
    if not previous: return
    old=Path(previous)
    if old.parent.resolve()!=base.resolve() or not re.fullmatch(r"SnapCleanerV[0-9]+\.exe",old.name) or old.name==Path(os.environ["SNAP_CLEANER_EXE"]).name: return
    def clean():
        for _ in range(120):
            try: old.unlink(missing_ok=True); return
            except OSError: time.sleep(2)
    import threading
    threading.Thread(target=clean,daemon=True).start()
def launch():
    launcher=Path(os.environ["SNAP_CLEANER_EXE"]); base=Path(os.environ["SC_DATA"])
    prepare(base,Path(os.environ["SC_SOURCE"]))
    if os.environ.get("SC_CHILD")!=str(launcher):
        target,msg=select(base); os.environ["SC_STATUS"]=msg
        if target:
            marker=base/"Programm"/"Updatesystem"/("ready-"+uuid.uuid4().hex)
            old=Path(os.environ.get("SC_INSTALLED",str(launcher)))
            env=dict(os.environ,SC_CHILD=str(target),SC_DATA=str(base),SC_READY_FILE=str(marker),SC_PREVIOUS_EXE=str(old))
            try:
                child=subprocess.Popen([str(target)],env=env)
                end=time.monotonic()+180
                while time.monotonic()<end:
                    if marker.exists():
                        marker.unlink(missing_ok=True); return
                    if child.poll() is not None: break
                    time.sleep(.5)
                # If child is still installing, do not open a second automation window.
                if child.poll() is None: return
                marker.unlink(missing_ok=True)
            except OSError: pass
            os.environ["SC_STATUS"]="Update konnte nicht starten. Bisherige Version bleibt aktiv."
    start_mirror()
    # Readiness is signaled by GUI after successful initialization, not before.
    runpy.run_path(str(Path(__file__).with_name("snap_cleaner.py")),run_name="__main__")
if __name__=="__main__":
    try: launch()
    except Exception as e:
        from tkinter import messagebox
        messagebox.showerror("Snap Cleaner V37",str(e))
        sys.exit(1)
