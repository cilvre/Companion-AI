"""Create the demo companion "nora" for guide screenshots.

Idempotent. After running, restart the app with
COMPANION_ACTIVE_ID=nora, then run seed_demo.py.
"""
import os, shutil
from pathlib import Path

HOME = Path.home() / ".local/share/companion-ai"
DEF = HOME / "definitions/nora"
DATA = HOME / "companions/nora"
HERE = Path(__file__).resolve().parent

TOML = '''id = "nora"
display_name = "Nora"

[prompt]
file = "prompt.md"

[voice]
provider = "qwen"
name = "op-REPLACE-WITH-YOUR-VOICE-ID"  # any provisioned voice on your TTS service

[voice.canonical]
id = "nora-qwen-friendly-001"
source_provider = "qwen"
source_candidate = "op-REPLACE-WITH-YOUR-VOICE-ID"
source_kind = "cloned"
'''

PROMPT = (HERE / "nora_prompt.md").read_text()

DEF.mkdir(parents=True, exist_ok=True)
DATA.mkdir(parents=True, exist_ok=True)
(DEF / "companion.toml").write_text(TOML)
(DEF / "prompt.md").write_text(PROMPT)
shutil.copy(HERE / "../shots/_demo_portrait.png", DATA / "portrait.png")
print("nora ready at", DEF, "and", DATA)
