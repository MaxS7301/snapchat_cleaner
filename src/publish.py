from updater import validate, manifest, atomic
from pathlib import Path
import hashlib, json, re, sys
p=Path(sys.argv[1])
v=int(re.fullmatch(r'SnapCleanerV([0-9]+)\.exe',p.name)[1])
data=p.read_bytes()
raw=json.dumps(dict(product='SnapCleaner-x64',version=v,sha256=hashlib.sha256(data).hexdigest())).encode()
validate(data,*manifest(raw))
atomic(p.parent/'latest.json',raw)
