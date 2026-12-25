"""A helper's saved choices: one JSON file beside the scripts, never left half written."""
import json
import time


def save_json(path, data):
    """Write the file whole: to a temporary file first, which then takes the real one's place in one step, so
    a crash or a second reader never meets half a file. Windows refuses that step while another program has the
    file open (a backup, a virus scan), which is over in a moment: tried again for a fifth of a second."""
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(data, indent=2), encoding='utf-8')
    for left in reversed(range(10)):
        try:
            temporary.replace(path)
            return
        except PermissionError:
            if not left:
                raise
            time.sleep(0.02)


def load_json(path):
    """What was saved, or None when there is no file or it cannot be read as JSON."""
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
