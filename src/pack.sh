set -eu
python - <<'PY'
from pathlib import Path
import json
Path('payload').write_bytes(Path('app.py').read_bytes()+b'\n# SnapCleaner-x64 V36\n')
s=Path('setup.ps1').read_text().replace('UP_SIZE',str(len(Path('updater.py').read_bytes()))).replace('APP_SIZE',str(len(Path('payload').read_bytes())))
assert '"' not in s
Path('command.h').write_text('L'+json.dumps('powershell.exe -NoLogo -NoProfile -Command "'+s+'"'))
PY
gcc -c -mabi=ms -fshort-wchar -O2 -ffreestanding -fno-stack-protector -fno-asynchronous-unwind-tables -fno-ident -mno-red-zone -fpie main.c -o main.o
ld -mi386pep -e entry --subsystem console --image-base 0x400000 -s -o base.exe main.o libk.a
cat base.exe updater.py payload > ../SnapCleanerV36.exe
file ../SnapCleanerV36.exe
objdump -p base.exe | head -76
