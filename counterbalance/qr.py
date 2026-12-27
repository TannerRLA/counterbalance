"""QR codes as inline SVG. segno is optional: without it the callers show the address as text."""
from markupsafe import Markup


def svg(text):
    try:
        import segno
    except ImportError:
        return None
    return Markup(segno.make(text, error="m").svg_inline(scale=1, border=1, omitsize=True, dark="#000000", light="#ffffff"))
