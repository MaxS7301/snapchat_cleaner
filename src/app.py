"""Snap Cleaner V36 – lokal, mit eindeutiger OCR-Prüfung und Sicherheitsstopp."""
import argparse
import base64
import csv
import io
import html
from html.parser import HTMLParser
import logging
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import unicodedata

BASE = Path(os.getenv("SC_DATA") or Path(os.environ["SNAP_CLEANER_EXE"]).parent)
LOG = BASE / "debug_snap.log"
FRIENDS = BASE / "friends.html"
DONE = BASE / "erledigt.txt"
def local_list():
    path=BASE/"schutzliste.txt"
    if not path.is_file():
        raise ValueError("schutzliste.txt fehlt neben der EXE. Bitte lokale Schutzliste wiederherstellen.")
    names=[line.strip() for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    if not names or any(not re.fullmatch(r"[a-zA-Z0-9._-]+",n) for n in names):
        raise ValueError("Schutzliste leer oder ungültig. Bitte einen Nutzernamen pro Zeile eintragen.")
    return names

class Rows(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows = []
        self.row = None
        self.cell = None
    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.cell = []
    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)
    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None:
            self.row.append("".join(self.cell).strip())
            self.cell = None
        elif tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row = None

def usernames_from_table(parser):
    if not parser.rows:
        raise ValueError("Keine Tabellenüberschrift im Export.")
    indices=[i for i,c in enumerate(parser.rows[0])
             if c.strip().casefold() in {"username","benutzername","nutzername"}]
    if len(indices)!=1:
        raise ValueError("Spalte Nutzername fehlt oder ist mehrdeutig.")
    index=indices[0]
    for row in parser.rows[1:]:
        if not row or not any(row): continue
        if len(row)!=len(parser.rows[0]):
            raise ValueError("Abweichende Spaltenzahl im Export. Bitte Tabelle prüfen.")
        name=row[index].strip()
        if not name: continue
        if not re.fullmatch(r"[a-zA-Z0-9._-]+",name):
            raise ValueError("Ungültiges Format in der Spalte Nutzername.")
        yield name

def load_names(path):
    raw=path.read_text(encoding="utf-8-sig")
    tables=re.findall(r"<h[1-6][^>]*>\s*(?:Freundschaftsanfragen?\s+gesendet|Gesendete\s+Freundschaftsanfragen?|Sent\s+Friend\s+Requests)\s*</h[1-6]>\s*<table\b[^>]*>(.*?)</table\s*>",raw,re.I|re.S)
    if len(tables)!=1:
        raise ValueError("Tabelle gesendeter Anfragen fehlt oder ist mehrdeutig.")
    parser=Rows()
    parser.feed(tables[0])
    names={}
    for name in usernames_from_table(parser):
        names.setdefault(name.casefold(),name)
    if not names:
        raise ValueError("Keine Nutzernamen in gesendeten Anfragen.")
    return list(names.values())

def require_export_target(target):
    if target not in load_names(FRIENDS):
        raise Stop("Ziel fehlt in der Nutzernamenspalte der gesendeten Anfragen.")
    if target.casefold() in collect_protected(FRIENDS):
        raise Stop("Geschützter Nutzer.")
    if target.casefold() in {s.casefold() for s in load_done(DONE)}:
        raise Stop("Dieser Nutzer ist bereits bearbeitet.")

def load_done(path):
    if not path.exists():
        return []
    return [s.strip() for s in path.read_text(encoding="utf-8-sig").splitlines() if s.strip()]

def next_queue(names, done):
    protected = {n.casefold() for n in local_list()}
    completed = {n.casefold() for n in done}
    positions = {n.casefold(): i for i,n in enumerate(names)}
    last = next((positions[n.casefold()] for n in reversed(done) if n.casefold() in positions), -1)
    ordered = names[last+1:] + names[:last+1]
    pending = [n for n in ordered if n.casefold() not in completed | protected]
    return pending, last, sum(n.casefold() in protected for n in names), sum(n.casefold() in completed and n.casefold() not in protected for n in names)

def queue_status():
    names = load_names(FRIENDS)
    pending, last, protected, complete = next_queue(names, load_done(DONE))
    previous = names[last] if last >= 0 else "—"
    return pending, f"Export: {len(names)} | Erfasst: {complete} | Geschützt: {protected} | Offen: {len(pending)}\nLetzter Eintrag: {previous}"

def mark_confirmed(name):
    if name.casefold() in {n.casefold() for n in local_list()}:
        raise ValueError("Dieser Benutzer steht auf der Whitelist.")
    if name.casefold() in {n.casefold() for n in load_done(DONE)}:
        return
    with DONE.open("a+", encoding="utf-8") as f:
        f.seek(0)
        existing = f.read()
        if existing and not existing.endswith("\n"):
            f.write("\n")
        f.write(name + "\n")
        f.flush()
        os.fsync(f.fileno())


def engine():
    options = [
        os.environ.get("TESSERACT_CMD"),
        shutil.which("tesseract"),
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    ]
    for p in options:
        if p and Path(p).is_file():
            return p
    raise RuntimeError("Tesseract OCR fehlt. Installiere Tesseract für Windows oder setze TESSERACT_CMD.")

def ocr_lines(image, psm, exe, scale=3):
    from PIL import Image, ImageOps
    gray = ImageOps.invert(ImageOps.autocontrast(image.convert("L")))
    gray = gray.resize((gray.width * scale, gray.height * scale), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    gray.save(buf, format="PNG")
    kwargs = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    p = subprocess.run([exe, "stdin", "stdout", "--psm", str(psm), "tsv"],
                       input=buf.getvalue(), capture_output=True, timeout=30, **kwargs)
    if p.returncode:
        raise RuntimeError(p.stderr.decode("utf-8", "replace"))
    groups = {}
    for w in csv.DictReader(io.StringIO(p.stdout.decode("utf-8", "replace")), delimiter="\t"):
        if not w.get("text", "").strip() or w.get("level") != "5":
            continue
        key = tuple(w[k] for k in ("block_num", "par_num", "line_num"))
        groups.setdefault(key, []).append(w)
    result = []
    for words in groups.values():
        x1 = min(int(w["left"]) for w in words)
        y1 = min(int(w["top"]) for w in words)
        x2 = max(int(w["left"]) + int(w["width"]) for w in words)
        y2 = max(int(w["top"]) + int(w["height"]) for w in words)
        result.append((" ".join(w["text"] for w in words),
                       (x1//scale, y1//scale, (x2+scale-1)//scale, (y2+scale-1)//scale)))
    return sorted(result, key=lambda a: a[1][1])

def norm(s):
    return "".join(c for c in unicodedata.normalize("NFKC", s).casefold() if c.isalnum())

def user_norm(s):
    # Leerzeichen im Anzeigenamen erhalten. Keine Wörter zusammenziehen.
    return s.strip().casefold()

def analyse(image, target, exe):
    target = target.strip()
    if not re.fullmatch(r"[a-zA-Z0-9._-]+", target):
        raise ValueError("Bitte einen gültigen Snapchat-Benutzernamen eintragen.")
    w, h = image.size
    lines = ocr_lines(image, 11, exe)
    headers = [(s, box) for s, box in lines if norm(s) in
               {"freundeadden", "freundehinzufugen", "addfriends"}]
    if len(headers) != 1:
        return "NICHT EINDEUTIG: Überschrift 'Freunde adden' nicht genau einmal gefunden.", lines
    _, head = headers[0]
    start = head[3] + 1
    ends = [box[1] for s, box in lines if box[1] > start and norm(s) in
            {"orte", "places", "beliebteaccounts", "popularaccounts", "topergebnisse",
             "topresults", "konntestdukennen", "könntestdukennen", "stories", "spotlight"}]
    if section=="Top-Ergebnisse" and not ends:
        raise Stop("Unklare Grenze des Abschnitts Top-Ergebnisse.")
    end = min(ends) if ends else h
    if end - start < 15:
        return "NICHT EINDEUTIG: Suchbereich ist zu klein.", lines
    # Linker Textbereich der Suchergebnis-Karten; rechts sitzende Buttons bleiben getrennt.
    left, right = int(w * .20), int(w * .67)
    sub = image.crop((left, start, right, end))
    section_lines = ocr_lines(sub, 6, exe, scale=5)
    matched = [s for s, box in section_lines if user_norm(s) == user_norm(target)]
    trace = lines + [("Freunde adden / " + s,
                      (box[0]+left, box[1]+start, box[2]+left, box[3]+start))
                     for s, box in section_lines]
    if len(matched) == 1:
        return "MÖGLICHER TREFFER unter 'Freunde adden': " + target + "\nBitte den Nutzernamen visuell bestätigen. Keine Aktion ausgeführt.", trace
    if len(matched) > 1:
        return "NICHT EINDEUTIG: Nutzername mehrfach erkannt. Keine Aktion ausgeführt.", trace
    return "KEIN EXAKTER OCR-TREFFER unter 'Freunde adden'. Keine Aktion ausgeführt.", trace

def report(image, target):
    result, trace = analyse(image, target, engine())
    logging.info("Prüfung: %s | Bild: %sx%s | %s", target, *image.size, result.replace("\n", " | "))
    for s, box in trace:
        logging.info("OCR %r @ %s", s, box)
    return result, trace


PENDING = BASE / "in_pruefung.txt"
class Stop(RuntimeError):
    pass

def collect_protected(path):
    raw = path.read_text(encoding="utf-8-sig")
    protected = {n.casefold() for n in local_list()}
    for heading in ("Freunde", "Geblockte Nutzer", "Gelöschte Freunde",
                    "Ignorierte Snapchatter", "Ausstehende Anfragen"):
        pattern = r"<h[1-6][^>]*>\s*" + re.escape(heading) + r"\s*</h[1-6]>\s*(.*?)</table\s*>"
        found = [m for m in re.finditer(pattern, raw, re.I | re.S) if "<table" in m.group(1).lower()]
        if len(found) != 1:
            raise Stop("Schutzabschnitt nicht eindeutig: " + heading)
        parser = Rows()
        parser.feed(found[0].group(1))
        protected.update(n.casefold() for n in usernames_from_table(parser))
    return protected

def load_queue():
    names = load_names(FRIENDS)
    done = load_done(DONE)
    protected = collect_protected(FRIENDS)
    completed = {n.casefold() for n in done}
    positions = {n.casefold(): i for i,n in enumerate(names)}
    last = next((positions[n.casefold()] for n in reversed(done) if n.casefold() in positions), -1)
    ordered = names[last+1:] + names[:last+1]
    held={n.casefold() for n in reviews()+load_done(PENDING)}
    pending = [n for n in ordered if n.casefold() not in protected | completed | held]
    return pending, names[last] if last >= 0 else "—", len(names), len(completed & set(positions)), len(protected)

def exact_line(lines, label):
    matches = [box for text, box in lines if norm(text) == norm(label)]
    if len(matches) != 1:
        raise Stop("Oberfläche nicht eindeutig: " + label)
    return matches[0]

def center(box):
    return ((box[0]+box[2])//2, (box[1]+box[3])//2)

class NoTarget(Stop):
    pass

def scan_row(image, target, exe, lines=None):
    if lines is None:
        lines=ocr_lines(image,11,exe)
    check_warning(lines)
    w,h=image.size
    allowed={"freundeadden","topergebnisse"}
    boundaries=allowed|{"orte","places","beliebteaccounts","popularaccounts",
        "topresults","stories","spotlight","beste freunde".replace(" ",""),
        "freunde","gruppen","zuletzt","kontakte","vorschläge","abonnements"}
    headers=sorted([(box[1],box[3],norm(text),text) for text,box in lines
                    if box[0]<w*.16 and norm(text) in boundaries])
    matches=[]
    for i,(_,bottom,key,section) in enumerate(headers):
        if key not in allowed: continue
        start=bottom+1
        end=headers[i+1][0] if i+1<len(headers) else h
        if end-start<15: continue
        result=scan_section(image,target,exe,section,start,end)
        if result is not None:
            matches.append(result)
    if len(matches)>1:
        raise Stop("Ziel in mehreren Abschnitten erkannt. Keine Auswahl.")
    if not matches:
        if not headers:
            raise Stop("Keine eindeutige Suchansicht erkannt.")
        raise NoTarget("Kein eindeutiger Treffer für "+target)
    return matches[0]

def scan_section(image,target,exe,section,start,end):
    w,h=image.size
    left,right=int(w*.20),int(w*.67)
    sub=image.crop((left,start,right,end))
    # Mehrere begrenzte Textbereiche: ein sehr hoher, fast leerer Bereich kann
    # Tesseract an der Erkennung einer einzelnen Zeile hindern.
    passes=[]
    band=max(100,int(w*.50))
    step=max(60,int(band*.65))
    for offset in range(0,sub.height,step):
        bottom=min(sub.height,offset+band)
        if bottom-offset<18: break
        tile=sub.crop((0,offset,sub.width,bottom))
        # Leere Teile nicht zur OCR senden.
        gray=tile.convert("L")
        if gray.getextrema()[1]<100: continue
        for mode,scale in ((6,4),(11,4),(6,5)):
            for text,box in ocr_lines(tile,mode,exe,scale):
                translated=(box[0]+left,box[1]+start+offset,box[2]+left,box[3]+start+offset)
                passes.append((text,translated))
        if bottom==sub.height: break
    # Einzelne helle Textzeilen zusätzlich separat lesen. Die Erkennung selbst
    # bleibt exakt; OCR-Ähnlichkeit genügt niemals als Beweis.
    gray=sub.convert("L")
    spans=[]
    top=None
    for yy in range(gray.height):
        count=sum(1 for xx in range(gray.width) if gray.getpixel((xx,yy))>=120)
        if count>=3 and top is None: top=yy
        if count<3 and top is not None:
            if 5<=yy-top<=int(w*.12): spans.append((top,yy))
            top=None
    if top is not None and 5<=gray.height-top<=int(w*.12): spans.append((top,gray.height))
    for y0,y1 in spans:
        y0=max(0,y0-3);y1=min(gray.height,y1+3)
        tile=sub.crop((0,y0,sub.width,y1))
        for text,box in ocr_lines(tile,7,exe,5):
            passes.append((text,(box[0]+left,box[1]+start+y0,box[2]+left,box[3]+start+y0)))
    # Mehrere OCR-Läufe können dieselbe Zeile liefern; nur räumlich getrennte
    # Treffer sind tatsächliche Mehrdeutigkeit.
    # Vor der Mehrfachprüfung nur die zweite Textzeile jeder Karte zulassen.
    def is_username_row(row):
        return any(abs(b[0]-row[0])<w*.045
                   and w*.035<=center(row)[1]-center(b)[1]<=w*.082
                   and b[3]<=row[1]+2
                   and b[3]-b[1]>=max(6,(row[3]-row[1])*.8)
                   for t,b in passes if t.strip())
    matches=[b for text,b in passes if text.strip()==target
             and is_username_row(b)]
    if not matches:
        # Unabhängige Ausschnitte der zweiten Zeile bei verschobenen Fensterrändern.
        for top,bottom in spans:
            if not (w*.015 <= bottom-top <= w*.044): continue
            y0=max(0,top-5)
            y1=min(gray.height,bottom+5)
            for dx in (-.014,.012):
                x0=left+round(w*dx)
                tile=image.crop((x0,start+y0,right,start+y1))
                if tile.convert("L").getextrema()[0]>150: continue
                for text,box in ocr_lines(tile,7,exe,4):
                    absolute=(box[0]+x0,box[1]+start+y0,box[2]+x0,box[3]+start+y0)
                    passes.append((text,absolute))
        matches=[b for text,b in passes if text.strip()==target and is_username_row(b)]
        if not matches:
            logging.info("Kein Treffer für %s in %s, OCR-Zeilen: %r",target,section,
                         list(dict.fromkeys((t,b[1]) for t,b in passes if b[1]<start+w*.65))[:18])
    logging.info("OCR %s (%s): %d Treffer",section,target,len(matches))
    if not matches:
        return None
    groups=[]
    for box in sorted(matches,key=lambda b:center(b)[1]):
        if groups and abs(center(groups[-1][0])[1]-center(box)[1])<=max(6,int(w*.025)):
            groups[-1].append(box)
        else: groups.append([box])
    if len(groups)!=1:
        raise Stop("Nutzername mehrfach unter "+section+": "+target)
    row=groups[0][0]
    # Der Adden-Button steht rechts in derselben Karte; nur ein eindeutig gelesener
    # Button zählt, nie ein gelber Pixel oder ein fremdes Top-Ergebnis.
    y0=max(start,row[1]-int(w*.13)); y1=min(end,row[3]+int(w*.05))
    # Gelben Button ausschließlich rechts neben dem zuvor exakt erkannten
    # Nutzernamen suchen. Farbe lokalisiert den Button, OCR bestätigt das Wort.
    x0=int(w*.60)
    button_region=image.crop((x0,y0,w,y1)).convert("RGB")
    pixels=button_region.load()
    yellow=[]
    for yy in range(button_region.height):
        for xx in range(button_region.width):
            r,g,b=pixels[xx,yy]
            if r>=185 and g>=175 and b<=110 and min(r,g)-b>=70:
                yellow.append((xx,yy))
    if not yellow:
        return row,False
    bx0=min(p[0] for p in yellow);by0=min(p[1] for p in yellow)
    bx1=max(p[0] for p in yellow)+1;by1=max(p[1] for p in yellow)+1
    bw,bh=bx1-bx0,by1-by0
    density=len(yellow)/max(1,bw*bh)
    # Nicht jeder gelbe Pixel bedeutet Adden. Nur eine flächige Schaltfläche zählt.
    if bw<int(w*.12) or bh<13 or density<.40:
        return row,False
    if not by0+y0-3<=center(row)[1]<=by1+y0+5:
        raise Stop("Gelbe Schaltfläche liegt nicht eindeutig auf derselben Nutzerzeile.")
    button=button_region.crop((bx0,by0,bx1,by1))
    label=button.crop((int(bw*.34),int(bh*.14),int(bw*.94),int(bh*.86)))
    recognized=[s for mode in (7,6,11) for s,_ in ocr_lines(label,mode,exe,5)]
    logging.info("OCR Adden-Button (%s): %s",target,recognized)
    if any(norm(s)==norm("Adden") for s in recognized):
        return row,True
    raise Stop("Gelbe Schaltfläche gefunden, Text 'Adden' nicht eindeutig erkannt.")


def isolated_confirmation(image,lines,exe,target):
    import numpy as np
    check_warning(lines)
    w,h=image.size
    white=np.asarray(image.convert("RGB")).min(axis=2)>225
    bright=np.flatnonzero(white.sum(axis=1)>w*.40)
    bands=[band for band in np.split(bright,np.where(np.diff(bright)>1)[0]+1)
           if w*.07<len(band)<w*.23]
    valid=[]
    for band in bands:
        y=int(band[0]); bottom=int(band[-1])+1
        if y<w*.15 or bottom+w*.10>h: continue
        label=image.crop((int(.26*w),y+5,int(.74*w),bottom-5))
        if [norm(t) for t,_ in ocr_lines(label,7,exe,5)]==["entfernen"]:
            valid.append((y,bottom))
    if len(valid)!=1:
        raise Stop("Weißer Entfernen-Button nicht eindeutig erkannt.")
    y,bottom=valid[0]
    accepted=0
    for margin,scale in ((.28,4),(.28,5),(.30,3)):
        title=image.crop((round(.115*w),max(0,y-round(w*margin)),round(.885*w),y-7))
        text=" ".join(" ".join(t.split()) for t,_ in ocr_lines(title,6,exe,scale))
        logging.info("Dialogprüfung %s, Ziel %r, Text %r",scale,target,text)
        parsed=re.fullmatch(r"M[öoé]chtest du ([A-Za-z0-9._-]+) wirklich als Freund entfernen\s*\?",text,re.I)
        if parsed:
            if parsed[1]!=target: raise Stop("Anderer Benutzername in der Bestätigung.")
            accepted+=1
        if accepted>=2: break
    if accepted<2: raise Stop("Benutzername im Dialog nicht zweimal bestätigt.")
    crop=image.crop((int(.25*w),bottom,int(.75*w),min(h,bottom+round(.17*w))))
    exact_line(ocr_lines(crop,6,exe,4),"Abbrechen")
    left=int(.26*w)
    btn=image.crop((left,y+5,w-left,bottom-5))
    b=exact_line(ocr_lines(btn,7,exe,5),"Entfernen")
    return b[0]+left,b[1]+y+5,b[2]+left,b[3]+y+5

def confirmation_box(image, target, exe, lines=None):
    if lines is None:
        lines=ocr_lines(image,11,exe)
    matches=[]
    # Snapchat wraps the confirmation question according to available width.
    # Join only consecutive lines of the question, not search/background text.
    for i,(text,b) in enumerate(lines):
        if not re.match(r"^M[öoé]chtest du\b",text.strip(),re.I):
            continue
        parts=[]
        prior=None
        for j in range(i,min(i+5,len(lines))):
            line,box=lines[j]
            if prior is not None and (box[1]-prior[3]>max(16,int(image.width*.10)) or box[1]<prior[1]):
                break
            parts.append(line.strip())
            prior=box
            joined=" ".join(parts)
            match=re.fullmatch(r"M[öoé]chtest du\s+([A-Za-z0-9._-]+)\s+wirklich\s+als\s+Freund\s+entfernen\??",joined,re.I)
            if match:
                if match[1]!=target:
                    raise Stop("Bestätigung enthält einen anderen Nutzernamen: "+match[1])
                matches.append(box)
                break
    if not matches:
        return isolated_confirmation(image,lines,exe,target)
    if len(matches)!=1:
        raise Stop("Mehrere Bestätigungen erkannt.")
    below=matches[0][3]
    cancel=[b for s,b in lines if norm(s)==norm("Abbrechen") and b[1]>below]
    if len(cancel)!=1:
        raise Stop("Abbrechen-Schaltfläche im Dialog nicht eindeutig.")
    w,h=image.size
    left,right=int(w*.15),int(w*.85)
    crop=image.crop((left,below,right,cancel[0][1]))
    button=exact_line(ocr_lines(crop,6,exe,5),"Entfernen")
    return (button[0]+left,button[1]+below,button[2]+left,button[3]+below)

def check_warning(lines):
    alltext=" ".join(s.casefold() for s,_ in lines)
    if any(x in alltext for x in ("zu viele","try again later","versuche es spater","versuche es später",
                                 "vorübergehend","temporarily","sicherheitseinschränkung","captcha",
                                 "ungewöhnliche aktivität","rate limit","too many","gesperrt")):
        raise Stop("Mögliche Snapchat-Warnung erkannt. Keine weiteren Aktionen.")

LUPEN_BILD = "UklGRkADAABXRUJQVlA4WAoAAAAgAAAAJgAAMAAASUNDUMgBAAAAAAHIAAAAAAQwAABtbnRyUkdCIFhZWiAH4AABAAEAAAAAAABhY3NwAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAQAA9tYAAQAAAADTLQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAlkZXNjAAAA8AAAACRyWFlaAAABFAAAABRnWFlaAAABKAAAABRiWFlaAAABPAAAABR3dHB0AAABUAAAABRyVFJDAAABZAAAAChnVFJDAAABZAAAAChiVFJDAAABZAAAAChjcHJ0AAABjAAAADxtbHVjAAAAAAAAAAEAAAAMZW5VUwAAAAgAAAAcAHMAUgBHAEJYWVogAAAAAAAAb6IAADj1AAADkFhZWiAAAAAAAABimQAAt4UAABjaWFlaIAAAAAAAACSgAAAPhAAAts9YWVogAAAAAAAA9tYAAQAAAADTLXBhcmEAAAAAAAQAAAACZmYAAPKnAAANWQAAE9AAAApbAAAAAAAAAABtbHVjAAAAAAAAAAEAAAAMZW5VUwAAACAAAAAcAEcAbwBvAGcAbABlACAASQBuAGMALgAgADIAMAAxADZWUDggUgEAAJAJAJ0BKicAMQA+bS6VRqQiIiEqu/oAgA2JaQAEQK8YPz57AH8c/sfVVMERUJX4Pl2GErB/+2Al24oDGE1VthjQSeLqaVOVzZN3bCkwU85/t3ZadkAA/v6fdWMa7lDip53r/7z6op/TXYSSyJswZv4LPvKmPEfGP+LbHXsDRcg/6EEGDWU4O5Piy9xAwEjF/w85nj9tdq/+8EZakrcW7QZGfqPKk6CVReryhCcUvpw4KPvmdovv1LMNafJYpPcY/MxOVdQrQBszklO9z93P0MDNXFYOn6XBM20kQkwm8jrSQ3wPpRccYktnqVkgs3HkHwvR/EtXE+K4zag+Crl1/qBVtN5qn9JelOYLEO4+ffhE/cUF7Vr8wu5Cg0x2PEsDQBHWZuNabMnf43y8q/rSy21mlg4yjrkXF77H9id4ZArS+1ipfnvOzCrBQnLcGzoAAAAA"

DOTS='UklGRlQDAABXRUJQVlA4WAoAAAAgAAAANQAAMwAASUNDUMgBAAAAAAHIAAAAAAQwAABtbnRyUkdCIFhZWiAH4AABAAEAAAAAAABhY3NwAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAQAA9tYAAQAAAADTLQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAlkZXNjAAAA8AAAACRyWFlaAAABFAAAABRnWFlaAAABKAAAABRiWFlaAAABPAAAABR3dHB0AAABUAAAABRyVFJDAAABZAAAAChnVFJDAAABZAAAAChiVFJDAAABZAAAAChjcHJ0AAABjAAAADxtbHVjAAAAAAAAAAEAAAAMZW5VUwAAAAgAAAAcAHMAUgBHAEJYWVogAAAAAAAAb6IAADj1AAADkFhZWiAAAAAAAABimQAAt4UAABjaWFlaIAAAAAAAACSgAAAPhAAAts9YWVogAAAAAAAA9tYAAQAAAADTLXBhcmEAAAAAAAQAAAACZmYAAPKnAAANWQAAE9AAAApbAAAAAAAAAABtbHVjAAAAAAAAAAEAAAAMZW5VUwAAACAAAAAcAEcAbwBvAGcAbABlACAASQBuAGMALgAgADIAMAAxADZWUDggZgEAAPAIAJ0BKjYANAA+bTKQRqQjIaEuFJuIgA2JaQAMgraz5g2kPIlCt3D+nZO3ydT3c1/qc9OO0A77VBomfTZD4tMbAt3dMyDXUsJpQUI4RlUAAP78Lb4wb0WnFkrF8O99tPvXYtM/ze/UzQFsnSXiHLghviSMkBN9gMiogYY14pFNsAAVMS12Q37ZBmTrWBp9hzQCqvposkPnGK3rXg5OScIEjPbMC7Ck9hrEPmBz1Ec7oRSVizrWp9sYHnys61wjkV+f/i+AVZuzY95QAsc6r6//VhidBlh/ljLaceyZTagcLpjLpy//Jr12iG37hgt3bMnLCqszkMt+c9Jn4PagU24f/M44ibbL47+n+3gN++lnnX/zMpssq6LuHo6lJkmIQpeEXqaFn81OlE/xkw9Fwh3nb/bQ/Wb3IbXwe7TN4nc7+K6qwfLln+TzsUPOdDJjfy85k561qVE7yQtK3V6RXN7eOc2AAAA='
SWITCH='UklGRlQDAABXRUJQVlA4WAoAAAAgAAAAMgAAJAAASUNDUMgBAAAAAAHIAAAAAAQwAABtbnRyUkdCIFhZWiAH4AABAAEAAAAAAABhY3NwAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAQAA9tYAAQAAAADTLQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAlkZXNjAAAA8AAAACRyWFlaAAABFAAAABRnWFlaAAABKAAAABRiWFlaAAABPAAAABR3dHB0AAABUAAAABRyVFJDAAABZAAAAChnVFJDAAABZAAAAChiVFJDAAABZAAAAChjcHJ0AAABjAAAADxtbHVjAAAAAAAAAAEAAAAMZW5VUwAAAAgAAAAcAHMAUgBHAEJYWVogAAAAAAAAb6IAADj1AAADkFhZWiAAAAAAAABimQAAt4UAABjaWFlaIAAAAAAAACSgAAAPhAAAts9YWVogAAAAAAAA9tYAAQAAAADTLXBhcmEAAAAAAAQAAAACZmYAAPKnAAANWQAAE9AAAApbAAAAAAAAAABtbHVjAAAAAAAAAAEAAAAMZW5VUwAAACAAAAAcAEcAbwBvAGcAbABlACAASQBuAGMALgAgADIAMAAxADZWUDggZgEAAPAIAJ0BKjMAJQA+bSyVRiQioiEtXMkggA2JYgDLWpW4y2hJdSBvKv7ZloCZdLXP4Q+0FsELEIFKQ777reF0csndukWhg3+yYLYQ+hD1FNW4AP7+n01zOUv3u5Ym9IdYt4DcYerKX5hdywMD+Ya4Z2jyOmQjPYVv/WXpN9wycTxVAIxELnDOylBtJcbe9zL2eNMDj43WP06MmxsHOEvRtdinvMxGIjSwcJbMkjyV8EsOElE/36TLLx+Tc20Huwi0VYT+Sn0AzzUV/T8U2QNiPq26px1fVFt6jEEe/BFkxSku5BPe1Pih5FknCd6jnxF62owD2c106Yrqcs4vE7dDC0r2mo6JPZep6hPd94VEXK/HqC/sfitGM8QwHkZ5tW5gPFP/IyNDDnuRQexGKmqETsq2m3pYCCf91rZIf9cw4gF0K+VOrRQ/33fb98VQTVpePqq+QXZ5lF/c6L19WXRpsfz+pAAAAAA='
def locate_loupe(image,pattern=LUPEN_BILD):
    from PIL import Image,ImageOps
    try:
        import numpy as np
    except ImportError:
        raise Stop("Für die Lupen-Erkennung bitte installieren: python -m pip install numpy")
    template=Image.open(io.BytesIO(base64.b64decode(pattern))).convert("L")
    label,box={DOTS:("Drei-Punkte-Menü im Profil",(12,16,44,36)),
               SWITCH:("Blauer Adden-Schalter",(5,5,45,32)),
               LUPEN_BILD:("Lupe in der Suche",(4,10,34,41))}[pattern]
    template=template.crop(box)
    best=0.0
    area=ImageOps.grayscale(image.crop((0,0,image.width,int(image.height*.24))))
    if pattern!=LUPEN_BILD: area=ImageOps.grayscale(image)
    hay=np.array(area,dtype=np.float64)
    hits=[]
    for scale in (1.0,.95,1.05,.90,1.10,.85,1.15,.80,1.20,.75,1.25,1.30,1.35,1.40,1.50):
        size=(max(8,round(template.width*scale)),max(8,round(template.height*scale)))
        t=np.array(template.resize(size,Image.Resampling.LANCZOS),dtype=np.float64)
        if hay.shape[0]<size[1] or hay.shape[1]<size[0]: continue
        th,tw=t.shape
        shape=(hay.shape[0]+th-1,hay.shape[1]+tw-1)
        t=t-t.mean()
        energy=float((t*t).sum())
        if energy<=0: continue
        cross=np.fft.irfft2(np.fft.rfft2(hay,shape,axes=(0,1))*np.fft.rfft2(t[::-1,::-1],shape,axes=(0,1)),shape,axes=(0,1))
        cross=cross[th-1:hay.shape[0],tw-1:hay.shape[1]]
        def windows_sum(arr):
            ii=np.pad(arr.cumsum(0).cumsum(1),((1,0),(1,0)))
            return ii[th:,tw:]-ii[:-th,tw:]-ii[th:,:-tw]+ii[:-th,:-tw]
        sums=windows_sum(hay)
        vari=windows_sum(hay*hay)-sums*sums/(th*tw)
        scores=np.divide(cross,np.sqrt(np.maximum(vari,0)*energy),out=np.zeros_like(cross),where=vari>1e-6)
        # Keep distinct peaks rather than guessing among multiple search icons.
        for _ in range(3):
            y,x=np.unravel_index(scores.argmax(),scores.shape)
            score=float(scores[y,x])
            best=max(best,score)
            if score<.82: break
            hits.append((score,x+size[0]//2,y+size[1]//2))
            scores[max(0,y-size[1]//2):y+size[1]//2+1,max(0,x-size[0]//2):x+size[0]//2+1]=-1
    logging.info("Symbolprüfung %s, Bereich %sx%s, bester Wert %.3f",label,area.width,area.height,best)
    if not hits:
        raise Stop(f"{label} nicht erkannt (Vergleichswert {best:.2f}, mindestens 0.82).")
    hits.sort(reverse=True)
    score,x,y=hits[0]
    if any(v>=score-.06 and (abs(xx-x)>18 or abs(yy-y)>18) for v,xx,yy in hits[1:]):
        raise Stop(f"{label} mehrfach erkannt. Keine Auswahl.")
    logging.info("Symbol bei %s/%s erkannt: %.3f",x,y,score)
    return int(x),int(y)

def search_header(image,ls):
    candidates=[b for text,b in ls if "abbrechen" in text.casefold() and b[1]<image.height*.22]
    if len(candidates)==1:
        return (int(image.width*.28),center(candidates[0])[1])
    # Suchfeld kann schon sichtbar sein, bevor Abbrechen eingeblendet wird.
    placeholders=[b for text,b in ls if norm(text) in {"suchen","qsuchen"} and b[1]<image.height*.22 and b[0]<image.width*.55]
    if len(placeholders)==1:
        return center(placeholders[0])
    return None

def profile_identity(image,ls,target,exe=None):
    import numpy as np
    w,h=image.size
    # Den breiten gelben Snap-Button als Bezugspunkt nehmen.
    pixels=np.asarray(image.convert("RGB"))[:min(h,int(.65*h+.16*w))]
    mask=(pixels[:,:,0]>180)&(pixels[:,:,1]>168)&(pixels[:,:,2]<100)
    ys=np.flatnonzero(mask.sum(axis=1)>w*.49)
    bands=[g for g in np.split(ys,np.where(np.diff(ys)>1)[0]+1)
           if .06*w<=len(g)<=.18*w]
    if len(bands)!=1:
        raise Stop("Gelber Snap-Button im Profil nicht eindeutig erkennbar.")
    top=int(bands[0][0])
    x0=int(np.flatnonzero(mask[int(bands[0][len(bands[0])//2])])[0])
    bandrow=np.flatnonzero(mask[int(bands[0][len(bands[0])//2])])
    w=round((int(bandrow[-1])-x0+1)/.78)
    # Die vollständige Nutzerzeile muss bei der Followerzahl stehen.
    pattern=re.compile(r"([a-zA-Z0-9._-]+)\s+(?:[·•.\-–:|,]\s*)?\d[\d., ]*\s+Follow(?:er|ers)?",re.I)
    reads=[]
    def record(text):
        text=" ".join(text.split())
        match=pattern.fullmatch(text)
        if match: reads.append(match[1])
    for text,box in ls:
        if .056*w<=top-center(box)[1]<=.145*w and .18*w<box[0]<.39*w:
            record(text)
    if exe is None: exe=engine()
    y=top-round(.098*w)
    for scale,margin in ((5,.025),(3,.029),(4,.022)):
        region=(x0+round(.215*w),max(0,y-round(w*margin)),
                min(image.width,x0+round(.75*w)),y+round(w*margin))
        lines=ocr_lines(image.crop(region),7,exe,scale)
        logging.info("Profilprüfung Ziel=%r OCR=%r",target,[t for t,_ in lines])
        if len(lines)==1: record(lines[0][0])
    logging.info("Profilprüfung Ziel=%r gelesene Namen=%r",target,reads)
    if len(reads)<2 or any(name!=target for name in reads):
        raise Stop("Profilname nicht sicher bestätigt. Erwartet: "+target+
                   " | Erkannt: "+(", ".join(sorted(set(reads))) or "keine eindeutige Nutzerzeile"))
    return y

def profile_menu(image,ls,target):
    w,h=image.size
    y=profile_identity(image,ls,target)
    left=int(.76*w)
    x,y=locate_loupe(image.crop((left,0,w,min(y,int(h*.2)))),DOTS)
    return left+x,y

def active_switch(image,ls):
    w,h=image.size
    labels=[b for text,b in ls if text.strip().casefold()=="adden" and b[0]<w*.24]
    if len(labels)!=1:
        raise Stop("Keine eindeutige Adden-Zeile im Profilmenü.")
    cy=center(labels[0])[1]
    left=int(w*.72)
    top=max(0,cy-int(w*.065))
    zone=image.crop((left,top,w,min(h,cy+int(w*.065)))).convert("RGB")
    x,y=locate_loupe(zone,SWITCH)
    if abs(top+y-cy)>max(4,w*.017):
        raise Stop("Schalter liegt nicht in der Adden-Zeile.")
    blue=[(i,j) for i in range(zone.width) for j in range(zone.height)
          if (lambda r,g,b: b>165 and b-r>105 and g-r>50)(*zone.getpixel((i,j)))]
    if len(blue)<80 or sum(i for i,j in blue)/len(blue)<x+3:
        raise Stop("Adden-Schalter nicht eindeutig eingeschaltet.")
    return left+x,top+y

def profile_yes(image,lines,exe,target=None,verified_profile=False):
    # Nur beim vorab verifizierten öffentlichen Profil darf ein Anzeigename erscheinen.
    import numpy as np
    check_warning(lines)
    w,h=image.size
    rows=sorted(((t.strip(),b) for t,b in lines if abs(center(b)[0]-w/2)<w*.13),
                key=lambda item:item[1][1])
    dialogs=[]
    for idx,(title,box) in enumerate(rows):
        if not re.fullmatch(r"Entfernen\s*\?",title,re.I): continue
        parts=[]
        for text,rect in rows[idx+1:idx+7]:
            if rect[1]-box[3]>.65*w: break
            if text.casefold()=="abbrechen": break
            parts.append(text)
            match=re.fullmatch(r"M[öoé]chtest\s+du\s+(.+?)\s+wirklich\s+(?:als\s+Freund\s+)?entfernen\s*\?",
                               " ".join(parts),re.I)
            if match:
                dialogs.append((match[1],rect))
                break
    if len(dialogs)!=1:
        raise Stop("Entfernen-Frage fehlt oder ist mehrdeutig.")
    name,tail=dialogs[0]
    if target is not None and not verified_profile and name!=target:
        raise Stop("Benutzername im Ja-Dialog stimmt nicht mit dem Ziel überein.")
    cancel=[b for t,b in rows if t.casefold()=="abbrechen" and b[1]>tail[3]]
    if len(cancel)!=1: raise Stop("Abbrechen fehlt im Entfernen-Dialog.")
    top,bottom=tail[3],cancel[0][1]
    if not .16*w<bottom-top<.42*w: raise Stop("Abstand der Dialogelemente unerwartet.")
    pix=np.asarray(image.convert("RGB"))[top:bottom]
    white=(pix.min(axis=2)>220)
    ys=np.flatnonzero(white.sum(axis=1)>w*.45)
    bands=[g for g in np.split(ys,np.where(np.diff(ys)>1)[0]+1) if len(g)>=w*.08]
    if len(bands)!=1: raise Stop("Weiße Ja-Schaltfläche nicht eindeutig.")
    band=bands[0]
    left,right=int(.32*w),int(.68*w)
    crop=image.crop((left,top+int(band[0])+4,right,top+int(band[-1])-3))
    text=ocr_lines(crop,7,exe,5)
    if len(text)!=1 or text[0][0].strip().casefold()!="ja":
        raise Stop("Ja-Beschriftung nicht eindeutig.")
    x,y=center(text[0][1])
    if abs(left+x-w/2)>w*.05: raise Stop("Ja-Beschriftung außerhalb der Mitte.")
    return left+x,top+int(band[0])+4+y

def removal_point(image,lines,exe,target,verified_profile=False):
    if any(re.fullmatch(r"Entfernen\s*\?",t.strip(),re.I)
           and any("möchtest du" in x.casefold() or "mochtest du" in x.casefold()
                   for x,r in lines if r[1]>b[1]) for t,b in lines):
        return profile_yes(image,lines,exe,target,verified_profile)
    return center(confirmation_box(image,target,exe,lines))

def removal_menu_point(image, lines, exe):
    # Der Rotkanal hebt rote Menüschrift auf dunklem Hintergrund hervor.
    w,h=image.size
    check_warning(lines)
    heads=[b for t,b in lines if norm(t)=="freundschaftmeldenoderverwalten"]
    start=max(0,heads[0][3]) if len(heads)==1 else max(0,h-round(w*1.25))
    if h-start<round(.25*w): return None
    region=image.getchannel("R").crop((0,start,round(w*.76),h))
    extra=ocr_lines(region,6,exe,4)
    check_warning(extra)
    candidates=lines+[(t,(a,b+start,c,d+start)) for t,(a,b,c,d) in extra]
    def positions(label):
        out=[]
        for text,box in candidates:
            if box[1]<start or box[0]>.25*w: continue
            if " ".join(text.casefold().split())!=label: continue
            x,y=center(box)
            if not any(abs(oy-y)<max(5,.025*w) and abs(ox-x)<.06*w for ox,oy in out):
                out.append((x,y))
        return out
    remove=positions("freund entfernen")
    report=positions("melden")
    block=positions("blockieren")
    logging.info("Menüprüfung: Entfernen=%s Melden=%s Blockieren=%s",remove,report,block)
    if len(remove)!=1 or len(report)!=1: return None
    x,y=remove[0]
    if not .075*w<y-report[0][1]<.28*w: return None
    if block and (len(block)!=1 or block[0][1]>=report[0][1]): return None
    return x,y

def wait_removal_menu(desktop):
    previous=None
    for _ in range(4):
        time.sleep(.45)
        frame,lines=desktop.read()
        point=removal_menu_point(frame,lines,desktop.exe)
        if point and previous and max(abs(a-b) for a,b in zip(point,previous))<=4:
            return point
        previous=point
    raise Stop("Freund entfernen nicht stabil unter Melden erkannt. Kein Klick. Details in debug_snap.log.")

def menu_after_hold(desktop,target):
    previous=None
    for attempt in range(4):
        time.sleep(.45)
        frame,lines=desktop.read()
        w,h=frame.size
        def find(rows):
            return [center(b) for text,b in rows
                    if norm(text)=="freundschaftmeldenoderverwalten" and b[0]<w*.23]
        positions=find(lines)
        labels={norm(text) for text,_ in lines}
        if not positions:
            extra=ocr_lines(frame.crop((0,0,int(w*.88),h)),6,desktop.exe,3)
            check_warning(extra)
            positions=find(extra)
            labels.update(norm(text) for text,_ in extra)
        if len(positions)>1:
            raise Stop("Mehrere Menüpunkte für die Freundschaft erkannt.")
        normal=bool(labels & {"storyeinstellungen","datenschutzeinstellungen",
                            "standorteinstellungen","profilsendenan","einstfurchatubenachr"})
        logging.info("Menüprüfung %s: Verwalten=%s, Einstellungen=%s",attempt+1,positions,normal)
        if positions and normal:
            point=positions[0]
            if previous and max(abs(x-y) for x,y in zip(point,previous))<=4:
                return point,frame,lines
            previous=point
            continue
        previous=None
        if not positions and not normal and any("follow" in text.casefold() for text,_ in lines):
            profile_menu(frame,lines,target)
            return None,frame,lines
    raise Stop("Menü nicht eindeutig erkannt. Weder ein stabiler Verwaltungseintrag noch ein bestätigtes öffentliches Profil war sichtbar.")

class Desktop:
    def __init__(self, exe):
        import pyautogui as pag
        self.pag=pag
        self.exe=exe
        pag.FAILSAFE=True
        active=pag.getActiveWindow()
        if not active or not active.title or "snap cleaner" in active.title.casefold():
            raise Stop("Kein aktives scrcpy-Fenster.")
        self.win=active
        self.last_mouse=pag.position()
        self.rect=(active.left,active.top,active.width,active.height)
        l,t,w,h=self.rect
        sw,sh=pag.size()
        if w<250 or h<400 or l<0 or t<0 or l+w>sw or t+h>sh:
            raise Stop("Das Fenster muss vollständig auf dem Hauptbildschirm sichtbar sein.")
    def guard(self):
        self.pag.failSafeCheck()
        active=self.pag.getActiveWindow()
        if active is None or getattr(active,"_hWnd",active) != getattr(self.win,"_hWnd",self.win) or (active.left,active.top,active.width,active.height)!=self.rect:
            raise Stop("Das aktive Fenster wurde gewechselt oder verschoben.")
        if self.pag.position() != self.last_mouse:
            raise Stop("Manuelle Mausbewegung erkannt. Lauf angehalten.")
    def read(self):
        self.guard()
        image=self.pag.screenshot(region=self.rect).convert("RGB")
        ls=ocr_lines(image,11,self.exe)
        logging.info("OCR Fenster %sx%s: %s", *image.size, ls[:100])
        check_warning(ls)
        return image,ls
    def click(self, point, hold=False):
        self.guard()
        x,y=point
        l,t,w,h=self.rect
        if not 0<=x<w or not 0<=y<h:
            raise Stop("Klickpunkt liegt außerhalb des Fensters.")
        self.pag.moveTo(l+x,t+y)
        self.last_mouse=self.pag.position()
        if hold:
            self.pag.mouseDown()
            try: time.sleep(1.0) # Android-Langdruck, keine Tarnung
            finally: self.pag.mouseUp()
        else: self.pag.click()
    def search(self,target):
        import pyperclip
        image,ls=self.read()
        point=search_header(image,ls)
        if point is None:
            self.click(locate_loupe(image))
            time.sleep(1.0)
            image,ls=self.read()
            point=search_header(image,ls)
            if point is None:
                raise Stop("Nach Lupen-Klick kein eindeutiges Suchfeld sichtbar.")
        self.click(point)
        self.guard()
        pyperclip.copy(target)
        self.pag.hotkey("ctrl","a")
        self.pag.hotkey("ctrl","v")
        time.sleep(2.0) # feste Wartezeit für das Laden der Oberfläche
    def back(self):
        self.guard()
        self.pag.rightClick()  # Standardbelegung von scrcpy: Zurück
        time.sleep(1)
        return self.read()

    def public_profile(self,target,image,ls):
        point=profile_menu(image,ls,target)
        image,ls=self.read()
        if profile_menu(image,ls,target)!=point:
            raise Stop("Profil hat sich vor dem Öffnen des Menüs geändert.")
        self.click(point)
        time.sleep(1)
        menu,labels=self.read()
        switch=active_switch(menu,labels)
        require_export_target(target)
        menu,labels=self.read()
        if active_switch(menu,labels)!=switch:
            raise Stop("Position des Schalters hat sich geändert.")
        with PENDING.open("x",encoding="utf-8") as f:
            f.write(target+"\n")
            f.flush()
            os.fsync(f.fileno())
        self.click(switch)
        time.sleep(1.5)
        image,ls=self.read()
        if any("wirklich" in t.casefold() or t.strip().casefold()=="entfernen?" for t,b in ls):
            def decision(frame,lines):
                return removal_point(frame,lines,self.exe,target,verified_profile=True)
            first=decision(image,ls)
            require_export_target(target)
            if load_done(PENDING)!=[target]: raise Stop("Prüfvermerk hat sich geändert.")
            image,ls=self.read()
            second=decision(image,ls)
            if max(abs(x-y) for x,y in zip(first,second))>2:
                raise Stop("Bestätigung hat sich bewegt.")
            self.click(second)
            logging.info("Profilbestätigung einmal angeklickt für %s",target)
            time.sleep(1.5)
            image,ls=self.read()
            if any("wirklich" in t.casefold() or t.strip().casefold()=="entfernen?" for t,b in ls):
                raise Stop("Dialog bleibt offen. Kein zweiter Klick.")
        if any(t.strip().casefold()=="adden" and b[0]<image.width*.24 for t,b in ls):
            image,ls=self.back()
        if search_header(image,ls) is None:
            profile_identity(image,ls,target,self.exe)
            image,ls=self.back()
        if search_header(image,ls) is None:
            raise Stop("Suche nach Profilwechsel nicht sichtbar. Vorgang zur Prüfung gespeichert.")
        self.search(target)
        image,ls=self.read()
        try:
            _,add=scan_row(image,target,self.exe,ls)
        except NoTarget:
            return "REVIEW"
        return "Adden nach Profilwechsel bestätigt" if add else "REVIEW"

    def remove_one(self,target):
        if target in reviews() or PENDING.exists(): raise Stop("Offener Prüfvermerk.")
        require_export_target(target)
        self.search(target)
        image,ls=self.read()
        try:
            row,add=scan_row(image,target,self.exe,ls)
        except NoTarget:
            logging.info("Zweite Aufnahme für %s ohne erneute Suche",target)
            time.sleep(1.2)
            image,ls=self.read()
            try:
                row,add=scan_row(image,target,self.exe,ls)
            except NoTarget:
                logging.info("Keine passende Nutzerzeile für %s. Bleibt offen.",target)
                return None
        if add:
            logging.info("%s: Bereits als addbar angezeigt, keine Entfernung ausgeführt",target)
            return "Bereits addbar"
        self.click(center(row),hold=True)
        point,image,ls=menu_after_hold(self,target)
        if point is None:
            return self.public_profile(target,image,ls)
        self.click(point)
        self.click(wait_removal_menu(self))
        time.sleep(1.0)
        image,ls=self.read()
        first=removal_point(image,ls,self.exe,target)
        require_export_target(target)
        image,ls=self.read()
        button=removal_point(image,ls,self.exe,target)
        if max(abs(x-y) for x,y in zip(first,button))>2:
            raise Stop("Bestätigung hat sich bewegt.")
        # Vor dem finalen Klick Journal schreiben. Bei unklarer Rückmeldung
        # wird beim Neustart nicht erneut eine Entfernung versucht.
        with PENDING.open("x",encoding="utf-8") as f:
            f.write(target+"\n"); f.flush(); os.fsync(f.fileno())
        self.click(button)
        time.sleep(2.0)
        image,ls=self.read()
        try:
            _,add=scan_row(image,target,self.exe,ls)
        except NoTarget:
            return "REVIEW"
        if not add:
            return "REVIEW"
        return "Adden nach der Entfernung erkannt"

REVIEW=BASE/"nachpruefen.txt"

def recover():
    if not PENDING.exists(): return
    names=load_done(PENDING)
    if len(names)!=1 or names[0] not in load_names(FRIENDS):
        raise Stop("Prüfvermerk unklar. Bitte in_pruefung.txt kontrollieren.")
    name=names[0]
    if name.casefold() not in {n.casefold() for n in load_done(DONE)+load_done(REVIEW)}:
        with REVIEW.open("a+",encoding="utf-8") as f:
            f.seek(0)
            existing=f.read()
            if existing and not existing.endswith("\n"): f.write("\n")
            f.write(name+"\n")
            f.flush()
            os.fsync(f.fileno())
        logging.warning("Zur manuellen Prüfung zurückgestellt: %s", name)
    PENDING.unlink()

def reviews():
    done={n.casefold() for n in load_done(DONE)}
    return [n for n in load_done(REVIEW) if n.casefold() not in done]

def manual(name):
    recover()
    require_export_target(name)
    mark_confirmed(name)
    logging.info("Manuell als entfernt bestätigt: %s",name)

def run(count,progress=lambda *args:None):
    recover()
    queue,last,total,done,_=load_queue()
    progress(total,done,len(queue),last,queue[0] if queue else "—")
    if not queue: return "Keine weiteren Nutzer in der Warteschlange."
    desktop=Desktop(engine())
    completed=0
    skipped=[]
    saved=0
    held=0
    for idx,target in enumerate(queue[:max(0,count-completed)]):
        logging.info("Bearbeitung: %s",target)
        result=desktop.remove_one(target)
        if result=="REVIEW":
            recover()
            held+=1
            progress(total,done+saved,len(queue)-saved-held,last,queue[idx+1] if idx+1<len(queue) else "—")
            continue
        if result is None:
            skipped.append(target)
            progress(total,done+saved,len(queue)-saved-held,last,queue[idx+1] if idx+1<len(queue) else skipped[0])
            continue
        mark_confirmed(target)
        if PENDING.exists():
            PENDING.unlink()
        completed+=1
        saved+=1
        last=target
        progress(total,done+saved,len(queue)-saved-held,target,queue[idx+1] if idx+1<len(queue) else (skipped[0] if skipped else "—"))
        logging.info("%s: %s | Fortschritt gespeichert",target,result)
    return (f"Geprüft: {completed+held+len(skipped)} · Gespeichert: {completed} · Zur Prüfung: {held}\n"
            f"Ohne eindeutigen Treffer: {len(skipped)}" +
            ("\nWeiterhin offen: "+", ".join(skipped[:4]) if skipped else ""))


def gui():
    import tkinter as tk
    from tkinter import messagebox
    root=tk.Tk()
    root.title("Snap Cleaner V36")
    import threading, queue as messaging
    from tkinter import ttk
    events=messaging.Queue()
    root.geometry("610x640")
    busy=False
    def close():
        if busy:
            root.bell()
            return
        root.destroy()
    root.protocol("WM_DELETE_WINDOW",close)
    tk.Label(root,text="Snap Cleaner V36",font=("Segoe UI",18,"bold")).pack(pady=12)
    tk.Label(root,text=os.getenv("SC_STATUS",""),wraplength=550).pack()
    def configure_updates():
        from tkinter import simpledialog
        folder=BASE/"Programm"/"Updatesystem"
        cfg=folder/"quelle.txt"
        url=simpledialog.askstring("Updatequelle","HTTPS-Ordner eines vertrauenswürdigen Herausgebers.\nDie Quelle darf automatisch Programme auf diesem PC ausführen.\nLeer lassen für den lokalen Update-Ordner.",initialvalue=cfg.read_text("utf-8-sig").strip() if cfg.exists() else "https://raw.githubusercontent.com/MaxS7301/snapchat_cleaner/main/",parent=root)
        if url is None: return
        url=url.strip()
        if url:
            if not url.startswith("https://"):
                messagebox.showerror("Updatequelle","Bitte eine HTTPS-Adresse eingeben.")
                return
            if not messagebox.askyesno("Updatequelle",f"Automatische Installation von {url} wirklich erlauben?",default="no"): return
            cfg.write_text(url,encoding="utf-8")
            messagebox.showinfo("Updatequelle","Wird beim nächsten Start geprüft.")
        else:
            cfg.write_text("",encoding="utf-8")
            os.startfile(str(folder/"Updates"))
    tk.Button(root,text="Updatequelle einrichten",command=configure_updates).pack()
    status=tk.StringVar()
    bar=ttk.Progressbar(root,length=440)
    def display(total,done,remaining,last,nxt):
        status.set(f"Zur Prüfung: {len(reviews())}\nGesamt: {total}  |  Bearbeitet: {done}  |  Offen: {remaining}\n"
                   f"Letzter Eintrag: {last}\nNächster Nutzer: {nxt}")
        bar.configure(maximum=max(1,done+remaining),value=done)
    def refresh():
        try:
            recover()
            q,last,total,done,protected=load_queue()
            display(total,done,len(q),last,q[0] if q else "—")
        except Exception as e:
            status.set(str(e))
    tk.Label(root,textvariable=status,wraplength=540,justify="left").pack(pady=10)
    bar.pack(pady=5)
    refresh()
    def correct():
        if busy: return
        from tkinter import simpledialog
        try:
            held=reviews()
            name=simpledialog.askstring("Entfernung nachtragen",
                "Bereits entfernten Nutzernamen exakt eingeben.\n"+
                ("Zur Prüfung: "+", ".join(held[:4]) if held else "Nur lokal speichern, kein Snapchat-Klick."),parent=root)
            if not name or not name.strip(): return
            name=name.strip()
            if messagebox.askyesno("Bestätigen",f"{name} wurde bereits entfernt und soll als erledigt gespeichert werden?"):
                manual(name)
                refresh()
        except Exception as e:
            messagebox.showwarning("Prüfung",str(e))
    tk.Button(root,text="Bereits entfernt – nachtragen",command=correct).pack(pady=5)
    tk.Label(root,text="Anzahl der zu prüfenden Nutzer (inklusive übersprungener):").pack()
    amount=tk.StringVar(value="1")
    tk.Entry(root,textvariable=amount,width=12).pack()
    tk.Label(root,text="Öffne Snapchat in scrcpy. Die Lupe wird bei Bedarf gesucht.\n"
                       "Nach Start hast du 5 Sekunden, um das Fenster zu aktivieren.\n"
                       "Not-Aus: Maus in die linke obere Bildschirmecke bewegen.",
             wraplength=530,justify="left").pack(pady=12)
    def go():
        nonlocal busy
        if busy: return
        try:
            n=int(amount.get())
            if n<1: raise ValueError()
            engine()
        except ValueError:
            messagebox.showerror("Anzahl","Bitte eine positive Anzahl eingeben.");return
        except Exception as e:
            messagebox.showerror("Voraussetzung",str(e));return
        busy=True
        start.configure(state="disabled",text="In 5 Sekunden starten – scrcpy aktivieren")
        reload_button.configure(state="disabled")
        def execute():
            try:
                result=run(n,lambda *values:events.put(("update",values)))
                events.put(("done",result))
            except Exception as e:
                logging.exception("Lauf gestoppt")
                events.put(("error",str(e)))
        def poll():
            nonlocal busy
            while not events.empty():
                kind,data=events.get_nowait()
                if kind=="update":
                    display(*data)
                    continue
                busy=False
                start.configure(state="normal",text="Automatischen Lauf starten")
                reload_button.configure(state="normal")
                refresh()
                if kind=="error": messagebox.showwarning("Sicherheitsstopp",data)
                else: messagebox.showinfo("Fertig",data)
                return
            root.after(100,poll)
        def launch():
            start.configure(text="Lauf aktiv – Mausbewegung stoppt")
            threading.Thread(target=execute,daemon=True).start()
            poll()
        root.after(5000,launch)
    start=tk.Button(root,text="Automatischen Lauf starten",command=go)
    start.pack(pady=10)
    reload_button=tk.Button(root,text="Fortschritt neu laden",command=refresh)
    reload_button.pack()
    root.mainloop()

def main():
    logging.basicConfig(filename=LOG,level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s",encoding="utf-8")
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--queue",action="store_true",help="Nur Fortschritt anzeigen")
    a=p.parse_args()
    if a.queue:
        q,last,total,done,protected=load_queue()
        print(f"Gesamt {total}, verarbeitet {done}, offen {len(q)}, letzter {last}, nächster {q[0] if q else '—'}")
    else:
        gui()

if __name__=="__main__":
    try: main()
    except Exception as e:
        logging.exception("Start fehlgeschlagen")
        try:
            from tkinter import messagebox
            messagebox.showerror("Snap Cleaner V36",str(e))
        except Exception: print(str(e),file=sys.stderr)
        sys.exit(1)
