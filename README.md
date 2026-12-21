# MIND PARADOX DAILY (`@MindParadox_Daily`) — V3 Autonomous YouTube Engine

ABD ağırlıklı (`%57+`) 25–54 yaş yetişkin kitleye yönelik İngilizce **Dark Psychology, Carl Jung, Stoicism & Existential Philosophy** kanalının sıfır manuel müdahaleyle çalışan tam otomatik üretim ve yükleme motoru.

## Yayın Takvimi ve Modlar
- **`short` (25–30 sn Shorts — Pazartesi, Salı, Perşembe, Cumartesi `18:17 UTC` / `21:17 TR`):**
  0. saniye aydınlık klasik portre + üst-orta `HookBanner` + `0.01s` sub-impact & kesme SFX + 14 hızlı sahne (~1,8 sn) + `%112` büyümeli altın karaoke altyazı + `video_history.json` üzerinden son uzun belgesel yönlendirme linki.
- **`long` (14–17 dk Otorite Belgeseli — Çarşamba `19:23 UTC` / `22:23 TR`):**
  6 bölüm, 36 sahne, düşünür otoritesi çapalı başlıklar (`Carl Jung`, `Marcus Aurelius`, `Nietzsche`, `Seneca`...), aydınlık sağ-portre / sol-dev-tipografi yüksek CTR kapak.
- **`deep` (21–26 dk Pazar Maraton Belgeseli — Pazar `19:23 UTC` / `22:23 TR`):**
  8 bölüm, 40 sahne — her uzun videoya 3–4 gün nefes payı vererek gösterimleri bölmeden 4.000 saat eşiğini hızlandırır.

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
