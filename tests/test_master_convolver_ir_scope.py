"""
Regression: a loaded custom Convolver IR must only apply while "Custom .WAV Impulse" is selected.
Before the fix, loading a custom IR once made every built-in preset (SSL / Plate / Hall / Tape)
silently render with that custom file, and Reset did not clear it.
"""
import os
import sys
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from PyQt6.QtWidgets import QApplication


def run():
    app = QApplication.instance() or QApplication(sys.argv)
    from app.ui.main_window import MainWindow

    win = MainWindow()
    mv = win.master_view
    custom_idx = next(i for i in range(mv.combo_convolver_preset.count())
                      if "Custom" in mv.combo_convolver_preset.itemText(i))
    builtin_idx = next(i for i in range(mv.combo_convolver_preset.count())
                       if "Plate" in mv.combo_convolver_preset.itemText(i))

    mv.convolver_ir_path = str(Path(__file__))  # any existing file stands in for a user IR
    mv.combo_convolver_preset.blockSignals(True)

    mv.combo_convolver_preset.setCurrentIndex(custom_idx)
    assert mv._collect_dsp_params()["convolver_ir_path"] == mv.convolver_ir_path
    print("  ✓ Custom preset sends the loaded IR")

    mv.combo_convolver_preset.setCurrentIndex(builtin_idx)
    assert mv._collect_dsp_params()["convolver_ir_path"] == ""
    print("  ✓ Built-in preset ignores a previously loaded custom IR")

    mv.combo_convolver_preset.blockSignals(False)
    mv._reset_all_dsp_controls()
    assert mv.convolver_ir_path == ""
    print("  ✓ Reset clears the custom IR")

    print("CONVOLVER_IR_SCOPE_TEST=OK")
    sys.stdout.flush()
    from PyQt6.QtCore import QUrl
    mv.player.stop()
    mv.player.setSource(QUrl())
    win.distro_view.hook_player.stop()
    win.close()
    app.processEvents()
    os._exit(0)


if __name__ == "__main__":
    run()
