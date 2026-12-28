"""
Line icons for the studio chrome (header, sidebar, toolbars).

One set, one stroke width, drawn on a 24x24 grid and tinted at runtime so every
icon follows the active theme. Usage: ``button.setIcon(line_icon("copy", "#a0a0a8"))``.
"""

from functools import lru_cache

from PyQt6.QtCore import QByteArray, QRectF, Qt
from PyQt6.QtGui import QIcon, QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer

# name -> SVG shapes on a 24x24 grid (stroke only)
_SHAPES = {
    # Studio modes
    "wizard": '<circle cx="6" cy="19" r="2"/><circle cx="18" cy="5" r="2"/><path d="M8 19h7.5a3.5 3.5 0 0 0 0-7h-7a3.5 3.5 0 0 1 0-7H16"/>',
    "editor": '<path d="M4 20h4L19 9a2.8 2.8 0 0 0-4-4L4 16z"/><path d="M13.5 6.5l4 4"/>',
    "visual": '<rect x="4" y="4" width="6.5" height="6.5" rx="1.5"/><rect x="13.5" y="4" width="6.5" height="6.5" rx="1.5"/><rect x="4" y="13.5" width="6.5" height="6.5" rx="1.5"/><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1.5"/>',
    "batch": '<path d="M12 4l8 4-8 4-8-4z"/><path d="M4 12l8 4 8-4"/><path d="M4 16l8 4 8-4"/>',
    "clone": '<path d="M8 4v3c0 4 8 6 8 10v3"/><path d="M16 4v3c0 4-8 6-8 10v3"/><path d="M8.5 6.5h7M8.5 17.5h7"/>',
    "suno": '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17"/><path d="M12 3.5c5 5.2 5 11.800 0 17c-5-5.200-5-11.800 0-17z"/>',
    "master": '<path d="M6 4v8M6 16v4M12 4v3M12 11v9M18 4v9M18 17v3"/><circle cx="6" cy="14" r="2"/><circle cx="12" cy="9" r="2"/><circle cx="18" cy="15" r="2"/>',
    "distro": '<path d="M12 15V4"/><path d="M7.500 8.500L12 4l4.500 4.500"/><path d="M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3"/>',
    # Header and toolbars
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "folder": '<path d="M4 18V6.500A1.500 1.500 0 0 1 5.500 5H9l2.500 3h7A1.500 1.500 0 0 1 20 9.500V18a1.500 1.500 0 0 1-1.500 1.500h-13A1.500 1.500 0 0 1 4 18z"/>',
    "export": '<path d="M13 4h7v7"/><path d="M20 4l-9 9"/><path d="M18 14v4a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4"/>',
    "settings": '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
    "more": '<path d="M5.500 12h.01M12 12h.01M18.500 12h.01" stroke-width="2.600"/>',
    "window": '<rect x="3.500" y="5" width="17" height="14" rx="2"/><path d="M12 12h5.500v4H12z"/>',
    "download": '<path d="M12 4v11"/><path d="M7.500 10.500L12 15l4.500-4.500"/><path d="M4 19.500h16"/>',
    "panel_left": '<rect x="3.500" y="5" width="17" height="14" rx="2"/><path d="M9.500 5v14"/>',
    "panel_right": '<rect x="3.500" y="5" width="17" height="14" rx="2"/><path d="M14.500 5v14"/>',
    "focus": '<path d="M4 9V5.500A1.500 1.500 0 0 1 5.500 4H9M15 4h3.500A1.500 1.500 0 0 1 20 5.500V9M20 15v3.500a1.500 1.500 0 0 1-1.500 1.500H15M9 20H5.500A1.500 1.500 0 0 1 4 18.500V15"/>',
    "copy": '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5.500 15A1.500 1.500 0 0 1 4 13.500v-8A1.500 1.500 0 0 1 5.500 4h8A1.500 1.500 0 0 1 15 5.500"/>',
    "list": '<path d="M9 6.500h11M9 12h11M9 17.500h11M4.500 6.500h.01M4.500 12h.01M4.500 17.500h.01"/>',
    "collapse": '<path d="M12 7l-5 5 5 5M18 7l-5 5 5 5"/>',
    "expand": '<path d="M12 7l5 5-5 5M6 7l5 5-5 5"/>',
    # Editor, Batch and Master
    "tag": '<path d="M4 5.500A1.500 1.500 0 0 1 5.500 4H12l8 8-8 8-8-8z"/><path d="M8.300 8.300h.01" stroke-width="2.400"/>',
    "chord": '<path d="M9 17.500V6l10-2v11.500"/><circle cx="6.500" cy="17.500" r="2.500"/><circle cx="16.500" cy="15.500" r="2.500"/>',
    "tempo": '<path d="M9 4h6l3.500 16h-13z"/><path d="M12 15l5-8"/><path d="M7 15h10"/>',
    "tools": '<path d="M14.500 6.500a4 4 0 0 1 5-1.500l-2.500 2.500 1.500 1.500L21 6.500a4 4 0 0 1-5.500 5L8 19a2.100 2.100 0 0 1-3-3l7.500-7.500"/>',
    "refine": '<path d="M11 4l1.800 5.200L18 11l-5.200 1.800L11 18l-1.800-5.200L4 11l5.200-1.800z"/><path d="M18.500 16v4M16.500 18h4"/>',
    "play": '<path d="M8 5.500v13l10.500-6.500z"/>',
    "pause": '<path d="M8.500 5.500v13M15.500 5.500v13"/>',
    "stop": '<rect x="6.500" y="6.500" width="11" height="11" rx="1.500"/>',
    "close": '<path d="M6 6l12 12M18 6L6 18"/>',
    "audio": '<path d="M4 10v4M8 7v10M12 4v16M16 8v8M20 10.500v3"/>',
    "search": '<circle cx="10.500" cy="10.500" r="6"/><path d="M15 15l5 5"/>',
    "star": '<path d="M12 4l2.400 5.200 5.600.700-4.100 3.900 1 5.600L12 16.700l-4.900 2.700 1-5.600L4 9.900l5.600-.700z"/>',
    "shuffle": '<path d="M4 7h3.500c4 0 5 10 9 10H20"/><path d="M4 17h3.500c1.600 0 2.700-1.600 3.700-3.500M13 10c.9-1.700 2-3 3.500-3H20"/><path d="M17.500 4.500L20 7l-2.500 2.500M17.500 14.500L20 17l-2.500 2.500"/>',
    "reload": '<path d="M19.500 12a7.500 7.500 0 1 1-2.400-5.500"/><path d="M19.500 3.500v4h-4"/>',
    "chevron_up": '<path d="M7 14.500l5-5 5 5"/>',
    "chevron_down": '<path d="M7 9.500l5 5 5-5"/>',
    "eye": '<path d="M3 12c2.500-4.500 5.500-6.500 9-6.500s6.500 2 9 6.500c-2.500 4.500-5.500 6.500-9 6.500s-6.500-2-9-6.500z"/><circle cx="12" cy="12" r="2.600"/>',
    "check": '<path d="M5 12.500l4.500 4.500L19 7.500"/>',
    "trash": '<path d="M4.500 7h15M9.500 7V4.500h5V7M6.500 7l1 12.500h9l1-12.500M10 11v5M14 11v5"/>',
    "grid": '<rect x="4" y="4" width="6.500" height="6.500" rx="1.500"/><rect x="13.500" y="4" width="6.500" height="6.500" rx="1.500"/><rect x="4" y="13.500" width="6.500" height="6.500" rx="1.500"/><rect x="13.500" y="13.500" width="6.500" height="6.500" rx="1.500"/>',
}

_RENDER_PX = 64  # rendered large, scaled down by QIcon so it stays sharp on high-DPI screens


@lru_cache(maxsize=256)
def _pixmap(name: str, color: str, gap: int = 0) -> QPixmap:
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        f'stroke="{color}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">'
        f'{_SHAPES[name]}</svg>'
    )
    pix = QPixmap(_RENDER_PX + gap, _RENDER_PX)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(QByteArray(svg.encode("utf-8"))).render(painter, QRectF(0, 0, _RENDER_PX, _RENDER_PX))
    painter.end()
    return pix


def line_icon(name: str, color: str, checked_color: str | None = None, gap: float = 0) -> QIcon:
    """Icon tinted with ``color``; ``checked_color`` is used while a checkable button is checked.

    ``gap`` adds empty space on the right, as a fraction of the icon size, to separate it from a label.
    """
    space = round(_RENDER_PX * gap)
    icon = QIcon(_pixmap(name, color, space))
    if checked_color:
        icon.addPixmap(_pixmap(name, checked_color, space), QIcon.Mode.Normal, QIcon.State.On)
    return icon
