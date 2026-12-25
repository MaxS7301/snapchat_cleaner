"""Offline regression tests, no real Snapchat/ Supabase actions."""
import os, tempfile, hashlib, json, threading, time
from pathlib import Path
from unittest.mock import patch
import updater
with tempfile.TemporaryDirectory() as d:
    base=Path(d); folder=base/"Programm"/"Updatesystem"; folder.mkdir(parents=True)
    data=b"MZ"+bytes(58)+(64).to_bytes(4,"little")+b"PE\0\0d\x86"+b"# SnapCleaner-x64 V38\n"
    manifest=json.dumps({"product":"SnapCleaner-x64","version":38,"sha256":hashlib.sha256(data).hexdigest()}).encode()
    prefix=updater.REPO+"/releases/download/v38/"
    release=json.dumps({"tag_name":"v38","assets":[{"name":n,"browser_download_url":prefix+n} for n in ("latest.json","SnapCleanerV38.exe")]}).encode()
    def fetch(url,limit): return {updater.API:release,prefix+"latest.json":manifest,prefix+"SnapCleanerV38.exe":data}[url]
    assert updater.select(base,fetch)[0].read_bytes()==data
    (folder/"updates-aus").touch()
    assert updater.select(base,lambda *a: (_ for _ in ()).throw(AssertionError()))[0] is None
    (folder/"updates-aus").unlink()
    bad=lambda url,limit: b"bad" if url.endswith(".exe") else fetch(url,limit)
    assert updater.select(base,bad)[0] is None
    src=base/"source"; src.mkdir(); (src/"erledigt.txt").write_text("demo")
    updater.prepare(base,src); assert (base/"erledigt.txt").read_text()=="demo"
    assert (base/"nachpruefen.txt").exists() and not (base/"in_pruefung.txt").exists()
    (src/"erledigt.txt").write_text("anderer")
    updater.prepare(base,src); assert (base/"erledigt.txt").read_text()=="demo"
print("Updater, SHA-256, Checkbox, Datenmigration: OK")
with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,SC_DATA=d,LOCALAPPDATA=d):
    import app
    def table(heading,names):
        return "<h2>"+heading+"</h2><table><tr><th>Username</th></tr>"+"".join("<tr><td>"+n+"</td></tr>" for n in names)+"</table>"
    app.FRIENDS.write_text(table("Gesendete Freundschaftsanfragen",["a","b","c","d","e"])+ "".join(table(h,["d"] if h=="Freunde" else []) for h in ("Freunde","Geblockte Nutzer","Gelöschte Freunde","Ignorierte Snapchatter","Ausstehende Anfragen")))
    (app.BASE/"schutzliste.txt").write_text("e\n")
    app.DONE.write_text("a\n"); app.REVIEW.write_text("b\nd\n")
    assert app.load_queue()[0]==["c"]
    assert app.review_queue()==["b"]
    app.mark_confirmed("b"); app.clean_review()
    assert app.review_queue()==[]
    assert app.load_done(app.REVIEW)==["d"]
    ctl=app.PauseControl(); ctl.pause(); values=[]
    thread=threading.Thread(target=lambda:values.append(ctl.checkpoint(0)),daemon=True);thread.start()
    thread.join(.05);assert thread.is_alive();ctl.resume();thread.join(1);assert values==[1]
    app.write_json(app.break_path(),{"started":100,"until":1000});assert app.rest_remaining(950)==50
    l=app.License()
    with patch("app.dpapi",side_effect=lambda s,protect=True:s),patch("app.request_json",return_value={"success":True,"edition":"VIP","status":"active"}):
        l.update("SNAP-VIP-"+"A"*64);assert l.vip
    with patch("app.dpapi",side_effect=lambda s,protect=True:s),patch("app.request_json",side_effect=TimeoutError()):
        l.update(); assert l.vip
    with patch("app.dpapi",side_effect=lambda s,protect=True:s),patch("app.request_json",return_value={"success":False,"status":"revoked"}):
        l.update();assert not l.vip and app.read_json(l.path,{})["verified"]==0
print("Warteschlange, Schutz, Nachprüfung, Pause, Lizenzaktivierung und Sperre: OK")
