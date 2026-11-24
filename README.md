# Altın & Gümüş Günlük Sinyal ve Strateji Raporu

Her sabah **09:17 (Türkiye saati)** e-posta kutunuza altın ve gümüş için **al-sat sinyalleri
(güçlü / orta / zayıf)**, **günlük-haftalık-aylık strateji önerileri** ve güncel fiyatları gönderir.
Ücretsizdir ve bilgisayarınızın açık olması gerekmez: GitHub Actions üzerinde çalışır.

## Raporda neler var?

| Bölüm | İçerik |
|---|---|
| **Al-sat sinyalleri** | Altın ve gümüş için, hem gram TL hem ons $ bazında, 3 vadede: Güçlü Al · Orta Al · Zayıf Al · Nötr · Zayıf Sat · Orta Sat · Güçlü Sat (skor -100 … +100) |
| **Strateji önerisi** | Her vade için ne yapılabileceği (kademeli alım, bekle, azalt…), alım bölgesi, zarar-kes, hedef / yeniden alım bölgesi, sinyalin 3 ana gerekçesi ve geçmiş isabet oranı |
| **Sinyal değişikliği** | Bir sinyal kademesi değiştiğinde konu satırında 🔔 ve raporda bildirim |
| **Pivot destek / direnç** | Ons $ ve gram TL için (altın ve gümüş) günlük, haftalık ve aylık klasik pivot seviyeleri (R3…S3) tablo hâlinde; fiyatın bulunduğu aralık işaretli |
| **Dağılım önerisi** | Altın/gümüş rasyosuna göre hangisinin görece ucuz olduğu, kur etkisi, oynaklık durumu |
| **Sinyal karnesi** | Aynı kuralların son 5 yılda uygulanmasıyla elde edilen isabet oranları, rastgele ile karşılaştırmalı |
| **Özet kartlar** | Gram altın ₺, gram gümüş ₺, ons altın $, ons gümüş $ ve günlük değişim |
| **Fiyatlar ve değişim** | Gram/ons altın, gram altın (€), gram/ons gümüş, USD/TL, EUR/TL, altın/gümüş rasyosu. **Günlük, haftalık, aylık, yılbaşından beri ve 1 yıllık** değişim |
| **30 günlük aralık** | Son 30 günün en düşük ve en yüksek fiyatı |
| **Kuyumcu fiyatları** | Kapalıçarşı alış/satış: gram, has, 22/18/14 ayar, çeyrek, yarım, tam, Cumhuriyet, Ata, Reşat, gremse, ikibuçuk, beşli, gram gümüş |
| **Portföyüm** *(isteğe bağlı)* | Elinizdeki altın ve gümüşün TL değeri ve günlük kâr/zararı |
| **Grafik** | Son 90 günün gram altın ve gram gümüş grafiği, 50 günlük ortalama ile |
| **Uyarı** | Günlük hareket %2'yi aşarsa konu satırında ⚠️ ve raporda uyarı kutusu |
| **PDF** | Raporun tamamı A4 PDF olarak e-postaya eklenir (`altin-gumus-rapor-YYYY-AA-GG.pdf`); yazdırmak ve arşivlemek için |

Telefonda ve bilgisayarda düzgün görünür (Gmail, Outlook, Apple Mail).

### Güvenilirlik
- **Yedek veri kaynakları:** Bir kaynak yanıt vermezse otomatik olarak sıradakine geçilir.
  - Ons fiyatları: gold-api.com, sonra Yahoo Finance, sonra Truncgil
  - Döviz kurları: Yahoo Finance, sonra Truncgil, sonra open.er-api.com
- **Hatalı veri kontrolü:** Mantıksız değerler (ör. 0 $ altın) atılır. Kuyumcu fiyatları teorik fiyattan %8'den fazla saparsa o bölüm gösterilmez.
- **Hata bildirimi:** Veri hiç alınamazsa size "⚠️ Rapor oluşturulamadı" e-postası gelir. GitHub da ayrıca "workflow failed" e-postası gönderir.
- **Fiyat geçmişi:** `data/history.csv` son 5 yılın günlük fiyatlarıyla hazır gelir, böylece sinyaller ve değişim oranları ilk günden çalışır. Her gün yeni fiyat eklenir; sistem birkaç gün çalışmazsa aradaki boşluk otomatik doldurulur.
- **Sinyal hatası raporu durdurmaz:** Sinyal hesabında bir sorun olursa rapor yine fiyatlarla gönderilir.
- **Kapanmaya karşı koruma:** Günlük kayıt GitHub'ın "60 gün hareketsiz depoda zamanlanmış işi durdurma" kuralını da engeller.

---

## Sinyaller nasıl hesaplanıyor?

Her vade için farklı, yaygın kullanılan teknik göstergeler puanlanır (-1 satış … +1 alış),
ağırlıklı ortalamaları -100 … +100 skora çevrilir:

| Vade | Ne için | Göstergeler |
|---|---|---|
| **Günlük** | 1-5 gün | RSI(14), Bollinger bantları, MACD histogramı, 20 günlük üssel ortalama, 5 günlük momentum |
| **Haftalık** | 1-4 hafta | Fiyatın 50 günlük ortalamaya uzaklığı, 20/50 günlük ortalama ilişkisi, MACD-sinyal, 20 günlük momentum, haftalık RSI |
| **Aylık** | 1-3 ay | 50/200 günlük ortalama (altın kesişim / ölüm kesişimi), fiyatın 200 günlüğe uzaklığı, 6 aylık momentum, aşırı uzama |

| Skor | Sinyal |
|---|---|
| +50 ve üzeri | **Güçlü Al** |
| +25 … +50 | **Orta Al** |
| +10 … +25 | **Zayıf Al** |
| -10 … +10 | **Nötr** (bekle) |
| -25 … -10 | **Zayıf Sat** |
| -50 … -25 | **Orta Sat** |
| -50 ve altı | **Güçlü Sat** |

Seviyeler (destek, direnç, zarar-kes, hedef) hareketli ortalamalar, Bollinger bantları,
son dönem dip/tepeler ve fiyatın oynaklığından hesaplanır; zarar-kes mesafesi vadeye göre
sınırlandırılır (günlük ≈%6, haftalık ≈%12, aylık ≈%18'i geçmez).

### Pivot destek / direnç seviyeleri

Klasik (floor) pivot formülü kullanılır. Y = önceki dönemin en yükseği, D = en düşüğü, K = kapanışı:

| Seviye | Formül |
|---|---|
| P (pivot) | (Y + D + K) / 3 |
| R1 / S1 | 2P − D / 2P − Y |
| R2 / S2 | P + (Y − D) / P − (Y − D) |
| R3 / S3 | Y + 2(P − D) / D − 2(Y − P) |

- **Günlük** pivot bir önceki işlem gününden, **haftalık** bir önceki haftadan (Pzt–Cum),
  **aylık** bir önceki takvim ayından hesaplanır. Sütun başlığında hangi dönemin
  kullanıldığı yazar (ör. "23.11", "16–20.11", "Ekim").
- Yüksek/düşük fiyatlar sırasıyla **Twelve Data** (API anahtarı gerekir), Yahoo Finance ve
  stooq.com'dan alınır ve `data/ohlc.csv` dosyasına kaydedilir. Hiçbiri yanıt vermezse
  kayıtlı veriler kullanılır. *Not: Yahoo ve stooq GitHub sunucularına veri vermediğinden
  (Kasım 2026 testi) pivotların her gün güncel kalması için Twelve Data anahtarı gereklidir.*
  Bir dönemin verisi eksik ya da eskiyse o sütun yanlış seviye göstermek yerine "—" olur.
- Gram TL seviyeleri ons fiyatı × o günün USD/TL kapanışı ÷ 31,1035 ile türetilir.
- **Gümüş hakkında:** Twelve Data'nın ücretsiz planı gümüş (XAG/USD) vermez. Bu durumda
  gümüşü birebir izleyen **SLV fonunun** verisi gümüş ons fiyatına ölçeklenerek kullanılır
  ve raporda "SLV fonu, yaklaşık" diye belirtilir. SLV yalnızca New York seansında işlem
  gördüğü için seviyeler yaklaşıktır (Kasım 2026 kontrolü: pivot farkı medyan %0,4).
  Twelve Data'da ücretli plana geçerseniz gerçek XAG/USD verisi otomatik kullanılır.

### Pivot verisi için API anahtarı (ücretsiz, ~5 dakika)

1. https://twelvedata.com/register adresinden ücretsiz hesap açın ve e-postanızı doğrulayın.
   Ücretsiz "Basic" plan yeterlidir (günde 800 istek; rapor günde 3 istek kullanır).
2. Giriş yaptıktan sonra **Dashboard → API Keys** bölümündeki anahtarı kopyalayın.
3. GitHub deponuzda **Settings → Secrets and variables → Actions → New repository secret**:
   ad `TWELVEDATA_API_KEY`, değer kopyaladığınız anahtar.
4. Actions → **Run workflow → mod: `deneme`** ile deneyin. Çıktıdaki raporun pivot
   tablosunun altında "Veri: Twelve Data" yazmalıdır.

Anahtar eklenmezse rapor yine gönderilir; pivot tabloları kayıtlı veriyle hesaplanır ve
veri eskidiğinde ilgili sütunlar "—" olur (yanlış seviye gösterilmez).

### ⚠️ Sinyallere ne kadar güvenmeli? (Lütfen okuyun)

Sistem her gün aynı kuralları **son 5 yıla** uygulayıp sonucu "Sinyal karnesi" olarak
e-postaya ekler. Kurulum sırasındaki (Kasım 2026) test sonuçları özetle:

- Sinyallerin çoğu **rastgele tahmine yakın** sonuç verdi (fark genelde birkaç puan).
- En anlamlı sonuç **altın (ons $) haftalık** sinyallerinde: AL sinyallerinde %64 isabet
  (rastgele %58), SAT sinyallerinde %51 (rastgele %42).
- **Gümüşte belirgin bir üstünlük yok.**
- **TL bazında SAT sinyalleri çoğunlukla tutmadı**, çünkü kur artışı gram fiyatları sürekli
  yukarı itti. Rapor bu durumda "satmak yerine yeni alımı ertelemek" uyarısı ekler.
- Aylık vadede bağımsız örnek sayısı az olduğundan sonuçlar istatistiksel olarak güvenilir değil.

Kurallar bu testlere bakılarak **ayarlanmadı** (aşırı uyum / "overfitting" olmaması için
standart parametreler kullanıldı). Karne her gün güncellenir; ayrıca her günün sinyali
`data/signals.csv` dosyasına kaydedilir, böylece sinyallerin gerçek performansını zamanla
kendiniz de izleyebilirsiniz.

**Bu sinyaller haber, faiz kararı, jeopolitik gelişme gibi temel etkenleri içermez. Yatırım
danışmanlığı değildir; tek başına karar aracı olarak kullanmayın.**

---

## Kurulum (yaklaşık 10 dakika)

### Adım 1: Gmail "Uygulama şifresi" oluşturun

Gmail, normal şifrenizle program üzerinden e-posta göndermeye izin vermez. 16 haneli bir uygulama şifresi gerekir.

1. https://myaccount.google.com/security adresinde **2 Adımlı Doğrulama**'nın açık olduğundan emin olun (kapalıysa açın).
2. https://myaccount.google.com/apppasswords adresine gidin.
3. Uygulama adı olarak `Altin Raporu` yazıp **Oluştur**'a basın.
4. Gösterilen 16 haneli şifreyi (ör. `abcd efgh ijkl mnop`) bir yere kopyalayın. Bir daha gösterilmez.

> Gmail dışı bir adresten de gönderebilirsiniz (Outlook, Yandex vb.); Adım 3'teki `SMTP_HOST` ve `SMTP_PORT` notlarına bakın.

### Adım 2: GitHub'da depo oluşturun ve dosyaları yükleyin

1. https://github.com hesabınız yoksa ücretsiz açın.
2. https://github.com/new adresinde:
   - **Repository name:** `altin-gumus-rapor`
   - **Private** seçin (portföy bilgileriniz ve fiyat geçmişi gizli kalır)
   - **Create repository**
3. Açılan sayfada **uploading an existing file** bağlantısına tıklayın.
4. Zip'i açın, klasörün **içindeki her şeyi** (`.github`, `rapor`, `tests`, `data`, `README.md`, `requirements.txt`, `.gitignore`) sürükleyip bırakın, ardından **Commit changes**'e basın.

> ⚠️ **`.github` klasörü gizli klasördür.** Mac'te Finder'da görmek için `Cmd + Shift + .` tuşlarına basın. Yükledikten sonra depoda `.github/workflows/gunluk-rapor.yml` dosyasının olduğunu kontrol edin. Bu dosya yoksa rapor hiç çalışmaz.

Git kullanıyorsanız:

```bash
cd altin-gumus-rapor
```

```bash
git init -b main && git add . && git commit -m "Altın & gümüş raporu"
```

```bash
git remote add origin https://github.com/KULLANICI_ADINIZ/altin-gumus-rapor.git
```

```bash
git push -u origin main
```

### Adım 3: Gizli ayarları (Secrets) girin

Depoda **Settings → Secrets and variables → Actions → New repository secret** ile şunları tek tek ekleyin:

| Ad | Değer | Zorunlu |
|---|---|---|
| `SMTP_USER` | Gönderen Gmail adresiniz (ör. `adiniz@gmail.com`) | ✅ |
| `SMTP_PASSWORD` | Adım 1'deki 16 haneli uygulama şifresi (boşluklu yazılabilir) | ✅ |
| `MAIL_TO` | Raporun gideceği adres(ler). Birden fazlaysa virgülle: `a@gmail.com, b@gmail.com` | ✅ |
| `TWELVEDATA_API_KEY` | Pivot seviyeleri için ücretsiz Twelve Data API anahtarı (aşağıdaki "Pivot verisi için API anahtarı" bölümü) | pivotlar için gerekli |
| `HOLD_GOLD_GRAMS` | Elinizdeki altın, **has gram** cinsinden (ör. `25` veya `12,5`) | isteğe bağlı |
| `HOLD_SILVER_GRAMS` | Elinizdeki gümüş, gram cinsinden | isteğe bağlı |
| `MAIL_FROM` | Gönderen adres farklı olacaksa | isteğe bağlı |
| `SMTP_HOST` / `SMTP_PORT` | Gmail dışı için. Outlook: `smtp-mail.outlook.com` / `587`. Yandex: `smtp.yandex.com.tr` / `465` | isteğe bağlı |

İsteğe bağlı ince ayarlar aynı sayfanın **Variables** sekmesinden girilir:

| Ad | Varsayılan | Açıklama |
|---|---|---|
| `ALERT_PCT` | `2` | Günlük değişim bu yüzdeyi aşınca ⚠️ uyarı verilir |
| `CHART_DAYS` | `90` | Grafikte gösterilecek gün sayısı |
| `SKIP_WEEKENDS` | `false` | `true` yapılırsa cumartesi ve pazar rapor gönderilmez (piyasalar kapalı) |
| `ATTACH_PDF` | `true` | `false` yapılırsa PDF e-postaya eklenmez (yine de Actions çıktılarında bulunur) |

### Adım 4: Test edin

1. Depoda **Actions** sekmesine gidin. "Workflows aren't being run…" uyarısı çıkarsa **I understand… enable them**'e basın.
2. Soldan **Günlük Altın & Gümüş Raporu**'nu seçin, sağdan **Run workflow**'a basın.
3. **mod: `test-email`** seçip çalıştırın. 1-2 dakika içinde "✅ test e-postası" gelmeli.
4. Tekrar **Run workflow** ile **mod: `rapor`** seçin. İlk gerçek rapor gelmeli.

Bu kadar. Sistem artık her sabah kendiliğinden çalışır.

---

## Sık sorulanlar ve sorun giderme

**Gönderim saatini nasıl değiştiririm?**
`.github/workflows/gunluk-rapor.yml` içindeki `cron: "17 6 * * *"` satırını düzenleyin. Saat UTC'dir; Türkiye saatinden 3 çıkarın. Örnekler:
- 08:05 TSİ → `"5 5 * * *"`
- 18:30 TSİ → `"30 15 * * *"`
- Günde iki kez (09:17 ve 18:17) → iki ayrı satır: `- cron: "17 6 * * *"` ve `- cron: "17 15 * * *"`

GitHub, zamanlanmış işleri yoğunluğa göre 5-30 dakika geç başlatabilir. Bu normaldir.

**"535 Authentication failed" / "Username and Password not accepted" hatası**
Normal Gmail şifresi değil, **uygulama şifresi** girilmelidir (Adım 1). 2 Adımlı Doğrulama açık olmalıdır.

**E-posta gelmedi**
- Spam/Gereksiz klasörüne bakın. Bulursanız "Spam değil" deyin.
- Actions sekmesinde son çalışmaya tıklayıp kırmızı ❌ adımın kayıtlarını okuyun.
- "Eksik ayar(lar): …" yazıyorsa Adım 3'teki secret adları birebir aynı mı kontrol edin.

**"Fiyat geçmişini kaydet" adımında "Permission denied / 403" hatası**
Settings → Actions → General → **Workflow permissions** → **Read and write permissions** seçip kaydedin.

**Gram fiyat kuyumcudan farklı**
"Fiyatlar" tablosundaki gram fiyatlar teoriktir: ons × USD/TL ÷ 31,1035. Kuyumcunun alış/satış fiyatları ayrı tabloda verilir.

**Hafta sonu neden fiyat değişmiyor?**
Uluslararası piyasalar cumartesi ve pazar kapalıdır. Rapor bunu not olarak belirtir. İsterseniz `SKIP_WEEKENDS=true` ile hafta sonu raporunu kapatabilirsiniz.

**Ücretli mi?**
Hayır. Özel (private) depolarda GitHub aylık 2.000 dakika ücretsiz verir; bu rapor günde yaklaşık 1 dakika kullanır. Kullanılan veri kaynakları da ücretsizdir ve API anahtarı gerektirmez.

**Raporu durdurmak / duraklatmak**
Actions → Günlük Altın & Gümüş Raporu → sağ üstteki `…` → **Disable workflow**.

**Raporu e-postadan önce görmek**
Run workflow → **mod: `deneme`**. Çalışma bitince sayfanın altındaki **Artifacts** bölümünden `rapor-…` dosyasını indirin. İçinde `rapor.html` ve PDF hâli vardır. Her günün PDF'i ayrıca 14 gün boyunca Actions çıktılarında saklanır.

---

## Kendi bilgisayarınızda çalıştırma (isteğe bağlı)

```bash
pip install -r requirements.txt
```

```bash
python -m rapor --dry-run
```

`out/rapor.html` ve `out/altin-gumus-rapor-YYYY-AA-GG.pdf` dosyaları oluşur. E-posta göndermek için `SMTP_USER`, `SMTP_PASSWORD` ve `MAIL_TO` ortam değişkenlerini ayarlayıp `python -m rapor` çalıştırın.

Testler (internet gerektirmez):

```bash
python -m unittest discover -s tests -v
```

## Dosya yapısı

```
.github/workflows/gunluk-rapor.yml   Zamanlama (her gün 09:17 TSİ)
rapor/providers.py                   Veri kaynakları ve yedekleme zinciri
rapor/history.py                     Fiyat geçmişi ve değişim hesapları
rapor/signals.py                     Teknik göstergeler, al-sat sinyalleri, strateji, geriye dönük test
rapor/render_signals.py              Sinyal panosu, strateji kartları, sinyal karnesi
rapor/pivots.py                      Pivot destek/direnç hesapları ve yüksek/düşük fiyat verisi
rapor/render_pivots.py               Pivot tabloları
rapor/render.py                      E-posta görünümü (HTML + düz metin)
rapor/chart.py                       Grafik
rapor/pdf.py                         PDF raporu (A4)
rapor/mailer.py                      SMTP gönderimi
rapor/__main__.py                    Ana akış ve ayarlar
data/history.csv                     Günlük fiyat geçmişi (otomatik oluşur)
data/signals.csv                     Günlük sinyal kaydı (otomatik oluşur)
data/ohlc.csv                        Günlük açılış/yüksek/düşük/kapanış verisi (pivotlar için)
tests/                               Otomatik testler
```

---

*Bu rapor bilgilendirme amaçlıdır, yatırım tavsiyesi değildir.*
