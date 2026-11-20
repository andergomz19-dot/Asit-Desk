import json
import re
from pathlib import Path

from markupsafe import Markup, escape

PACKS = json.loads(Path(__file__).with_name("emojis.json").read_text(encoding="utf-8"))
LABELS = {key: label for pack in PACKS.values() for key, label in pack}
TOKEN = re.compile(r"(:emoji-([1-4]-[0-9]{1,2}):)")


def render(message):
    parts = []
    end = 0
    for match in TOKEN.finditer(message):
        key = match[2]
        if key not in LABELS:
            continue
        parts.append(escape(message[end:match.start()]))
        parts.append(Markup('<img class="message-emoji" src="/static/emoji-{}.webp" alt="{}">').format(key, LABELS[key]))
        end = match.end()
    parts.append(escape(message[end:]))
    return Markup("").join(parts)
