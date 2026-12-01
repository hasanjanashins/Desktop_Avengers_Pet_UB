import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

class NoDesktopImports:
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'PIL','gi','AppKit','Foundation','Quartz','objc','PyObjCTools','Xlib','cairo','pet_animations','mac_overlay','x11_overlay','main'}:
            raise AssertionError(f'Desktop dependency: {fullname}')

sys.meta_path.insert(0, NoDesktopImports())
sys.path.insert(0, sys.argv[1])
import pet_config

with tempfile.TemporaryDirectory() as d:
    path = Path(d) / 'pet.json'
    data = pet_config.load_config(path)
    assert not path.exists()
    data['animation_speed'] = 1.25
    data['reduced_motion'] = True
    pet_config.save_config(path, data)
    assert pet_config.load_config(path) == data
    original = path.read_bytes()
    replacement = dict(data, movement_speed=2.5)
    error = OSError('forced replace failure after successful save')
    with patch('pet_config.os.replace', side_effect=error):
        try:
            pet_config.save_config(path, replacement)
        except OSError as exc:
            assert exc is error
        else:
            raise AssertionError('replace error did not propagate')
    assert path.read_bytes() == original and pet_config.load_config(path) == data
    assert set(path.parent.iterdir()) == {path}
print('Standalone round trip and preservation of a previously saved valid config passed with site packages disabled and desktop imports blocked.')
