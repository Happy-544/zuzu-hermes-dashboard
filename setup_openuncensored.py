"""Register the named provider using Hermes' own config parser/runtime environment."""
import datetime
import pathlib
import shutil
import sys
import yaml
from hermes_cli.config import get_hermes_home

root = pathlib.Path(__file__).resolve().parent
config = get_hermes_home() / "config.yaml"
data = yaml.safe_load(config.read_text(encoding="utf-8")) or {}
providers = data.setdefault("providers", {})
entry = providers.setdefault("openuncensored", {})
entry.update({"name": "OpenUncensored", "base_url": "https://api.openuncensored.com/v1",
              "api_mode": "chat_completions", "enabled": True,
              "key_cmd": f'"{sys.executable}" "{root / "openuncensored-key.py"}"'})
if "default_model" not in entry:
    entry["default_model"] = ""
backup = config.with_name("config.yaml.openuncensored-" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S") + ".bak")
shutil.copy2(config, backup)
config.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
print("Registered OpenUncensored in Hermes. Existing default model preserved.")
