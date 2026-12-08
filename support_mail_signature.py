"""Display-only branding for public replies from the general help desk."""
import base64
import binascii
import os
from functools import lru_cache

from rich_reply import mail_html

# Only server code can add this prefix; the rich-reply sanitizer drops comments.
MARKER = "<!--asit-helpdesk-signature:v1-->"
CID = "asit-helpdesk-signature-v1@amhi.mx"
ADDRESS = "mesadeayuda@amhi.mx"
PORTAL = "https://asit-desk-production.up.railway.app/reportar"


@lru_cache(maxsize=1)
def signature_image():
    """The shared art stays in the deployment config, not in the public repo."""
    encoded = os.getenv("ASIT_HELPDESK_SIGNATURE_PNG", "").strip()
    if not encoded or len(encoded) > 136536:
        return None
    try:
        data = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        return None
    if not data.startswith(b"\x89PNG\r\n\x1a\n") or len(data) > 102400:
        return None
    return encoded, data


def content(plain, rich, general):
    """Return Graph body and branding attachment without changing mail routing."""
    requested = bool(rich and rich.startswith(MARKER))
    rendered = rich[len(MARKER):] if requested else rich
    if not (requested and general):
        return {"contentType": "HTML" if rendered else "Text", "content": rendered or plain}, None

    body = rendered or "<div>" + mail_html(plain) + "</div>"
    image = signature_image()
    attachment = None
    graphic = ""
    if image:
        graphic = (
            f'<img src="cid:{CID}" width="600" alt="AMHI · Mesa de Ayuda" '
            'style="display:block;width:100%;max-width:600px;height:auto;border:0">'
        )
        attachment = {"@odata.type": "#microsoft.graph.fileAttachment",
                      "name": "ASIT-DESK-Mesa-de-Ayuda.png", "contentType": "image/png",
                      "isInline": True, "contentId": CID, "contentBytes": image[0]}

    footer = (
        '<div style="margin-top:18px;border-top:2px solid #00838f;padding-top:12px;'
        'font:14px Arial,sans-serif;color:#293a38">'
        + graphic
        + '<div style="margin-top:8px"><strong>Mesa de Ayuda · AMHI</strong></div>'
        f'<div style="margin-top:6px"><a href="mailto:{ADDRESS}" style="color:#006a73">'
        f'&#9993; Correo: {ADDRESS}</a></div>'
        f'<div style="margin-top:6px"><a href="{PORTAL}" style="color:#006a73">'
        '&#127760; Portal ASIT DESK: reportar o consultar</a></div></div>'
    )
    return {"contentType": "HTML", "content": body + footer}, attachment


def is_signature_image(data):
    """Do not turn an echoed copy of our own footer into a ticket attachment."""
    image = signature_image()
    return image is not None and data == image[1]
