import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np
import soundfile as sf
from PyQt6.QtCore import QEventLoop, QTimer, QUrl
from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QApplication

from app.distro_packager import (
    DistroAutoFillBuilder,
    auto_detect_release_metadata,
    detect_explicit_lyrics,
    find_sibling_cover_art,
    format_store_compliant_title,
    generate_store_cover_3000,
    recommend_album_track_order,
)
from app.ui.distro_upload_view import DistroUploadView


TUNECORE_ARTWORK_HTML = """<!doctype html>
<html>
<head><meta charset="utf-8"><title>TuneCore Upload Artwork</title></head>
<body style="background:#0a0a0c;color:#fff;font-family:sans-serif;padding:24px;">
  <h2>Upload Artwork</h2>
  <button id="btn-upload-art" type="button">UPLOAD ARTWORK FILE</button>
  <div id="art-dropzone" role="presentation" style="border:1px dashed #38bdf8;padding:24px;margin-top:12px;">
    <button type="button">COVER ART CREATOR</button>
    <p>Or Customize One of Our Cover Art Templates:</p>
    <input id="tc-art-file" type="file" style="display:none;" />
  </div>
  <div id="upload-status" data-file="" data-size="0" data-event="">idle</div>
  <script>
    window.__dropSeen = false;
    window.__changeSeen = false;
    const fIn = document.getElementById('tc-art-file');
    const dz = document.getElementById('art-dropzone');
    const st = document.getElementById('upload-status');
    fIn.addEventListener('change', () => {
      window.__changeSeen = true;
      const f = fIn.files && fIn.files[0];
      if (f) {
        st.dataset.file = f.name;
        st.dataset.size = String(f.size);
        st.dataset.event = 'change';
        st.textContent = 'UPLOADED:' + f.name;
      }
    });
    dz.addEventListener('drop', (e) => {
      window.__dropSeen = true;
      const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
      if (f && !st.dataset.file) {
        st.dataset.file = f.name;
        st.dataset.size = String(f.size);
        st.dataset.event = 'drop';
      }
    });
  </script>
</body>
</html>
"""


def _wait_ms(app: QApplication, ms: int):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def test_tunecore_artwork_upload_and_picker_resolution():
    app = QApplication.instance() or QApplication(sys.argv)
    view = DistroUploadView()
    view.ensure_session_hydrated()
    view.set_platform("TuneCore")

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        tmp = Path(td)
        wav_p = tmp / "01_Test_Track.wav"
        cov_p = tmp / "Cover_Art_3000x3000.jpg"
        sf.write(str(wav_p), np.zeros((4410, 2), dtype=np.float32), 44100, subtype="PCM_24")
        generate_store_cover_3000(
            title="Neon Angkor",
            artist="SMG Artist",
            style_key="cyberpunk_neon",
            output_path=cov_p,
        )

        # Stage BOTH an audio track AND cover art
        view.tracks = [{"title": "Neon Angkor", "audio_path": str(wav_p), "hook_start_sec": 30, "lyrics": "", "isrc": ""}]
        view.selected_track_idx = 0
        view._set_cover_file(str(cov_p))
        view.chk_auto_attach.setChecked(True)

        # 1. Explicit image MIME -> returns cover art
        assert view._resolve_picker_files_for_mime(["image/jpeg", "image/png"]) == [str(cov_p)]
        # 2. Explicit TIFF/BMP -> returns cover art
        assert view._resolve_picker_files_for_mime([".jpg", ".tif"]) == [str(cov_p)]
        # 3. Explicit audio MIME -> still returns audio WAV (not cover!)
        assert view._resolve_picker_files_for_mime(["audio/wav", ".wav"]) == [str(wav_p)]
        # 4. Empty accept=[] while URL is TuneCore /artwork -> returns cover art (NOT wav!)
        view.txt_url.setText("https://web.tunecore.com/singles/12345/artwork")
        assert view._resolve_picker_files_for_mime([]) == [str(cov_p)]

        # 5. Real QWebEngineView test: inject 3000x3000 Cover JPG into TuneCore Artwork HTML
        prof = QWebEngineProfile(f"tc_cov_test_{os.getpid()}", view)
        web = QWebEngineView()
        page = QWebEnginePage(prof, web)
        web.setPage(page)

        loaded = [False]
        page.loadFinished.connect(lambda ok: loaded.__setitem__(0, bool(ok)))
        page.setHtml(TUNECORE_ARTWORK_HTML, QUrl("https://web.tunecore.com/singles/999/artwork"))
        for _ in range(40):
            app.processEvents()
            if loaded[0]:
                break
            _wait_ms(app, 50)
        assert loaded[0], "Failed to load mock TuneCore Artwork page"

        # Hook `view` directly onto the active test QWebEngineView & page
        view.web_view = web
        view.web_page = page
        view._browser_initialized = True

        # Run build_cover_upload_js via upload_cover_art_to_portal()
        view.upload_cover_art_to_portal(auto_trigger_picker_fallback=True)
        for _ in range(25):
            app.processEvents()
            _wait_ms(app, 40)

        probe_res = {}
        done_probe = [False]

        def _on_probe(val):
            probe_res["val"] = val
            done_probe[0] = True

        page.runJavaScript(
            """(() => ({
                file: document.getElementById('upload-status').dataset.file,
                size: Number(document.getElementById('upload-status').dataset.size || 0),
                event: document.getElementById('upload-status').dataset.event,
                changeSeen: !!window.__changeSeen,
                dropSeen: !!window.__dropSeen,
                acceptAttr: document.getElementById('tc-art-file').getAttribute('accept') || ''
            }))()""",
            _on_probe,
        )
        for _ in range(20):
            app.processEvents()
            if done_probe[0]:
                break
            _wait_ms(app, 30)

        res = probe_res.get("val") or {}
        print("TUNECORE_ARTWORK_DOM_RESULT:", res)
        assert res.get("file") == cov_p.name, res
        assert int(res.get("size", 0)) == cov_p.stat().st_size, res
        assert res.get("changeSeen") is True, res
        assert res.get("dropSeen") is True, res
        assert "image" in res.get("acceptAttr", ""), res

        # 6. Verify Auto-Fill Form also detects TuneCore Artwork Upload target
        af_js = DistroAutoFillBuilder.build_autofill_js("TuneCore", view.build_project_dict())
        af_out = {}
        done_af = [False]
        page.runJavaScript(af_js, lambda v: (af_out.__setitem__("v", v), done_af.__setitem__(0, True)))
        for _ in range(20):
            app.processEvents()
            if done_af[0]:
                break
            _wait_ms(app, 30)
        v = af_out.get("v") or {}
        print("AUTOFILL_ARTWORK_DETECT:", v)
        assert v.get("ok") is True and v.get("hasArtworkTarget") is True, v

        # 7. Verify Mixed-Case Title Fix, Single/Album Sync & Sibling Cover Art Discovery
        assert format_store_compliant_title("01 - midnight IN the RAIN_Mastered_Pro") == "Midnight in the Rain"
        assert format_store_compliant_title("DJ Night IN NYC") == "DJ Night in NYC"
        sib_dir = tmp / "SiblingAlbum"
        sib_dir.mkdir()
        sib_wav = sib_dir / "01_Golden_Horizon_Mastered_24bit.wav"
        sib_cov = sib_dir / "01_Golden_Horizon_Cover.jpg"
        sf.write(str(sib_wav), np.zeros((4410, 2), dtype=np.float32), 44100, subtype="PCM_24")
        generate_store_cover_3000(title="Golden Horizon", artist="SMG", style_key="cyberpunk_neon", output_path=sib_cov)
        assert Path(find_sibling_cover_art(sib_wav)) == sib_cov

        view.cover_path = ""
        view.load_tracks_from_studio(
            [{"title": "01 - golden HORIZON_Mastered", "audio_path": str(sib_wav)}],
            release_mode="single",
        )
        assert view.txt_release_title.text() == "Golden Horizon"
        assert Path(view.cover_path) == sib_cov

        view.set_release_mode("album")
        view.txt_release_title.setText("SMG — Studio Album")
        view.set_release_mode("single")
        assert view.txt_release_title.text() == "Golden Horizon"

        # 8. Verify AI Metadata Auto-Detect (Khmer + Explicit + Genre) & Album Track Sequencer
        assert detect_explicit_lyrics("No bullshit tonight") is True
        assert detect_explicit_lyrics("Dancing in the moonlight") is False
        det_kh = auto_detect_release_metadata(
            [{"title": "រាត្រីស្ងប់", "lyrics": "ស្នេហាក្នុងរាត្រី\nNo bullshit tonight", "audio_path": ""}],
            artist_name="SMG",
        )
        assert det_kh["language"] == "Khmer" and det_kh["explicit"] is True

        view.set_release_mode("album", suppress_placeholder=True)
        view.tracks = [
            {"title": "Slow Rain Whisper (Acoustic)", "lyrics": "quiet rain", "audio_path": ""},
            {"title": "Electric Club Drop", "lyrics": "fire dance party", "audio_path": ""},
            {"title": "Midnight Horizon", "lyrics": "city lights", "audio_path": ""},
        ]
        view.auto_detect_all_release_metadata()
        assert hasattr(view, "btn_ai_meta") and hasattr(view, "btn_auto_order")
        view.auto_order_album_tracks()
        assert view.tracks[-1]["title"] == "Slow Rain Whisper (Acoustic)", view.tracks

        # 9. Verify Real Audio DNA Detection + Suno Sidecar Enrichment + DistroKid Primary/Secondary Genre Card Matching
        from app.distro_packager import enrich_track_sidecar_metadata
        side_dir = tmp / "SidecarSong"
        side_dir.mkdir()
        side_wav = side_dir / "Midnight_Echo.wav"
        t_arr = np.linspace(0, 3.0, 44100 * 3, endpoint=False, dtype=np.float32)
        tone = 0.25 * np.sin(2.0 * np.pi * 220.0 * t_arr)
        sf.write(str(side_wav), np.column_stack([tone, tone]), 44100, subtype="PCM_24")
        (side_dir / "Midnight_Echo.json").write_text(
            '{"title": "Midnight Echo", "tags": "pop ballad, acoustic piano", "lyrics": "[Verse]\\nSoft streetlights fade tonight"}',
            encoding="utf-8",
        )
        view.set_release_mode("single")
        view.import_audio_files([str(side_wav)])
        assert view.combo_genre.currentText() == "Pop", view.combo_genre.currentText()
        assert view.combo_secondary_genre.currentText() == "Singer/Songwriter", view.combo_secondary_genre.currentText()
        det_audio = auto_detect_release_metadata([enrich_track_sidecar_metadata({"audio_path": str(side_wav)})])
        assert det_audio.get("audio_dna") is not None

        dk_html = """<!doctype html><html><body>
        <div class="dk-card"><h3>Primary genre</h3><div class="sub"><select id="g1"><option value="">Select</option><option value="Afrobeat">Afrobeat</option><option value="Pop">Pop</option><option value="Rock">Rock</option></select></div></div>
        <div class="dk-card"><h3>Secondary genre (optional)</h3><div class="sub"><select id="g2"><option value="">Optional</option><option value="Pop">Pop</option><option value="Singer/Songwriter">Singer/Songwriter</option></select></div></div>
        <div class="dk-card"><label for="lang_sel">Language</label><select id="lang_sel"><option value="">Choose</option><option value="English">English</option></select></div>
        </body></html>"""
        dk_loaded = [False]
        def _on_dk_load(ok):
            dk_loaded[0] = bool(ok)
        page.loadFinished.connect(_on_dk_load)
        page.setHtml(dk_html, QUrl("https://distrokid.com/new/"))
        for _ in range(30):
            app.processEvents()
            if dk_loaded[0]:
                break
            _wait_ms(app, 30)
        dk_js = DistroAutoFillBuilder.build_autofill_js("DistroKid", view.build_project_dict())
        dk_out = {}
        done_dk = [False]
        page.runJavaScript(
            dk_js + "; ({pri: document.getElementById('g1').value, sec: document.getElementById('g2').value, lang: document.getElementById('lang_sel').value})",
            lambda v: (dk_out.__setitem__("v", v), done_dk.__setitem__(0, True)),
        )
        # Execute autofill and inspect DOM values
        done_dk2 = [False]
        dk_res = {}
        page.runJavaScript(dk_js, lambda v: (dk_res.__setitem__("r", v), done_dk2.__setitem__(0, True)))
        for _ in range(20):
            app.processEvents()
            if done_dk2[0]:
                break
            _wait_ms(app, 30)
        done_dk3 = [False]
        page.runJavaScript(
            "(() => ({pri: document.getElementById('g1').value, sec: document.getElementById('g2').value, lang: document.getElementById('lang_sel').value}))()",
            lambda v: (dk_out.__setitem__("v", v), done_dk3.__setitem__(0, True)),
        )
        for _ in range(20):
            app.processEvents()
            if done_dk3[0]:
                break
            _wait_ms(app, 30)
        print("DISTROKID_GENRE_CARD_RESULT:", dk_out.get("v"), dk_res.get("r"))
        assert dk_out["v"]["pri"] == "Pop" and dk_out["v"]["sec"] == "Singer/Songwriter", dk_out["v"]
        assert dk_out["v"]["lang"] == "English", dk_out["v"]

        # 10. Verify Default Zero-Text Safe Layout + Khmer Typography Fit + Auto-Sync Studio Cover
        from app.cover_art_generator import COVER_LAYOUT_MODES
        from app.distro_packager import validate_cover_art
        assert COVER_LAYOUT_MODES[0] == "Clean Art Only (No Text)", COVER_LAYOUT_MODES
        kh_cov = tmp / "Khmer_Cover_3000.jpg"
        kh_im = generate_store_cover_3000(
            title="រាត្រីភ្លៀងធ្លាក់ក្នុងទីក្រុងដ៏ស្ងប់ស្ងាត់",
            artist="SMG Studio Artist",
            style_key="khmer_angkor_heritage",
            output_path=kh_cov,
            layout_mode="Classic Centered",
        )
        assert kh_im.size == (3000, 3000) and validate_cover_art(kh_cov)["ok"] is True

        view.combo_cover_layout.setCurrentText("Clean Art Only (No Text)")
        view.txt_release_title.setText("New Release Title Sync")
        view.txt_artist_name.setText("Synced Artist")
        view._generate_3000_cover()
        old_sig = view._studio_cover_meta
        view.txt_release_title.setText("Edited After Cover Render")
        view._sync_studio_cover_to_form()
        assert view._studio_cover_meta != old_sig and view._studio_cover_meta[0] == "Edited After Cover Render"

        print("TUNECORE_COVER_UPLOAD_V32_TEST=OK", flush=True)
        os._exit(0)


if __name__ == "__main__":
    test_tunecore_artwork_upload_and_picker_resolution()
