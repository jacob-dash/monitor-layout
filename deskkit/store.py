"""A helper's saved choices: one JSON file beside the scripts, never left half written."""
import json


def save_json(path, data):
    """Write the file whole: to a temporary file first, which then takes the real one's place in one step, so
    a crash or a second reader never meets half a file."""
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(data, indent=2), encoding='utf-8')
    temporary.replace(path)


def load_json(path):
    """What was saved, or None when there is no file or it cannot be read as JSON."""
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
