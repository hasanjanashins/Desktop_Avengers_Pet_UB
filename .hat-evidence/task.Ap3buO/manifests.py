import json
from pathlib import Path

p = Path(__file__).resolve().parent
cases = {
 'A': ('defaults and validation', 'def validate_config(values: object) -> PetConfig:', 39,
       'Implement default_config() -> PetConfig and validate_config(values: object) -> PetConfig. Default returns a fresh dict with animation_speed=1.0, movement_speed=1.0, roaming_enabled=True, reduced_motion=False, interaction_enabled=True. Require dict with exactly these keys. Return a separate dict. For each speed require type(value) in (int, float), converting to float; turn OverflowError into ValueError, then require math.isfinite(result) and result > 0. For each flag require type(value) is bool. Raise ValueError for any invalid structure or value, naming a bad field when applicable. Do not mutate the input. PetConfig is the TypedDict above; math is already imported.',
       '10 fixed validation tests plus all 29 application tests pass. New or extra keys, bool as a speed, nonnumeric types, nonpositive/nonfinite values and overflow all raise ValueError. Keep the three other signatures and blocks untouched.'),
 'B': ('loading', 'def load_config(path: str | os.PathLike[str]) -> PetConfig:', 47,
       'Implement load_config for an explicit str or PathLike path. Open in text mode with encoding="utf-8"; catch FileNotFoundError only while opening and return default_config(). Use a context manager to close the stream. json.load with a small local object_pairs_hook that raises ValueError for duplicate keys; then return validate_config(decoded). JSONDecodeError and UnicodeDecodeError are already ValueError subclasses; let these and other I/O errors propagate. json, default_config and validate_config already exist.',
       '8 fixed loading tests plus all 39 earlier tests pass. No file or directory creation and no defaulting on malformed JSON, decoding failure, invalid shape/values, duplicate keys, or non-missing I/O errors.'),
 'C': ('saving', 'def save_config(path: str | os.PathLike[str], values: object) -> None:', 55,
       'Implement atomic save to an explicit str or PathLike path. Validate values first via validate_config(), then destination=Path(path). In one try block open tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=destination.parent, delete=False) in with, remember stream.name immediately, json.dump(normalized, stream, allow_nan=False), flush, and os.fsync(stream.fileno()). Only after successful close, os.replace(temp_path, destination). On failure before or at replace, attempt os.unlink(temp_path) if created, ignore cleanup OSError so original error is re-raised. No writes to destination until os.replace; no postcommit operations that can fail. No directory creation, locks or global paths. json, os, tempfile, Path and validate_config are already available.',
       '8 fixed saving tests plus all 47 earlier tests pass. Successful round trip and same-directory atomic replacement; invalid input and temp creation/write/fsync/replace failures preserve old bytes and clean up the staged file when possible.'),
}
for letter, (section, sig, count, req, accept) in cases.items():
    data = dict(route='LOCAL_BOUNDED', risk='routine', validation='unittest', target='pet_config.py',
                start=f'# BEGIN task {letter}: {section}', end=f'# END task {letter}: {section}', signature=sig,
                requirement=req + ' Make one edit using the inline exact excerpt, then end with a short final response. Do not reread or run tools after a successful edit; the runner verifies it.', acceptance=accept,
                min_tests=count, model='ollama/qwen3.5:9b', initial_seconds=120, local_seconds=180)
    (p/f'{letter}-manifest.json').write_text(json.dumps(data, indent=2)+'\n')
