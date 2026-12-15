# MIND PARADOX DAILY (`@MindParadox_Daily`) — V3 Autonomous YouTube Engine

ABD ağırlıklı (`%57+`) 25–54 yaş yetişkin kitleye yönelik İngilizce **Dark Psychology, Carl Jung, Stoicism & Existential Philosophy** kanalının sıfır manuel müdahaleyle çalışan tam otomatik üretim ve yükleme motoru.

## Yayın Takvimi ve Modlar
- **`short` (25–30 sn Shorts — Pazartesi, Çarşamba, Cuma, Pazar `18:00 UTC` / `21:00 TR`):**
  0. saniye hareketli arka plan + üst-orta `HookBanner` + `0.01s` sub-impact & kesme SFX + 14 hızlı sahne (~1,8 sn) + `%112` büyümeli altın karaoke altyazı + `video_history.json` üzerinden son uzun belgesel yönlendirme linki.
- **`long` (14–17 dk Belgesel — Salı, Perşembe, Cumartesi `19:00 UTC` / `22:00 TR`):**
  6 bölüm, 36 sahne (2/3 CC0 klasik tablo/heykel + 1/3 etiket/parlaklık filtreli karanlık atmosfer B-roll), 4 farklı belgesel arketipi, `ChapterCard`, `QuoteCard` ve `LongSub` alt yazılar + üst-orta iki renkli yüksek CTR kapak.
- **`deep` (21–26 dk Pazar Maraton Belgeseli — Pazar `19:00 UTC` / `22:00 TR`):**
  8 bölüm, 40 sahne — 4.000 saat izlenme eşiğini hızlandırmak için uzun gece dinlemesi formatı.

## Klasör Yapısı
- `main.py` — Senaryo, Kokoro-ONNX (82M CPU) + Edge-TTS yedekli seslendirme, CC0 klasik sanat & B-roll görsel motoru, prosedürel neoklasik müzik/SFX (`sidechaincompress` + broadcast loudness), kapak üretimi ve YouTube yükleme motoru.
- `.github/workflows/daily_shorts.yml` — `concurrency` korumalı otomatik zamanlayıcı, Kokoro model boyut doğrulamalı önbellek ve manuel `short` / `long` / `deep` + `dry_run` tetikleme akışı.
- `requirements.txt` — Python bağımlılıkları.
- `used_topics.txt` — Tekrar eden konuları engelleyen kalıcı konu hafızası.
- `video_history.json` — Shorts ve Long videoları birbirine otomatik bağlayan (`https://youtu.be/<id>`) geçmiş kaydı.
- `ANTIGRAVITY_CONTEXT.md` — Proje mimari özeti.
- `docs/` — Optimizasyon, OAuth kurulumu ve kanal güvenlik rehberleri.

## GitHub Secrets
Zorunlu: `GEMINI_API_KEY`, `PIXABAY_API_KEY`, `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`, `YOUTUBE_REFRESH_TOKEN`  
Opsiyonel: `PEXELS_API_KEY`, `FAL_KEY`, `AMAZON_PARTNER_TAG`
