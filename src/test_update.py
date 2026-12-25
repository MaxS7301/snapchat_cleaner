from updater import *
from unittest.mock import patch
from tempfile import TemporaryDirectory
with TemporaryDirectory() as d:
    root=Path(d)
    f=root/'Updates'
    (root/'quelle.txt').write_text('')
    assert select(root)[0] is None
    def fixture(v):
        data=b'MZ'+bytes(58)+(64).to_bytes(4,'little')+b'PE\0\0d\x86'+f'# SnapCleaner-x64 V{v}\n'.encode()
        (f/f'SnapCleanerV{v}.exe').write_bytes(data)
        (f/'latest.json').write_text(json.dumps(dict(product='SnapCleaner-x64',version=v,sha256=hashlib.sha256(data).hexdigest())))
    fixture(36)
    assert select(root)[0] is None
    fixture(37)
    new,msg=select(root)
    assert new.is_file() and 'installiert' in msg
    assert select(root)[0]==new
    fixture(35)
    assert select(root)[0]==new
    fixture(38)
    (f/'SnapCleanerV38.exe').write_bytes(b'corrupt')
    p,msg=select(root)
    assert p==new and 'SHA-256' in msg
    (root/'quelle.txt').write_text('https://example.invalid/snap')
    def offline(*a): raise TimeoutError('offline')
    assert select(root,offline)[0]==new
    fixture(39)
    def online(folder,url,name,limit):
        assert source(url)=='https://example.invalid/snap/'
        return (folder/name).read_bytes()
    target,msg=select(root,online)
    assert target!=new and target.is_file()
    with patch.dict(os.environ,dict(LOCALAPPDATA=d,SC_DATA=d,SC_SOURCE=d,SNAP_CLEANER_EXE=str(root/'test.exe'))),patch('updater.select',return_value=(target,msg)),patch('subprocess.call',return_value=0) as call:
        launch()
        assert call.call_args.args[0]==[str(target)] and call.call_args.kwargs['env']['SC_DATA']==d
    for bad in ['http://example.org','https://user@example.org','file:///abc']:
        try: source(bad)
        except ValueError: continue
        raise AssertionError
print('OK')
with TemporaryDirectory() as d,patch.dict(os.environ,LOCALAPPDATA=d):
    src=Path(d)/'alt'
    dst=Path(d)/'Snap Cleaner'
    src.mkdir()
    dst.mkdir()
    (src/'friends.html').write_text('test')
    (src/'erledigt.txt').write_text('alt')
    (src/'in_pruefung.txt').write_text('test')
    (dst/'erledigt.txt').write_text('neu')
    prev=Path(d)/'SnapCleanerV33'
    prev.mkdir()
    (prev/'snap_cleaner.py').write_text("WHITELIST = ['demo_user']")
    with patch('updater.pick',return_value=src/'friends.html'):
        prepare(dst,Path(d))
    assert (dst/'erledigt.txt').read_text()=='neu'
    assert (dst/'in_pruefung.txt').read_text()=='test'
    assert (dst/'schutzliste.txt').read_text().strip()=='demo_user'
    (dst/'erledigt.txt').unlink()
    prepare(dst,src)
    assert (dst/'erledigt.txt').read_text()=='alt'
    (dst/'erledigt.txt').unlink()
    prepare(dst,dst)
    assert (dst/'erledigt.txt').read_bytes()==b''
print('Migration OK')
with patch.dict(os.environ,SC_MIRROR='scrcpy.exe'),patch('time.sleep'),patch('subprocess.Popen') as popen:
    with patch('updater.mirror_window',return_value=True):
        assert open_mirror()
        popen.assert_not_called()
    with patch('updater.mirror_window',side_effect=[False,True]):
        assert open_mirror()
        popen.assert_called_once()
    with patch('updater.mirror_window',return_value=False):
        popen.return_value.poll.return_value=1
        assert not open_mirror()
with patch('updater.open_mirror',side_effect=[False,True]),patch('tkinter.messagebox.askretrycancel',return_value=True) as retry:
    start_mirror()
    retry.assert_called_once()
print('scrcpy OK')
