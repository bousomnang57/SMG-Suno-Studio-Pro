"""
Global Select-Only / Anti-Scroll UI Guard for SMG Suno Studio Pro.

Ensures all function & option controls across every studio tab and dialog
require explicit clicking/selection rather than accidental mouse-wheel scrolling:
- QComboBox: blocks mouse-wheel option changes; sets maxVisibleItems=28 so options
  appear in full without tiny popup scrolling.
- QAbstractSpinBox (QSpinBox / QDoubleSpinBox) & QSlider: blocks mouse-wheel edits.
- QTabBar / QTabWidget: blocks mouse-wheel tab switching and disables '< >' tab scroll buttons.
- Forwards blocked wheel events to any enclosing QScrollArea viewport if needed.
"""

from __future__ import annotations

from PyQt6.QtCore import QEvent, QObject, Qt
from PyQt6.QtWidgets import (
    QAbstractScrollArea,
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QScrollArea,
    QSlider,
    QTabBar,
    QTabWidget,
    QWidget,
)


def _find_parent_scroll_area(widget: QWidget) -> QScrollArea | None:
    parent = widget.parentWidget()
    while parent is not None:
        if isinstance(parent, QScrollArea):
            return parent
        parent = parent.parentWidget()
    return None


def configure_select_only_widget(widget: QWidget) -> None:
    """Applies select-only, no-scroll-button configuration to a single widget."""
    if widget is None:
        return
    if isinstance(widget, QComboBox):
        if widget.maxVisibleItems() < 28:
            widget.setMaxVisibleItems(28)
        widget.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    elif isinstance(widget, (QAbstractSpinBox, QSlider)):
        widget.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    elif isinstance(widget, QTabWidget):
        widget.setUsesScrollButtons(False)
    elif isinstance(widget, QTabBar):
        widget.setUsesScrollButtons(False)


def enforce_select_only_on_tree(root: QWidget | None) -> None:
    """Recursively applies select-only configuration to an entire widget hierarchy."""
    if root is None:
        return
    configure_select_only_widget(root)
    for cls in (QComboBox, QAbstractSpinBox, QSlider, QTabWidget, QTabBar):
        for child in root.findChildren(cls):
            configure_select_only_widget(child)


class SelectOnlyEventFilter(QObject):
    """Application-wide event filter blocking mouse-wheel changes on option controls."""

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        etype = event.type()

        if etype in (QEvent.Type.Polish, QEvent.Type.Show) and isinstance(watched, QWidget):
            configure_select_only_widget(watched)
            return False

        if etype == QEvent.Type.Wheel and isinstance(watched, QWidget):
            if isinstance(watched, (QComboBox, QAbstractSpinBox, QSlider, QTabBar)):
                event.ignore()
                parent_scroll = _find_parent_scroll_area(watched)
                if parent_scroll is not None and not isinstance(watched, QAbstractScrollArea):
                    QApplication.sendEvent(parent_scroll.viewport(), event)
                return True

        return super().eventFilter(watched, event)


_GLOBAL_GUARD: SelectOnlyEventFilter | None = None


def install_select_only_guard(app: QApplication | None = None, root: QWidget | None = None) -> SelectOnlyEventFilter:
    """Installs the global select-only event filter once and configures existing widgets."""
    global _GLOBAL_GUARD
    qt_app = app or QApplication.instance()
    if qt_app is not None and _GLOBAL_GUARD is None:
        _GLOBAL_GUARD = SelectOnlyEventFilter(qt_app)
        qt_app.installEventFilter(_GLOBAL_GUARD)
    if root is not None:
        enforce_select_only_on_tree(root)
    return _GLOBAL_GUARD
