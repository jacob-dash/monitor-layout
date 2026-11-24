"""Reading from the web the way a browser would, for the helpers that read public pages and feeds."""
import json
import urllib.request

# The feeds answer a browser and turn away anything that says it is a script.
AGENT = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36'


def get(url, headers=None, timeout=10):
    """The body of a page, as bytes. Raises OSError (urllib's errors are OSErrors) when it cannot be had."""
    request = urllib.request.Request(url, headers={'User-Agent': AGENT, **(headers or {})})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def get_json(url, headers=None, timeout=10):
    """The same, read as JSON. Raises ValueError when what came back is not JSON."""
    return json.loads(get(url, headers, timeout))
