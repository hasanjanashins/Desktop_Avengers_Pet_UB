import sys
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, sys.argv[1])
import pet_config

with tempfile.TemporaryDirectory() as tmp:
    dest = Path(tmp) / 'pet.json'
    dest.write_text(pet_config.json.dumps(pet_config.default_config()), encoding='utf-8')
    error = FileNotFoundError('raised after opening')
    for target in ('pet_config.json.load', 'pet_config.validate_config', 'close'):
        if target == 'close':
            handle = MagicMock()
            handle.__enter__.return_value = handle
            handle.read.return_value = dest.read_text(encoding='utf-8')
            handle.__exit__.side_effect = error
            context = patch('builtins.open', return_value=handle)
        else:
            context = patch(target, side_effect=error)
        with context:
            try:
                pet_config.load_config(dest)
            except FileNotFoundError as exc:
                assert exc is error
            else:
                raise AssertionError(f'Defaulted after {target} raised')
    assert pet_config.load_config(Path(tmp) / 'absent.json') == pet_config.default_config()
print('Only a missing open defaults; FileNotFoundError from read, validation and close propagates.')
