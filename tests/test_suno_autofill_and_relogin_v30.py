import os
import sys
import tempfile
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PyQt6.QtCore import QEventLoop, QTimer, QUrl
from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QApplication

from app.account_profile_manager import (
    _clean_desktop_chrome_ua,
    build_isolated_web_profile,
    flush_and_shutdown_sessions,
)
from app.ui.suno_browser_view import SunoBrowserView


# Realistic modern Suno v5/v6 /create DOM testing EVERY tough edge case:
# 1. Starts on Simple mode -> must click Custom
# 2. Instrumental switch starts ON (hiding Lyrics!) -> must turn OFF
# 3. Styles appears BEFORE Lyrics in DOM -> Lyrics must NEVER overwrite Styles
# 4. Lyrics card contains "+ Lyricist" button inside same wrapper
# 5. More Options starts collapsed as a clickable <div> ("Advanced Options")
# 6. ALL 7 More Options controls use diverse real-world Radix/React widgets:
#    - Vocal Gender: "M" / "F" short pill buttons
#    - Max Mode: single [role="switch"]
#    - Personalize (My Taste): single <input type="checkbox">
#    - Duration: Auto / Custom pills
#    - Weirdness: 3-child header (label + info btn + 50%) + Radix [role="slider"] with keydown
#    - Style Influence: <input type="range">
#    - Variety: 9 vertical tick bars
MOCK_SUNO_CREATE_HTML = """<!doctype html>
<html>
<body>
  <div id="mode-tabs">
    <button id="btn-simple" role="tab" aria-selected="true" onclick="setMode('simple')">Simple</button>
    <button id="btn-custom" role="tab" aria-selected="false" onclick="setMode('custom')">Custom</button>
  </div>
  <div id="simple-pane">
    <textarea id="simple-desc" placeholder="Song description"></textarea>
  </div>
  <div id="custom-pane" style="display:none;">
    <div class="styles-card">
      <span>Styles</span>
      <textarea id="ta-styles" placeholder="Enter style of music"></textarea>
    </div>

    <div class="lyrics-card">
      <div class="card-hdr">
        <button id="btn-lyr-acc" aria-expanded="false" onclick="toggleLyr()">Lyrics</button>
        <input id="chk-inst-inner" type="checkbox" style="width:14px;height:14px;" />
        <div id="lyr-mode-tabs">
          <button id="btn-lyr-auto" role="tab" aria-selected="true" onclick="setLyrMode('auto')">Auto</button>
          <button id="btn-lyr-write" role="tab" aria-selected="false" onclick="setLyrMode('write')">Write</button>
        </div>
        <button id="sw-inst" role="switch" aria-checked="true" onclick="toggleInst()">Instrumental</button>
        <button type="button">+ Lyricist</button>
      </div>
      <div id="lyr-body" style="display:none;">
        <textarea id="ta-lyrics" maxlength="5000" style="height:140px;" placeholder=""></textarea>
        <div class="footer-btns"><button type="button">+ Lyricist</button></div>
      </div>
    </div>

    <div id="btn-more" role="button" aria-expanded="false" onclick="toggleMore()">Advanced Options</div>
    <div id="more-body" style="display:none;">
      <label>Exclude Styles</label>
      <input id="inp-exclude" type="text" placeholder="Exclude styles" />
      <label>Song Title (Optional)</label>
      <input id="inp-title" type="text" placeholder="Enter a title" />

      <div class="opt-row" id="row-gender">
        <div><span>Vocal Gender</span><button aria-label="info">i</button></div>
        <button id="btn-gm" class="hover:bg-background/20" style="background:transparent;" onclick="pickGender('Male')">Male</button>
        <button id="btn-gf" class="hover:bg-background/20" style="background:transparent;" onclick="pickGender('Female')">Female</button>
      </div>

      <div class="opt-row" id="row-dur">
        <div><span>Duration</span><button aria-label="info">i</button></div>
        <button id="btn-dur-cust" class="hover:bg-background/20" style="background:transparent;" onclick="pickDur('Custom')">Custom</button>
        <button id="btn-dur-auto" class="hover:bg-background/20" style="background:rgb(44,44,48);" onclick="pickDur('Auto')">Auto</button>
      </div>

      <div class="opt-row" id="row-max">
        <span>Max Mode</span>
        <button id="sw-max" role="switch" aria-checked="false" onclick="toggleMax()"></button>
      </div>

      <div class="opt-row" id="row-pers">
        <span>My Taste</span>
        <input id="chk-pers" type="checkbox" checked />
      </div>

      <div class="opt-row" id="row-weird">
        <div class="hdr3"><span>Weirdness</span><button aria-label="info">i</button><span id="lbl-w">50%</span></div>
        <div data-orientation="horizontal" style="width:200px;height:16px;">
          <span id="sl-weird" role="slider" aria-valuemin="0" aria-valuemax="100" aria-valuenow="50" tabindex="0"></span>
        </div>
      </div>

      <div class="opt-row" id="row-inf">
        <div class="hdr3"><span>Style Influence</span><button aria-label="info">i</button><span>50%</span></div>
        <input id="rng-inf" type="range" min="0" max="100" value="50" />
      </div>

      <div class="opt-row" id="row-var">
        <span>Variety</span>
        <div id="var-ticks">
          <span onclick="window._varTick=0"></span><span onclick="window._varTick=1"></span>
          <span onclick="window._varTick=2"></span><span onclick="window._varTick=3"></span>
          <span onclick="window._varTick=4"></span><span onclick="window._varTick=5"></span>
          <span onclick="window._varTick=6"></span><span onclick="window._varTick=7"></span>
          <span onclick="window._varTick=8"></span>
        </div>
      </div>
    </div>
  </div>
  <script>
    function setMode(m) {
      document.getElementById('btn-simple').setAttribute('aria-selected', m === 'simple' ? 'true' : 'false');
      document.getElementById('btn-custom').setAttribute('aria-selected', m === 'custom' ? 'true' : 'false');
      document.getElementById('simple-pane').style.display = m === 'simple' ? 'block' : 'none';
      document.getElementById('custom-pane').style.display = m === 'custom' ? 'block' : 'none';
    }
    function syncLyrVis() {
      var instOn = document.getElementById('sw-inst').getAttribute('aria-checked') === 'true';
      var accOpen = document.getElementById('btn-lyr-acc').getAttribute('aria-expanded') === 'true';
      var writeOn = document.getElementById('btn-lyr-write').getAttribute('aria-selected') === 'true';
      document.getElementById('lyr-body').style.display = (!instOn && accOpen && writeOn) ? 'block' : 'none';
    }
    function setLyrMode(m) {
      document.getElementById('btn-lyr-auto').setAttribute('aria-selected', m === 'auto' ? 'true' : 'false');
      document.getElementById('btn-lyr-write').setAttribute('aria-selected', m === 'write' ? 'true' : 'false');
      syncLyrVis();
    }
    function toggleInst() {
      var b = document.getElementById('sw-inst');
      var on = b.getAttribute('aria-checked') === 'true';
      b.setAttribute('aria-checked', on ? 'false' : 'true');
      syncLyrVis();
    }
    function toggleLyr() {
      var b = document.getElementById('btn-lyr-acc');
      var open = b.getAttribute('aria-expanded') === 'true';
      b.setAttribute('aria-expanded', open ? 'false' : 'true');
      syncLyrVis();
    }
    function toggleMore() {
      var b = document.getElementById('btn-more');
      var open = b.getAttribute('aria-expanded') === 'true';
      b.setAttribute('aria-expanded', open ? 'false' : 'true');
      document.getElementById('more-body').style.display = open ? 'none' : 'block';
    }
    window._autoClicks = 0;
    function pickGender(g) {
      document.getElementById('btn-gm').style.background = (g === 'Male') ? 'rgb(44,44,48)' : 'transparent';
      document.getElementById('btn-gf').style.background = (g === 'Female') ? 'rgb(44,44,48)' : 'transparent';
      window._pickedGender = g;
    }
    function toggleMax() {
      var b = document.getElementById('sw-max');
      b.setAttribute('aria-checked', b.getAttribute('aria-checked') === 'true' ? 'false' : 'true');
    }
    function pickDur(d) {
      if (d === 'Auto') window._autoClicks++;
      document.getElementById('btn-dur-auto').style.background = (d === 'Auto') ? 'rgb(44,44,48)' : 'transparent';
      document.getElementById('btn-dur-cust').style.background = (d === 'Custom') ? 'rgb(44,44,48)' : 'transparent';
      window._pickedDur = d;
    }
    var slW = document.getElementById('sl-weird');
    slW.addEventListener('keydown', function(e) {
      var v = parseInt(slW.getAttribute('aria-valuenow') || '50', 10);
      if (e.key === 'ArrowRight') v = Math.min(100, v + 1);
      if (e.key === 'ArrowLeft') v = Math.max(0, v - 1);
      slW.setAttribute('aria-valuenow', String(v));
    });
    window._inputEvents = {};
    ['ta-lyrics', 'ta-styles', 'inp-exclude', 'inp-title', 'rng-inf'].forEach(function(id) {
      var el = document.getElementById(id);
      el.addEventListener('input', function() { window._inputEvents[id] = el.value; });
    });
  </script>
</body>
</html>
"""


def test_suno_autofill_and_chrome_ua():
    # 1. Verify desktop Chrome User-Agent strips QtWebEngine/ token
    ua = _clean_desktop_chrome_ua(
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) QtWebEngine/6.11.0 Chrome/134.0.6998.208 Safari/537.36"
    )
    assert "QtWebEngine" not in ua, ua
    assert "Chrome/134" in ua and "Safari/537.36" in ua, ua

    # 2. Real QtWebEngine DOM test of Lyrics + ALL 7 More Options controls
    app = QApplication.instance() or QApplication(sys.argv)
    sb = SunoBrowserView()
    sb.txt_title.setText("Midnight Neon Rain")
    sb.txt_style.setPlainText("Warm Khmer acoustic pop, 92 BPM, intimate human female vocal, Neumann U47")
    sb.txt_lyrics.setPlainText("[Verse 1]\nCity lights reflect in the rain tonight\n[Chorus]\nHold on till the morning light")
    sb.txt_negative.setText("robotic vocals, auto-tune, harsh sibilance")
    # Leave Vocal Gender on 'Auto' -> MUST auto-detect 'Female' from Style/Lyrics automatically!
    sb.combo_vocal_gender.setCurrentText("Auto")
    sb.combo_max_mode.setCurrentText("On")
    sb.combo_personalize.setCurrentText("Off")
    sb.combo_duration.setCurrentText("Auto")
    sb.combo_weirdness.setCurrentText("30%")
    sb.combo_style_inf.setCurrentText("75%")
    sb.combo_variety.setCurrentText("High")

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        profile = build_isolated_web_profile("SMG_AutoFill_UT", Path(td) / "prof", sb)
        assert "QtWebEngine" not in profile.httpUserAgent(), profile.httpUserAgent()
        view = QWebEngineView()
        page = QWebEnginePage(profile, view)
        page.settings().setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
        view.setPage(page)

        loaded = QEventLoop()
        view.loadFinished.connect(lambda _ok: loaded.quit())
        view.setHtml(MOCK_SUNO_CREATE_HTML, QUrl("https://suno.com/create"))
        QTimer.singleShot(5000, loaded.quit)
        loaded.exec()

        def _run_js(code: str):
            res = []
            lp = QEventLoop()
            page.runJavaScript(code, lambda x: (res.append(x), lp.quit()))
            QTimer.singleShot(4000, lp.quit)
            lp.exec()
            return res[0] if res else None

        # Pass 1: Switches Simple -> Custom, turns Instrumental OFF, opens Lyrics + Advanced Options
        js1 = sb._build_autofill_js(mode="all", is_retry=False)
        r1 = str(_run_js(js1) or "")
        assert "__retry__" in r1, f"Expected retry after opening Custom/accordions, got: {r1}"

        # Pass 2: Fills Title, Style, Lyrics, Exclude + ALL 7 More Options controls!
        js2 = sb._build_autofill_js(mode="all", is_retry=True)
        r2 = str(_run_js(js2) or "")
        for tok in ("title", "style", "lyrics", "negative", "gender", "max_mode", "personalize", "duration", "weirdness", "style_inf", "variety"):
            assert tok in r2, f"Missing '{tok}' in autofill result: {r2}"

        state = _run_js("""({
            inputs: window._inputEvents,
            inst: document.getElementById('sw-inst').getAttribute('aria-checked'),
            pickedGender: window._pickedGender || '',
            autoClicks: window._autoClicks || 0,
            maxMode: document.getElementById('sw-max').getAttribute('aria-checked'),
            pers: document.getElementById('chk-pers').checked,
            weird: document.getElementById('sl-weird').getAttribute('aria-valuenow'),
            varTick: window._varTick
        })""")
        assert state["inst"] == "false", state
        assert state["inputs"]["inp-title"] == "Midnight Neon Rain", state
        assert "Warm Khmer acoustic pop" in state["inputs"]["ta-styles"], state
        assert state["inputs"]["ta-lyrics"].count("City lights reflect in the rain tonight") == 1, state
        assert "robotic vocals" in state["inputs"]["inp-exclude"], state
        # Auto-detected Female from style even though combo started on 'Auto' & Tailwind class had 'hover:bg-background'!
        assert state["pickedGender"] == "Female", state
        assert sb.combo_vocal_gender.currentText() == "Female"
        # Duration Auto was already active (rgb(44,44,48)) -> NOT clicked redundantly!
        assert state["autoClicks"] == 0, state
        assert state["maxMode"] == "true", state
        assert state["pers"] is False, state
        assert state["weird"] == "30", state
        assert state["inputs"]["rng-inf"] == "75", state
        assert state["varTick"] in (6, 7), state

        # Also verify Male & Khmer gender auto-detection helper
        assert SunoBrowserView._detect_vocal_gender_from_song("Warm acoustic baritone crooner, 88 BPM") == "Male"
        assert SunoBrowserView._detect_vocal_gender_from_song("Khmer ballad", "[Female Vocal] សំឡេងស្រី") == "Female"
        assert SunoBrowserView._detect_vocal_gender_from_song("Romantic duet male and female vocal") == "Auto"

        flush_and_shutdown_sessions({"ut": {"view": view, "page": page, "profile": profile}}, flush_ms=120)

    return app, sb


MOCK_SUNO_CONTENTEDITABLE_HTML = """<!doctype html>
<html>
<body>
  <div id="custom-root">
    <div class="card">
      <div class="card-title">Lyrics</div>
      <div class="pill-wrap">
        <div><button id="lyr-auto" role="tab" aria-selected="true" onclick="pickLyrTab('auto')">Auto</button></div>
        <div><button id="lyr-write" role="tab" aria-selected="false" onclick="pickLyrTab('write')">Write</button></div>
      </div>
      <div id="ce-wrap" style="display:none;">
        <div id="ce-lyrics" contenteditable="true" role="textbox" aria-multiline="true" data-placeholder="Write some lyrics or leave blank for an instrumental" style="min-height:140px;"></div>
      </div>
    </div>
    <div class="card">
      <span>Styles</span>
      <textarea id="ta-styles-2" maxlength="1000" placeholder="80s synth pop, crisp snare, breathy falsetto"></textarea>
    </div>
    <div>
      <label>Title</label>
      <input id="inp-title-2" type="text" placeholder="Song Title (Optional)" />
    </div>
  </div>
  <script>
    function pickLyrTab(m) {
      document.getElementById('lyr-auto').setAttribute('aria-selected', m === 'auto' ? 'true' : 'false');
      document.getElementById('lyr-write').setAttribute('aria-selected', m === 'write' ? 'true' : 'false');
      document.getElementById('ce-wrap').style.display = (m === 'write') ? 'block' : 'none';
    }
  </script>
</body>
</html>
"""


def test_contenteditable_multiline_and_track_autosave(app, sb):
    from app.config import config_manager

    # Backup real config keys so tests never pollute user workspace state
    has_prev_tracks = "suno_browser_tracks" in config_manager.config
    prev_tracks = config_manager.config.get("suno_browser_tracks")
    has_prev_idx = "suno_browser_active_index" in config_manager.config
    prev_idx = config_manager.config.get("suno_browser_active_index")

    try:
        # 1) ContentEditable multiline + nested Write tab auto-fill test
        sb.txt_title.setText("Winter Boardwalk")
        sb.txt_style.setPlainText("80s Juno-60 synth pads, crisp gated reverb snare, breathy male falsetto")
        sb.txt_lyrics.setPlainText("[Verse 1]\nSunday morning before the kids are out\nStaring at the ceiling with static in my head")

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            profile = build_isolated_web_profile("SMG_CE_UT", Path(td) / "prof_ce", sb)
            view = QWebEngineView()
            page = QWebEnginePage(profile, view)
            page.settings().setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
            view.setPage(page)

            loaded = QEventLoop()
            view.loadFinished.connect(lambda _ok: loaded.quit())
            view.setHtml(MOCK_SUNO_CONTENTEDITABLE_HTML, QUrl("https://suno.com/create"))
            QTimer.singleShot(5000, loaded.quit)
            loaded.exec()

            def _run_js(code: str):
                res = []
                lp = QEventLoop()
                page.runJavaScript(code, lambda x: (res.append(x), lp.quit()))
                QTimer.singleShot(4000, lp.quit)
                lp.exec()
                return res[0] if res else None

            r1 = str(_run_js(sb._build_autofill_js(mode="all", is_retry=False)) or "")
            assert "__retry__" in r1, f"Expected retry after clicking nested Write tab: {r1}"
            r2 = str(_run_js(sb._build_autofill_js(mode="all", is_retry=True)) or "")
            assert "lyrics" in r2 and "style" in r2 and "title" in r2, r2

            ce_state = _run_js("""({
                writeSel: document.getElementById('lyr-write').getAttribute('aria-selected'),
                ceText: document.getElementById('ce-lyrics').innerText || document.getElementById('ce-lyrics').textContent || '',
                ceHtml: document.getElementById('ce-lyrics').innerHTML || '',
                stylesVal: document.getElementById('ta-styles-2').value || '',
                titleVal: document.getElementById('inp-title-2').value || ''
            })""")
            assert ce_state["writeSel"] == "true", ce_state
            assert "Sunday morning before the kids are out" in ce_state["ceText"], ce_state
            assert "Staring at the ceiling with static in my head" in ce_state["ceText"], ce_state
            assert "\n" in ce_state["ceText"] or "<p>" in ce_state["ceHtml"].lower(), ce_state
            assert "80s Juno-60 synth pads" in ce_state["stylesVal"], ce_state
            assert ce_state["titleVal"] == "Winter Boardwalk", ce_state

            flush_and_shutdown_sessions({"ce": {"view": view, "page": page, "profile": profile}}, flush_ms=120)

        # 2) Auto-Save on Track Select + Persistence across restarts
        tracks = [
            {"title": f"Track {i + 1}", "style_prompt": f"Style {i + 1}", "lyrics": f"[Verse 1]\nOrig {i + 1}", "negative_prompt": "auto-tune"}
            for i in range(5)
        ]
        tracks[3]["title"] = "Winter Boardwalk"
        sb.set_tracks(tracks, start_index=3)
        assert sb.current_index == 3
        assert sb.combo_track_select.currentIndex() == 3

        # Edit Track 4 in dock, then switch away via Prev -> track 3 -> track 4
        sb.txt_lyrics.setPlainText("[Verse 1]\nEdited Winter Boardwalk line 1\nEdited line 2")
        sb.txt_style.setPlainText("Edited synthwave boardwalk vibe, 96 BPM")
        sb._prev_track()
        assert sb.current_index == 2
        assert "Orig 3" in sb.txt_lyrics.toPlainText()
        assert "Edited Winter Boardwalk line 1" in tracks[3]["lyrics"]
        assert "Edited synthwave boardwalk vibe" in tracks[3]["style_prompt"]

        # Switch back via direct combo selector and edit Track 4 again before switching to Track 2
        sb.combo_track_select.setCurrentIndex(3)
        assert sb.current_index == 3
        assert "Edited Winter Boardwalk line 1" in sb.txt_lyrics.toPlainText()
        sb.txt_title.setText("Winter Boardwalk (Saved)")
        sb.combo_track_select.setCurrentIndex(1)
        assert sb.current_index == 1
        assert tracks[3]["title"] == "Winter Boardwalk (Saved)"

        # Fresh SunoBrowserView instance must restore saved index & edited track data from config_manager
        sb_reopened = SunoBrowserView()
        assert len(sb_reopened.tracks) == 5, len(sb_reopened.tracks)
        assert sb_reopened.current_index == 1, sb_reopened.current_index
        assert sb_reopened.tracks[3]["title"] == "Winter Boardwalk (Saved)"
        assert "Edited Winter Boardwalk line 1" in sb_reopened.tracks[3]["lyrics"]
    finally:
        if has_prev_tracks:
            config_manager.config["suno_browser_tracks"] = prev_tracks
        else:
            config_manager.config.pop("suno_browser_tracks", None)
        if has_prev_idx:
            config_manager.config["suno_browser_active_index"] = prev_idx
        else:
            config_manager.config.pop("suno_browser_active_index", None)
        config_manager.save()


MOCK_SUNO_SHARED_STYLES_CARD_HTML = """<!doctype html>
<html>
<head><meta charset="utf-8"><title>Create - Suno Shared Styles Card</title></head>
<body>
  <div role="tablist">
    <button role="tab" aria-selected="true">Custom</button>
  </div>
  <section class="lyrics-card">
    <button type="button" data-state="open" aria-expanded="true">Lyrics</button>
    <div id="lyrics-panel">
      <textarea placeholder="Write your lyrics or leave empty"></textarea>
    </div>
  </section>
  <section class="styles-card">
    <button type="button" id="styles-accordion-btn" data-state="closed" aria-expanded="false">Styles</button>
    <div id="styles-body" style="display:none;">
      <textarea id="styles-box" maxlength="200" placeholder="Enter genres, instruments, vocal mood..."></textarea>
      <div class="exclude-row">
        <button type="button" id="exclude-btn" data-state="open">Exclude styles</button>
        <input id="exclude-box" type="text" placeholder="Exclude styles" />
      </div>
    </div>
  </section>
  <section class="title-card">
    <input id="title-box" type="text" placeholder="Song Title (Optional)" />
  </section>
  <script>
    const accBtn = document.getElementById('styles-accordion-btn');
    const bodyEl = document.getElementById('styles-body');
    accBtn.addEventListener('click', () => {
      const open = accBtn.getAttribute('data-state') === 'open';
      accBtn.setAttribute('data-state', open ? 'closed' : 'open');
      accBtn.setAttribute('aria-expanded', open ? 'false' : 'true');
      bodyEl.style.display = open ? 'none' : 'block';
    });
  </script>
</body>
</html>
"""


def test_styles_accordion_and_blank_style_fallback(app, sb):
    """Regression: collapsed Styles accordion sharing card with Exclude styles + empty txt_style extraction."""
    from app.config import config_manager

    has_prev_tracks = "suno_browser_tracks" in config_manager.config
    prev_tracks = config_manager.config.get("suno_browser_tracks")
    has_prev_idx = "suno_browser_active_index" in config_manager.config
    prev_idx = config_manager.config.get("suno_browser_active_index")
    try:
        sb.tracks = [{
            "title": "Khmer Moon",
            "style_prompt": "",
            "lyrics": "[Genre: Khmer Acoustic Pop, Soft Female Vocal, 88 BPM]\n[Verse 1]\nMoonlight falls on the quiet river",
            "negative_prompt": "screaming, harsh autotune",
        }]
        sb.current_index = 0
        sb._load_current_track()

        prepared_style = sb._prepared_style_text()
        assert "Khmer Acoustic Pop" in prepared_style, prepared_style

        # Also verify fallback synthesis when lyrics have no style tag at all and txt_style is cleared
        sb.tracks[0]["style_prompt"] = ""
        sb.txt_style.setPlainText("")
        sb.txt_lyrics.setPlainText("[Verse 1]\nPlain verse without tags")
        fallback_style = sb._prepared_style_text()
        assert len(fallback_style.strip()) >= 8, f"Expected non-empty fallback style, got: {fallback_style!r}"

        # Test shared .styles-card with collapsed data-state="closed" Styles accordion + Exclude styles sibling
        sb.txt_lyrics.setPlainText("[Verse 1]\nMoonlight falls on the quiet river")
        sb.txt_style.setPlainText(prepared_style)
        sb.txt_title.setText("Khmer Moon")
        sb.txt_negative.setText("screaming, harsh autotune")
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            profile = build_isolated_web_profile("SMG_SHARED_UT", Path(td) / "prof_shared", sb)
            view = QWebEngineView()
            page = QWebEnginePage(profile, view)
            page.settings().setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
            view.setPage(page)

            loaded = QEventLoop()
            view.loadFinished.connect(lambda _ok: loaded.quit())
            view.setHtml(MOCK_SUNO_SHARED_STYLES_CARD_HTML, QUrl("https://suno.com/create"))
            QTimer.singleShot(5000, loaded.quit)
            loaded.exec()

            def _run_js(code: str):
                res = []
                lp = QEventLoop()
                page.runJavaScript(code, lambda x: (res.append(x), lp.quit()))
                QTimer.singleShot(4000, lp.quit)
                lp.exec()
                return res[0] if res else None

            r1 = str(_run_js(sb._build_autofill_js(mode="all", is_retry=False)) or "")
            assert "__retry__" in r1, f"Expected retry after expanding Styles accordion: {r1}"
            r2 = str(_run_js(sb._build_autofill_js(mode="all", is_retry=True)) or "")
            assert "style" in r2 and "title" in r2 and "lyrics" in r2, r2

            state = _run_js("""({
                accState: document.getElementById('styles-accordion-btn').getAttribute('data-state'),
                styleVal: document.getElementById('styles-box').value || '',
                negVal: document.getElementById('exclude-box').value || '',
                titleVal: document.getElementById('title-box').value || '',
            })""")
            assert state["accState"] == "open", state
            assert "Khmer Acoustic Pop" in state["styleVal"], state
            assert "screaming" in state["negVal"], state
            assert state["titleVal"] == "Khmer Moon", state

            # Verify smart focused mode injects Style (NOT Lyrics) when Styles box is focused
            _run_js("(() => { const s = document.getElementById('styles-box'); s.value = ''; s.focus(); })()")
            rf = str(_run_js(sb._build_autofill_js(mode="focused")) or "")
            assert rf == "focused_ok", rf
            focused_val = _run_js("document.getElementById('styles-box').value || ''")
            assert "Khmer Acoustic Pop" in focused_val, focused_val

            flush_and_shutdown_sessions({"shared": {"view": view, "page": page, "profile": profile}}, flush_ms=120)

        # Test Suno v5/v6 Radix wrapper data-state="closed" + role="textbox" contenteditable="plaintext-only"
        # + rotating example placeholder (no "style" word in placeholder) + aria-labelledby
        radix_html = """<!doctype html>
<html>
<head><meta charset="utf-8"><title>Suno Radix Styles</title></head>
<body>
  <div role="tablist"><button role="tab" aria-selected="true">Custom</button></div>
  <section>
    <textarea placeholder="Write some lyrics" maxlength="3000"></textarea>
  </section>
  <section id="radix-card" data-state="closed">
    <button type="button" id="radix-btn"><span id="styles-hdr">Styles</span></button>
    <div id="radix-panel" style="display:none;">
      <div id="ce-styles" role="textbox" contenteditable="plaintext-only" aria-labelledby="styles-hdr" data-placeholder="dreamy indie rock, airy female vocals"></div>
    </div>
  </section>
  <script>
    document.getElementById('radix-btn').addEventListener('click', () => {
      const card = document.getElementById('radix-card');
      const open = card.getAttribute('data-state') === 'open';
      card.setAttribute('data-state', open ? 'closed' : 'open');
      document.getElementById('radix-panel').style.display = open ? 'none' : 'block';
    });
  </script>
</body>
</html>"""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td2:
            prof2 = build_isolated_web_profile("SMG_RADIX_UT", Path(td2) / "prof_radix", sb)
            v2 = QWebEngineView()
            p2 = QWebEnginePage(prof2, v2)
            p2.settings().setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
            v2.setPage(p2)

            lp2 = QEventLoop()
            v2.loadFinished.connect(lambda _ok: lp2.quit())
            v2.setHtml(radix_html, QUrl("https://suno.com/create"))
            QTimer.singleShot(5000, lp2.quit)
            lp2.exec()

            def _run_js2(code: str):
                res = []
                lp = QEventLoop()
                p2.runJavaScript(code, lambda x: (res.append(x), lp.quit()))
                QTimer.singleShot(4000, lp.quit)
                lp.exec()
                return res[0] if res else None

            rr1 = str(_run_js2(sb._build_autofill_js(mode="all", is_retry=False)) or "")
            assert "__retry__" in rr1, rr1
            rr2 = str(_run_js2(sb._build_autofill_js(mode="all", is_retry=True)) or "")
            assert "style" in rr2 and "lyrics" in rr2, rr2
            radix_val = str(_run_js2("document.getElementById('ce-styles').innerText || document.getElementById('ce-styles').textContent || ''") or "")
            assert "Khmer Acoustic Pop" in radix_val, radix_val

            flush_and_shutdown_sessions({"radix": {"view": v2, "page": p2, "profile": prof2}}, flush_ms=120)
    finally:
        if has_prev_tracks:
            config_manager.config["suno_browser_tracks"] = prev_tracks
        else:
            config_manager.config.pop("suno_browser_tracks", None)
        if has_prev_idx:
            config_manager.config["suno_browser_active_index"] = prev_idx
        else:
            config_manager.config.pop("suno_browser_active_index", None)
        config_manager.save()


if __name__ == "__main__":
    _app_ref, _sb_ref = test_suno_autofill_and_chrome_ua()
    test_contenteditable_multiline_and_track_autosave(_app_ref, _sb_ref)
    test_styles_accordion_and_blank_style_fallback(_app_ref, _sb_ref)
    print("SUNO_AUTOFILL_AND_RELOGIN_V30_TEST=OK")
    sys.stdout.flush()
    os._exit(0)
