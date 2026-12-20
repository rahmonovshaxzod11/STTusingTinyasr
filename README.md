# STT using TinyASR

O'zbek tilidagi nutqni matnga aylantiruvchi **lokal veb-sayt**. Mikrofondan yozing yoki audio fayl yuklang, natija bir necha soniyada tayyor. Hammasi sizning kompyuteringizda ishlaydi: audio internetga chiqmaydi, GPU ham kerak emas.

Aniqlash [tinyasr](https://github.com/dkaraush/tinyasr) kutubxonasi va uning o'zbek modeli (~33 MiB, INT4) orqali bajariladi. Bu loyiha esa unga qulay veb-interfeys beradi.

## Imkoniyatlar

- Mikrofondan yozish (jonli ovoz darajasi ko'rsatkichi bilan)
- Audio fayl yuklash yoki sudrab tashlash: mp3, wav, m4a, ogg, webm
- Tilni tanlash: `uz-Latn` (lotin), `uz-Cyrl` (kirill), `uz-Latin-Russian`, `en`
- **Tezkor** va **Aniqroq** rejimlar
- Natijani nusxalash yoki `.txt` qilib saqlash
- Har bir so'z uchun vaqt belgilari
- Offlayn va xususiy: hech narsa tashqi serverga yuborilmaydi
- `ffmpeg` kerak emas: audioni brauzerning o'zi 16 kHz mono formatiga o'tkazadi

## Qanday ishlaydi

```
Brauzer                                   Python (Flask)              tinyasr
┌──────────────────────────┐   float32    ┌─────────────────┐  ctypes  ┌──────────────┐
│ mikrofon / fayl          │ ───────────▶ │ app.py          │ ───────▶ │ tinyasr.dll  │
│ 16 kHz mono ga o'tkazish │   PCM        │ /api/transcribe │ ◀─────── │ uz.tzf model │
└──────────────────────────┘ ◀─────────── └─────────────────┘   JSON   └──────────────┘
                              matn + vaqt
```

## O'rnatish (Windows)

### 1. Talablar

- Python 3.9+ (64-bit)
- [Rust](https://rustup.rs) (`rustup default stable`)
- Visual Studio Build Tools, **"Desktop development with C++"** komponenti bilan
- Git

### 2. tinyasr ni yuklab, DLL qurish

```bash
git clone https://github.com/dkaraush/tinyasr
cd tinyasr
cargo rustc --lib --release --features c-api --crate-type cdylib
```

Natija: `tinyasr\target\release\tinyasr.dll`. Birinchi qurish bir necha daqiqa oladi.

> Butun `models\` papkasi katta (barcha tillar). Faqat o'zbek uchun kerakli fayllar: `uz.tzf.gz` va `silero_vad.onnx.gz`. Ularni qo'lda yuklab olsangiz ham bo'ladi:
> https://github.com/dkaraush/tinyasr/tree/main/models

### 3. Ushbu loyihani olish

```bash
git clone https://github.com/rahmonovshaxzod11/STTusingTinyasr.git
cd STTusingTinyasr
pip install -r requirements.txt
```

### 4. tinyasr yo'lini ko'rsatish

Ikki yo'ldan biri:

**A) `app.py` ni tinyasr papkasiga ko'chiring**, boshqa sozlash kerak emas.

**B) Yo'lni o'zgaruvchi orqali bering:**

```bash
set TINYASR_DIR=C:\yo'l\tinyasr
```

`TINYASR_DIR` ichida quyidagilar bo'lishi kerak:

```
tinyasr/
├── target/release/tinyasr.dll
└── models/
    ├── uz.tzf.gz
    └── silero_vad.onnx.gz
```

`.gz` fayllar birinchi ishga tushishda avtomatik ochiladi.

## Ishga tushirish

```bash
python app.py
```

Brauzerda oching: **http://localhost:5000**

Mikrofon faqat `localhost` yoki HTTPS orqali ishlaydi. Brauzer ruxsat so'raganda "Allow" ni bosing.

## Tezlikni oshirish

tinyasr protsessorda ishlaydi, GPU ishlatilmaydi. Tezlashtirish uchun:

| Nima qilish kerak | Ta'siri |
| --- | --- |
| **Tezkor** rejimni tanlash (standart) | Beam search o'rniga greedy: eng tez |
| Tilni aniq tanlash (`uz-Latn`), "Avtomatik" emas | Avtomatik rejim hamma tillarda ishlaydi, ~4x sekinroq |
| `set TINYASR_THREADS=6` | Threadlar soni (standart: mantiqiy yadrolarning yarmi, 8 gacha) |
| Noutbukni zaryadga ulash, "Best performance" rejimi | Protsessor chastotasi tushmaydi |
| `set RUSTFLAGS=-C target-cpu=native` bilan qayta qurish | Sinab ko'rish mumkin, farq bermasligi ham mumkin |

Natija ostida har safar "necha marta real vaqtdan tez" ishlagani ko'rsatiladi.

## Muammolarni hal qilish

| Xato | Yechim |
| --- | --- |
| `cargo` topilmadi | Terminalni yopib qayta oching, `rustup default stable` |
| `linker 'link.exe' not found` | Visual Studio Installer orqali "Desktop development with C++" ni o'rnating |
| `Model yuklanmadi` | `models\` ichida `uz.tzf.gz` va `silero_vad.onnx.gz` borligini tekshiring |
| `OSError ... tinyasr.dll` | DLL yo'li noto'g'ri yoki Python 32-bit (64-bit kerak) |
| Mikrofon ishlamayapti | `localhost` orqali oching, brauzerda mikrofon ruxsatini yoqing |
| Audio o'qilmadi | Boshqa format sinab ko'ring (wav, mp3) |

## Aniqlik haqida

tinyasr muallifining ma'lumotlariga ko'ra, o'zbek (lotin) uchun FLEURS testida WER ~10.1%, Common Voice 17 da ~6.6%. Ya'ni ko'p gaplar to'g'ri chiqadi, lekin xatolar bo'ladi, ayniqsa shovqinli yozuvlarda, ismlarda va lahjalarda. Muhim matnlarni qo'lda tekshiring.

## Loyiha tuzilishi

```
STTusingTinyasr/
├── app.py            # Flask server + veb-interfeys (bitta fayl)
├── requirements.txt
├── .gitignore
└── README.md
```

## Litsenziya va minnatdorchilik

- **[tinyasr](https://github.com/dkaraush/tinyasr)** (Dmytro Karaush va hammualliflar) va uning model fayllari **GPL-3.0 yoki undan keyingi** litsenziya ostida. Ilovangizni tarqatsangiz, uning manba kodini ham ochishingiz kerak. Shu sababli ushbu loyiha ham GPL-3.0 ostida tarqatilishi mo'ljallangan.
- Modellar asosan [YODAS v3](https://huggingface.co/datasets/espnet/yodas) (CC BY 3.0) ustida o'qitilgan. O'zbek modeli [kotib.ai](https://kotib.ai) bilan hamkorlikda yaratilgan.
- Nutqni aniqlash uchun [Silero VAD](https://github.com/snakers4/silero-vad) (MIT) ishlatiladi.
- Model fayllari va tinyasr kodi bu repozitoriyga kiritilmagan: ularni yuqoridagi tartibda o'zingiz yuklab olasiz.
