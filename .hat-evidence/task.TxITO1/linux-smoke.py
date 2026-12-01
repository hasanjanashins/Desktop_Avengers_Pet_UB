import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

root = Path(sys.argv[1]).resolve()
mode = sys.argv[2]
server = shutil.which('broadwayd')
if not server:
    raise SystemExit('No Broadway server available')

def clean_stop(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=4)
        except subprocess.TimeoutExpired:
            process.kill(); process.wait(timeout=2)

def wait_until(pred, seconds):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        if pred(): return True
        time.sleep(0.03)
    return False

with tempfile.TemporaryDirectory(prefix='dr06.',dir='/tmp/opencode') as d:
    p=Path(d)
    for name in ('runtime','home','foreign-cwd'):
        (p/name).mkdir(mode=0o700)
    env=os.environ.copy()
    for key in ('DISPLAY','WAYLAND_DISPLAY','XAUTHORITY','DBUS_SESSION_BUS_ADDRESS','GTK_MODULES'):
        env.pop(key,None)
    env.update(XDG_RUNTIME_DIR=str(p/'runtime'), HOME=str(p/'home'), XDG_CONFIG_HOME=str(p/'config'),
               XDG_STATE_HOME=str(p/'state'), GDK_BACKEND='broadway', BROADWAY_DISPLAY=':7', NO_AT_BRIDGE='1')
    http=p/'http.sock'
    with (p/'daemon.log').open('wb') as output:
        daemon=subprocess.Popen([server,'--unixsocket',str(http),':7'], env=env, cwd=p/'foreign-cwd', stdout=output, stderr=subprocess.STDOUT)
        try:
            assert wait_until(lambda: http.exists() or daemon.poll() is not None,5) and daemon.poll() is None,(p/'daemon.log').read_text(errors='replace')
            print('Private Broadway server started; no X11/Wayland display or live state paths.')
            result=subprocess.run([sys.executable,'-B','-c',"import gi; gi.require_version('Gtk','3.0'); from gi.repository import Gtk; assert Gtk.init_check()[0]; w=Gtk.Window(); w.show(); w.destroy(); print('GTK init/window check succeeded on the private display.')"],env=env,cwd=p/'foreign-cwd',capture_output=True,text=True,timeout=8)
            print(result.stdout,end=''); assert result.returncode==0,result.stderr
            if mode=='probe':
                raise SystemExit(0)
            for name,args,config in (
                ('defaults',[],None),
                ('configured',['--config','pet.json','--interactive'],dict(animation_speed=2.0,movement_speed=0.5,roaming_enabled=False,reduced_motion=True,interaction_enabled=False)),
            ):
                dest=p/'foreign-cwd'/'pet.json'
                if config is not None:
                    dest.write_text(json.dumps(config),encoding='utf-8')
                    before=dest.read_bytes()
                log=p/f'{name}.log'
                with log.open('wb') as writer:
                    pet=subprocess.Popen([sys.executable,'-B',str(root/'main.py'),'pikachu',*args], env=env,cwd=p/'foreign-cwd',stdout=writer,stderr=subprocess.STDOUT)
                    marker=p/'state'/'poke-deskbuddy'/'pids'/f'pikachu.{pet.pid}.pid'
                    try:
                        assert wait_until(lambda: marker.exists() or pet.poll() is not None,6) and pet.poll() is None,log.read_text(errors='replace')
                        # The release fades complete within one second; remain active over multiple timers.
                        assert not wait_until(lambda: pet.poll() is not None,2),log.read_text(errors='replace')
                    finally:
                        clean_stop(pet)
                out=log.read_text(errors='replace')
                print(f'{name}: spawned pid {pet.pid} in fixture, ran over 2 s, shutdown exit {pet.returncode}')
                assert pet.returncode==0 and 'Traceback' not in out and not marker.exists(),out
                if config is not None: assert dest.read_bytes()==before
                assert not (p/'config').exists()
            assert not any((p/'state').rglob('*.pid'))
        finally:
            clean_stop(daemon)
