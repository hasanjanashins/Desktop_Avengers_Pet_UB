from dataclasses import asdict
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from main import POKEMON
from pet_animations import BehaviorDirector, MotionContext

records=[]
for n,pokemon in enumerate(POKEMON):
    random.seed(20260+n)
    c=MotionContext(x=500.0,y=300.0,min_x=0.0,min_y=0.0,max_x=1024.0,max_y=640.0)
    d=BehaviorDirector(pokemon,c)
    for i in range(450):
        reaction=d.trigger_hover_play() if i%83==4 else None
        pose=d.step()
        records.append([pokemon,i,c.x,c.y,c.behavior,asdict(pose),reaction])
evidence=Path(sys.argv[1]); baseline=evidence/'default-behavior-baseline.json'; text=json.dumps(records,sort_keys=True)
if sys.argv[2]=='before': baseline.write_text(text)
else: assert baseline.read_text()==text, 'Default director movement/poses/hover sequence changed'
print(f'{len(records)} seeded default director ticks: '+('captured' if sys.argv[2]=='before' else 'match pre-integration exactly'))
