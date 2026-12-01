import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

root=Path.cwd(); evidence=Path(sys.argv[1]); stage=sys.argv[2]
actions=[['--list-pets'],['--list-pets','--json'],['--list-pets','--count'],['--check-assets'],['--check-assets','--json'],['--stop']]
with tempfile.TemporaryDirectory(prefix='dr06-headless.',dir='/tmp/opencode') as d:
    home=Path(d); state=home/'state'; config=home/'config'; foreign=home/'cwd'
    env=os.environ.copy()
    for k in ('DISPLAY','WAYLAND_DISPLAY','XAUTHORITY','DBUS_SESSION_BUS_ADDRESS'):
        env.pop(k,None)
    env.update(HOME=str(home), XDG_CONFIG_HOME=str(config), XDG_STATE_HOME=str(state))
    foreign.mkdir(); fixture=config/'poke-deskbuddy'/'config.json'; fixture.parent.mkdir(parents=True); original=b'{ broken JSON \xff'; fixture.write_bytes(original)
    def run(args):
        r=subprocess.run([sys.executable,'-B',str(root/'main.py'),*args],env=env,cwd=foreign,capture_output=True,text=True,timeout=12)
        assert not state.exists() and fixture.read_bytes()==original, args
        assert set(config.rglob('*'))=={fixture.parent,fixture}, args
        return r.returncode,r.stdout,r.stderr
    if stage=='before':
        records=[run(a) for a in actions]
        assert all(rc==0 and err=='' for rc,out,err in records)
        (evidence/'headless-baseline-outputs.json').write_text(json.dumps(records,indent=2))
        print('Captured all six existing headless command outputs.')
    else:
        old=json.loads((evidence/'headless-baseline-outputs.json').read_text())
        for action,expected in zip(actions,old,strict=True):
            assert list(run(action))==expected,action
            assert list(run([*action,'--config',str(fixture)]))==expected,action
        for arg in (['pikachu'],['--all']):
            for params in ([],['--config',str(fixture)]):
                rc,out,err=run([*arg,*params]); assert rc==1 and out=='' and str(fixture) in err and 'configuration' in err.lower(),(arg,params,rc,out,err)
        print('Legacy headless outputs unchanged with malformed implicit and explicit config. Invalid real launch paths refuse single/all without writes or state.')
