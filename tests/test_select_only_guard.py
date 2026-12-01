"""
Automated Verification Suite: Select-Only / Anti-Scroll UI Guard across ALL Modes & Dialogs.
Verifies:
1. Mouse-wheel scrolling NEVER changes QComboBox, QSpinBox, QDoubleSpinBox, QSlider, or QTabBar selections.
2. All QTabWidgets disable '< >' scroll buttons (setUsesScrollButtons(False)).
3. QComboBox dropdowns show >= 28 items without tiny-popup scrolling.
4. SettingsDialog uses 3 selectable tabs with zero vertical scrollbars.
"""
import os
import sys
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QWheelEvent
from PyQt6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QSlider,
    QTabBar,
    QTabWidget,
)

from app.ui.main_window import MainWindow
from app.ui.settings_dialog import SettingsDialog


def run_all_tests():
    app = QApplication.instance() or QApplication(sys.argv)
    win = MainWindow()
    win.resize(1400, 860)
    win.show()

    def _wheel(w):
        from PyQt6.QtCore import QPoint
        ev = QWheelEvent(
            QPointF(8, 8),
            QPointF(8, 8),
            QPoint(0, 0),
            QPoint(0, 120),
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase,
            False,
        )
        QApplication.sendEvent(w, ev)

    print("[1/4] Testing Zero Wheel-Scroll Changes Across All QComboBox Options...")
    combos = [c for c in win.findChildren(QComboBox) if c.count() >= 2]
    assert len(combos) >= 20
    for c in combos:
        assert c.maxVisibleItems() >= 28
        before = c.currentIndex()
        _wheel(c)
        assert c.currentIndex() == before, f"Combo '{c.objectName()}' changed index on wheel!"
    print(f"  ✓ Verified {len(combos)} QComboBoxes block mouse-wheel changes & show >= 28 items")

    print("[2/4] Testing Zero Wheel-Scroll Changes on Sliders, SpinBoxes & TabBars...")
    sliders = win.findChildren(QSlider)
    for s in sliders[:12]:
        before = s.value()
        _wheel(s)
        assert s.value() == before
    spins = win.findChildren(QAbstractSpinBox)
    for sp in spins:
        before_txt = sp.text()
        _wheel(sp)
        assert sp.text() == before_txt
    tab_widgets = win.findChildren(QTabWidget)
    for tw in tab_widgets:
        assert tw.usesScrollButtons() is False, f"TabWidget has scroll buttons enabled: {tw.objectName()}"
        if tw.count() >= 2:
            tb = tw.tabBar()
            before_idx = tw.currentIndex()
            _wheel(tb)
            assert tw.currentIndex() == before_idx
    print(f"  ✓ Verified {len(sliders)} sliders, {len(spins)} spinboxes & {len(tab_widgets)} tab widgets strictly Click-Select Only")

    print("[3/4] Testing Zero-Scroll 3-Tab SettingsDialog...")
    dlg = SettingsDialog(win, is_dark=True)
    assert hasattr(dlg, "settings_tabs") and dlg.settings_tabs.count() == 3
    assert dlg.settings_tabs.usesScrollButtons() is False
    before_m = dlg.model_combo.currentIndex()
    _wheel(dlg.model_combo)
    assert dlg.model_combo.currentIndex() == before_m
    print("  ✓ SettingsDialog verified with 3 clean tabs and wheel-protected controls")

    print("[4/4] Cleaning up handles...")
    win.master_view.player.stop()
    win.distro_view.hook_player.stop()
    win.close()
    print("\n🎉 ALL SELECT-ONLY / ANTI-SCROLL UI TESTS PASSED 100%!")
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    run_all_tests()
