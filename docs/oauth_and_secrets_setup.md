# Google Cloud OAuth & Seviye 3 Tam Otonom İzin Yükseltme Rehberi

Mevcut bot **Seviye 1** (genel izlenme verisiyle strateji üretimi) olarak anında çalışır. **Seviye 3** (4.000 saat / tutunma analitiği + 72 saat düşük izlenen videolarda otomatik başlık & kapak kurtarma) özelliğini açmak için aşağıdaki 4 adımı **1 kez (yaklaşık 2 dakika)** yapman yeterli:

## 1. YouTube Analytics API'yi Etkinleştir
- Aç: https://console.cloud.google.com/apis/library/youtubeanalytics.googleapis.com
- Sağ üstte doğru projenin seçili olduğundan emin ol ve **Enable (Etkinleştir)** butonuna bas.

## 2. OAuth 2.0 Playground'da 4 İzni Seç
1. Aç: https://developers.google.com/oauthplayground/
2. Sağ üstteki **çark (⚙️)** simgesine tıkla:
   - **`Use your own OAuth credentials`** kutusunu işaretle.
   - GitHub Secrets'taki **`YOUTUBE_CLIENT_ID`** ve **`YOUTUBE_CLIENT_SECRET`** değerlerini gir ve **Close** de.
3. Sol listeden şu **4 izni** işaretle *(kopyala-yapıştır için aşağıda tam halleri)*:
   - `https://www.googleapis.com/auth/youtube.upload`
   - `https://www.googleapis.com/auth/youtube.readonly`
   - `https://www.googleapis.com/auth/youtube.force-ssl`
   - `https://www.googleapis.com/auth/yt-analytics.readonly`
4. **Authorize APIs** butonuna bas, **COSMIC PARADOX** kanalının bağlı olduğu Google hesabıyla giriş yapıp izin ver.
5. **Step 2 -> Exchange authorization code for tokens** butonuna bas ve çıkan **`Refresh token`** (`1//0...`) kodunu kopyala.

## 3. GitHub Secret Güncelle
- Aç: https://github.com/rmdnkrts25-a11y/youtube-shorts-bot/settings/secrets/actions
- **`YOUTUBE_REFRESH_TOKEN`** kaydını bul -> **Update** -> yeni `1//0...` kodunu yapıştır -> **Update secret**.

## 4. Not (Kalıcı Token Kontrolü)
- Google Cloud Console -> **Google Auth Platform -> Audience** ekranında uygulamanın **In production** (Yayında) olduğundan emin ol (Testing modundaki tokenlar 7 günde bir düşer).
- Güncellemeden sonra **ilk `optimize` çalışmasında** bot otomatik olarak **`level_3_full`** moduna yükselir ve hiçbir kod değişikliği gerekmez.
