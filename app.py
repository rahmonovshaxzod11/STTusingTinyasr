"""
Ovozdan matnga: tinyasr (o'zbek modeli) bilan ishlaydigan lokal sayt.

Ishga tushirish (tinyasr papkasida):
    pip install flask numpy
    python app.py
Keyin brauzerda: http://localhost:5000
"""
import ctypes as C
import gzip
import json
import os
import shutil
import sys
import threading
import time

import numpy as np
from flask import Flask, Response, jsonify, request

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

# tinyasr papkasi (ichida target\release\tinyasr.dll va models\ bo'lishi kerak).
# Standart: app.py turgan papka. Boshqa joyda bo'lsa: set TINYASR_DIR=C:\yo'l\tinyasr
BASE = os.environ.get("TINYASR_DIR") or os.path.dirname(os.path.abspath(__file__))
DLL = os.path.join(BASE, "target", "release", "tinyasr.dll")
if not os.path.exists(DLL):  # Linux / macOS uchun
    for name in ("libtinyasr.so", "libtinyasr.dylib"):
        p = os.path.join(BASE, "target", "release", name)
        if os.path.exists(p):
            DLL = p
M = os.path.join(BASE, "models")
DEFAULT_LANG = "uz-Latn"


def gunzip(name):
    """models/X.gz -> models/X (kutubxona siqilmagan fayl kutadi)."""
    src, dst = os.path.join(M, name + ".gz"), os.path.join(M, name)
    if not os.path.exists(dst):
        with gzip.open(src, "rb") as f, open(dst, "wb") as g:
            shutil.copyfileobj(f, g)
    return dst


lib = C.CDLL(DLL)
P, S = C.c_void_p, C.c_size_t
lib.tinyasr_load_file.restype = P
lib.tinyasr_load_file.argtypes = [C.c_char_p, C.c_char_p, C.c_char_p, S]
lib.tinyasr_set_para_file.restype = C.c_int
lib.tinyasr_set_para_file.argtypes = [P, C.c_char_p, C.c_char_p, S]
lib.tinyasr_set_threads.argtypes = [P, C.c_uint32]
lib.tinyasr_lang_count.restype = C.c_uint32
lib.tinyasr_lang_count.argtypes = [P]
lib.tinyasr_lang.restype = C.c_char_p
lib.tinyasr_lang.argtypes = [P, C.c_uint32]
lib.tinyasr_file_new.restype = P
lib.tinyasr_file_new.argtypes = [P, C.c_char_p, C.c_uint32]
lib.tinyasr_file_push.argtypes = [P, C.POINTER(C.c_float), S]
lib.tinyasr_file_finish.argtypes = [P]
lib.tinyasr_file_next.restype = C.c_char_p
lib.tinyasr_file_next.argtypes = [P]
lib.tinyasr_file_free.argtypes = [P]

print("Model yuklanmoqda...")
err = C.create_string_buffer(512)
model = lib.tinyasr_load_file(
    gunzip("uz.tzf").encode(), gunzip("silero_vad.onnx").encode(), err, len(err)
)
if not model:
    raise SystemExit("Model yuklanmadi: " + err.value.decode())
# Faqat matn kerak: abzatslarga bo'luvchi model (tinypar) yuklanmaydi.
# Threadlar soni: fizik yadrolar taxminan (logik yadrolar / 2). Kerak bo'lsa o'zgartiring:
#   set TINYASR_THREADS=6   (Windows, python app.py dan oldin)
THREADS = int(os.environ.get("TINYASR_THREADS", max(1, min(8, (os.cpu_count() or 2) // 2))))
lib.tinyasr_set_threads(model, THREADS)
print("Threadlar:", THREADS)

LANGS = [lib.tinyasr_lang(model, i).decode() for i in range(lib.tinyasr_lang_count(model))]
print("Tillar:", LANGS)

lock = threading.Lock()  # model bir vaqtda bitta so'rovga xizmat qiladi


def transcribe(pcm, lang, beam):
    # beam: 1 = greedy (eng tez), 0 = standart (beam=4, aniqroq, sekinroq)
    with lock:
        f = lib.tinyasr_file_new(model, lang.encode() if lang else None, beam)
        out = []

        def drain():
            while True:
                r = lib.tinyasr_file_next(f)
                if not r:
                    break
                out.extend(json.loads(r.decode("utf-8")))

        step = 16000 * 5
        for i in range(0, len(pcm), step):
            chunk = np.ascontiguousarray(pcm[i : i + step], dtype=np.float32)
            lib.tinyasr_file_push(f, chunk.ctypes.data_as(C.POINTER(C.c_float)), len(chunk))
            drain()
        lib.tinyasr_file_finish(f)
        drain()
        lib.tinyasr_file_free(f)
        return out


app = Flask(__name__)


@app.get("/")
def index():
    return Response(INDEX_HTML, mimetype="text/html")


@app.get("/api/langs")
def api_langs():
    default = DEFAULT_LANG if DEFAULT_LANG in LANGS else (LANGS[0] if LANGS else "")
    return jsonify({"langs": LANGS, "default": default})


@app.post("/api/transcribe")
def api_transcribe():
    lang = request.args.get("lang", "")
    if lang and lang not in LANGS:
        return jsonify({"error": "Bunday til modelda yo'q: " + lang}), 400
    raw = request.get_data()
    if len(raw) < 4 * 1600:
        return jsonify({"error": "Audio juda qisqa yoki bo'sh."}), 400
    pcm = np.frombuffer(raw[: len(raw) // 4 * 4], dtype=np.float32)
    beam = 1 if request.args.get("beam", "1") == "1" else 0
    t0 = time.time()
    try:
        pieces = transcribe(pcm, lang or None, beam)
    except Exception as e:  # noqa: BLE001
        return jsonify({"error": "Aniqlashda xato: " + str(e)}), 500
    return jsonify(
        {
            "pieces": pieces,
            "audio_seconds": len(pcm) / 16000,
            "took_seconds": time.time() - t0,
        }
    )


INDEX_HTML = r"""<!doctype html>
<html lang="uz">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Ovozdan matnga</title>
<style>
:root{
  --bg:#F2F4F6; --panel:#FFFFFF; --ink:#14202B; --mute:#5B6B7A; --line:#D5DCE3;
  --accent:#2B4BFF; --accent-ink:#FFFFFF; --rec:#D92D3A;
}
@media (prefers-color-scheme: dark){
  :root{ --bg:#0F161D; --panel:#17212B; --ink:#E8EEF3; --mute:#93A3B2; --line:#263341;
         --accent:#7C93FF; --accent-ink:#0F161D; --rec:#FF6B75; }
}
*{box-sizing:border-box}
html,body{margin:0}
body{
  background:var(--bg); color:var(--ink);
  font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
  line-height:1.5; min-height:100vh;
}
main{max-width:720px; margin:0 auto; padding:40px 20px 64px}
h1{font-family:Georgia,"Times New Roman",serif; font-weight:700; font-size:2rem; margin:0 0 4px; letter-spacing:-.01em}
.sub{color:var(--mute); margin:0 0 28px}
.panel{background:var(--panel); border:1px solid var(--line); border-radius:10px; padding:24px}
.row{display:flex; align-items:center; gap:14px; flex-wrap:wrap}
label{font-size:.9rem; color:var(--mute)}
select{
  font:inherit; color:var(--ink); background:var(--bg);
  border:1px solid var(--line); border-radius:6px; padding:8px 10px;
}
.stage{display:flex; flex-direction:column; align-items:center; gap:16px; padding:28px 0 8px}
#rec{
  width:104px; height:104px; border-radius:50%;
  border:3px solid var(--ink); background:transparent; color:var(--ink);
  cursor:pointer; display:grid; place-items:center;
}
#rec .dot{width:38px; height:38px; border-radius:50%; background:var(--rec)}
#rec.on{border-color:var(--rec)}
#rec.on .dot{border-radius:6px; width:34px; height:34px}
#rec:disabled{opacity:.4; cursor:default}
#rec:focus-visible,button:focus-visible,select:focus-visible,.drop:focus-visible{outline:3px solid var(--accent); outline-offset:3px}
canvas{width:100%; max-width:420px; height:56px; display:block}
#timer{font-variant-numeric:tabular-nums; color:var(--mute); min-height:1.5em}
.drop{
  margin-top:20px; border:1.5px dashed var(--line); border-radius:8px; padding:18px;
  text-align:center; color:var(--mute); cursor:pointer;
}
.drop.over{border-color:var(--accent); color:var(--ink)}
.drop u{color:var(--accent)}
#status{margin:20px 0 0; min-height:1.5em; color:var(--mute)}
#status.err{color:var(--rec)}
#result{margin-top:24px; display:none}
#text{
  font-family:Georgia,"Times New Roman",serif; font-size:1.2rem; line-height:1.65;
  white-space:pre-wrap; margin:0 0 16px; max-width:68ch;
}
.actions{display:flex; gap:10px; flex-wrap:wrap}
button.btn{
  font:inherit; cursor:pointer; padding:8px 14px; border-radius:6px;
  border:1px solid var(--line); background:var(--bg); color:var(--ink);
}
button.btn.primary{background:var(--accent); border-color:var(--accent); color:var(--accent-ink)}
details{margin-top:18px; color:var(--mute)}
summary{cursor:pointer}
ol{margin:10px 0 0; padding:0; list-style:none; font-size:.95rem}
li{display:flex; gap:14px; padding:4px 0; border-top:1px solid var(--line)}
li time{flex:0 0 108px; font-variant-numeric:tabular-nums; color:var(--mute)}
li span{color:var(--ink)}
.meta{margin-top:14px; font-size:.85rem; color:var(--mute)}
</style>
</head>
<body>
<main>
  <h1>Ovozdan matnga</h1>
  <p class="sub">Gapiring yoki audio yuklang. Hammasi shu kompyuterda bajariladi, internet kerak emas.</p>

  <section class="panel">
    <div class="row">
      <label for="lang">Til</label>
      <select id="lang"></select>
      <label for="mode">Rejim</label>
      <select id="mode">
        <option value="1" selected>Tezkor</option>
        <option value="0">Aniqroq (sekinroq)</option>
      </select>
    </div>

    <div class="stage">
      <button id="rec" type="button" aria-label="Yozishni boshlash"><span class="dot"></span></button>
      <canvas id="meter" width="840" height="112" aria-hidden="true"></canvas>
      <div id="timer">Yozishni boshlash uchun bosing</div>
    </div>

    <div class="drop" id="drop" tabindex="0" role="button">
      Audio faylni shu yerga tashlang yoki <u>tanlang</u> (mp3, wav, m4a, ogg, webm)
    </div>
    <input id="file" type="file" accept="audio/*,video/*" hidden>

    <p id="status" role="status"></p>

    <div id="result">
      <p id="text"></p>
      <div class="actions">
        <button class="btn primary" id="copy" type="button">Nusxa olish</button>
        <button class="btn" id="save" type="button">.txt sifatida saqlash</button>
      </div>
      <details>
        <summary>Vaqt bilan</summary>
        <ol id="times"></ol>
      </details>
      <div class="meta" id="meta"></div>
    </div>
  </section>
</main>

<script>
const $ = id => document.getElementById(id);
const recBtn = $("rec"), statusEl = $("status"), timerEl = $("timer");
const meter = $("meter"), mctx = meter.getContext("2d");

let mediaRec = null, chunks = [], stream = null, audioCtx = null, analyser = null;
let raf = 0, startedAt = 0, tick = 0, busy = false;

function setStatus(msg, isErr){ statusEl.textContent = msg || ""; statusEl.className = isErr ? "err" : ""; }
function fmt(s){ s = Math.round(s); return String(Math.floor(s/60)).padStart(2,"0")+":"+String(s%60).padStart(2,"0"); }
function css(v){ return getComputedStyle(document.documentElement).getPropertyValue(v).trim(); }

/* ---- tillar ---- */
fetch("/api/langs").then(r => r.json()).then(d => {
  const sel = $("lang");
  const all = document.createElement("option");
  all.value = ""; all.textContent = "Avtomatik (barcha tillar, sekinroq)";
  d.langs.forEach(l => { const o = document.createElement("option"); o.value = l; o.textContent = l; sel.appendChild(o); });
  sel.appendChild(all);
  sel.value = d.default;
}).catch(() => setStatus("Server bilan aloqa yo'q. app.py ishlayaptimi?", true));

/* ---- audio: brauzerda 16 kHz mono ga o'tkazish ---- */
async function toPCM16k(blob){
  const buf = await blob.arrayBuffer();
  const ac = new (window.AudioContext || window.webkitAudioContext)();
  let dec;
  try { dec = await ac.decodeAudioData(buf); }
  finally { ac.close(); }
  const frames = Math.max(1, Math.ceil(dec.duration * 16000));
  const off = new OfflineAudioContext(1, frames, 16000);
  const src = off.createBufferSource();
  src.buffer = dec; src.connect(off.destination); src.start();
  const out = await off.startRendering();
  return out.getChannelData(0);
}

async function process(blob){
  if (busy) return;
  busy = true; recBtn.disabled = true;
  $("result").style.display = "none";
  try{
    setStatus("Audio tayyorlanmoqda...");
    const tPrep = performance.now();
    const pcm = await toPCM16k(blob);
    const prepSeconds = (performance.now() - tPrep) / 1000;
    setStatus("Matnga aylantirilmoqda...");
    const r = await fetch("/api/transcribe?lang=" + encodeURIComponent($("lang").value) + "&beam=" + $("mode").value, {
      method: "POST", body: pcm, headers: {"Content-Type": "application/octet-stream"}
    });
    const d = await r.json();
    if (!r.ok) throw new Error(d.error || "Noma'lum xato");
    d.prep_seconds = prepSeconds;
    show(d);
    setStatus("");
  }catch(e){
    setStatus("Xato: " + (e && e.message ? e.message : e) + ". Boshqa fayl yoki formatni sinab ko'ring.", true);
  }finally{
    busy = false; recBtn.disabled = false;
  }
}

function show(d){
  const text = d.pieces.map(p => p.text).join(" ").trim();
  $("text").textContent = text || "(nutq topilmadi)";
  const ol = $("times"); ol.textContent = "";
  d.pieces.forEach(p => {
    const li = document.createElement("li");
    const t = document.createElement("time");
    t.textContent = p.start.toFixed(2) + " - " + p.end.toFixed(2);
    const s = document.createElement("span"); s.textContent = p.text;
    li.append(t, s); ol.appendChild(li);
  });
  const x = d.took_seconds > 0 ? (d.audio_seconds / d.took_seconds).toFixed(1) : "-";
  $("meta").textContent = "Audio " + d.audio_seconds.toFixed(1) + " s, aniqlash " + d.took_seconds.toFixed(1) +
    " s (" + x + "x real vaqtdan tez), tayyorlash " + (d.prep_seconds || 0).toFixed(1) + " s";
  $("result").style.display = "block";
}

/* ---- mikrofon ---- */
function drawMeter(){
  const w = meter.width, h = meter.height;
  mctx.clearRect(0, 0, w, h);
  if (!analyser) return;
  const data = new Uint8Array(analyser.fftSize);
  analyser.getByteTimeDomainData(data);
  const bars = 48, per = Math.floor(data.length / bars), gap = 6, bw = (w - gap*(bars-1)) / bars;
  mctx.fillStyle = css("--rec");
  for (let i = 0; i < bars; i++){
    let peak = 0;
    for (let j = 0; j < per; j++) peak = Math.max(peak, Math.abs(data[i*per + j] - 128));
    const bh = Math.max(4, (peak / 128) * h);
    mctx.fillRect(i*(bw+gap), (h - bh)/2, bw, bh);
  }
  raf = requestAnimationFrame(drawMeter);
}

async function startRec(){
  try{
    stream = await navigator.mediaDevices.getUserMedia({audio: true});
  }catch(e){
    setStatus("Mikrofonga ruxsat berilmadi. Brauzer manzil qatoridagi ruxsatni yoqing.", true);
    return;
  }
  setStatus("");
  $("result").style.display = "none";
  chunks = [];
  mediaRec = new MediaRecorder(stream);
  mediaRec.ondataavailable = e => { if (e.data.size) chunks.push(e.data); };
  mediaRec.onstop = () => {
    const blob = new Blob(chunks, {type: mediaRec.mimeType || "audio/webm"});
    stream.getTracks().forEach(t => t.stop());
    process(blob);
  };
  audioCtx = new (window.AudioContext || window.webkitAudioContext)();
  analyser = audioCtx.createAnalyser(); analyser.fftSize = 2048;
  audioCtx.createMediaStreamSource(stream).connect(analyser);
  mediaRec.start();
  recBtn.classList.add("on"); recBtn.setAttribute("aria-label", "Yozishni to'xtatish");
  startedAt = Date.now();
  tick = setInterval(() => { timerEl.textContent = "Yozilmoqda " + fmt((Date.now()-startedAt)/1000) + ". To'xtatish uchun bosing"; }, 250);
  drawMeter();
}

function stopRec(){
  if (mediaRec && mediaRec.state !== "inactive") mediaRec.stop();
  recBtn.classList.remove("on"); recBtn.setAttribute("aria-label", "Yozishni boshlash");
  clearInterval(tick); cancelAnimationFrame(raf); analyser = null;
  if (audioCtx) audioCtx.close();
  mctx.clearRect(0, 0, meter.width, meter.height);
  timerEl.textContent = "Yozishni boshlash uchun bosing";
}

recBtn.addEventListener("click", () => {
  if (busy) return;
  (mediaRec && mediaRec.state === "recording") ? stopRec() : startRec();
});

/* ---- fayl yuklash ---- */
const drop = $("drop"), fileIn = $("file");
drop.addEventListener("click", () => fileIn.click());
drop.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fileIn.click(); } });
fileIn.addEventListener("change", () => { if (fileIn.files[0]) process(fileIn.files[0]); fileIn.value = ""; });
["dragenter","dragover"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.add("over"); }));
["dragleave","drop"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.remove("over"); }));
drop.addEventListener("drop", e => { const f = e.dataTransfer.files[0]; if (f) process(f); });

/* ---- natija ---- */
$("copy").addEventListener("click", async () => {
  try { await navigator.clipboard.writeText($("text").textContent); $("copy").textContent = "Nusxa olindi"; }
  catch { $("copy").textContent = "Nusxa olinmadi"; }
  setTimeout(() => $("copy").textContent = "Nusxa olish", 1800);
});
$("save").addEventListener("click", () => {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([$("text").textContent], {type: "text/plain;charset=utf-8"}));
  a.download = "matn.txt"; a.click(); URL.revokeObjectURL(a.href);
});
</script>
</body>
</html>
"""

if __name__ == "__main__":
    print("Tayyor: http://localhost:5000")
    app.run(host="127.0.0.1", port=5000, threaded=True)
