"""Hermes key_cmd hook: read Zuzu's server-side key without duplicating it in YAML."""
import pathlib
import sys

path = pathlib.Path(__file__).resolve().parent / ".env"
key = ""
for line in path.read_text(encoding="utf-8").splitlines():
    name, sep, value = line.partition("=")
    if sep and name.strip() == "OPENUNCENSORED_API_KEY":
        key = value.strip().strip('"').strip("'")
if not key:
    sys.stderr.write("Save an OpenUncensored API key in Zuzu settings first.\n")
    sys.exit(1)
sys.stdout.write(key)
