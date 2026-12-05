# Voleybol Çizgi Hakemi — Python Bölümü

Bu program **iki telefonun** görüntüsünden topu takip eder, topun **dip
çizgilerin** yakınında yere değdiği noktayı hesaplar ve **IN / OUT / KARARSIZ**
kararı verir. Her karar için tekrar videosu kaydeder, sonucu Unity'ye gönderir
(UDP) ve ekranda **son 2 dakikayı geri sarıp** kare kare izlemenizi sağlar.

Python bilmenize gerek yok: her şey çift tıklanan `.bat` dosyalarıyla çalışır.

Çizimli kurulum: **`voleybol-hakem/kamera-yerlesimi-2-telefon.png`**
(üstten görünüm, dip çizgi arkasından görünüm, iki telefonun gördüğü
görüntüler ve kalibrasyon noktaları).

---

## 1. Kurulum (bir kez)

1. **Python'u kurun:** https://www.python.org/downloads/ adresinden Python 3.11
   veya daha yenisini indirin. Kurulumun ilk ekranında
   **"Add python.exe to PATH"** kutusunu mutlaka işaretleyin.
2. **Projeyi indirin:** GitHub'da `ismlparlakgame/Y-kse-e` reposunu açın,
   dal olarak `ccr-3b65d4d2-2t0j6x`'i seçin, **Code → Download ZIP**.
   ZIP'i açın ve `voleybol-hakem\python` klasörüne girin.
3. **`kurulum.bat`** dosyasına çift tıklayın. Gerekli paketler (OpenCV, NumPy)
   kurulur. Birkaç dakika sürebilir.

## 2. Kamerasız deneme

- **`demo.bat`**: Sanal bir sahada 20 atış üretir (çoğu dip çizgilerin
  yakınına, bazıları uzağa), iki sanal telefondan 1920x1080 çekilmiş gibi
  videoya döker ve sistemi bu videolarla çalıştırır. Konsolun başında
  **gerçek** temas noktaları yazar, kararlarla karşılaştırabilirsiniz.
  Sahada top şaşırtmak için sanal oyuncular da gezinir
  (oyuncusuz: `demo.bat --oyuncu 0`). Tekrar videoları `demo\kayit` klasörüne.
- **`test.bat`**: Doğruluk testi (ekran açmaz, bilgisayara göre ~3–10 dk; `test.bat --hizli` ~2 dk). Farklı telefon
  yerleşimleri, çözünürlükler (480p/720p/1080p) ve bağlantılar (Wi-Fi / USB,
  zaman düzenleme açık / kapalı) için doğruluk tablosu çıkarır; ayrıca oyuncu
  temasları ve top benzeri nesnelerle deneme yapar. Sonunda geri sarma testini
  de çalıştırır (`test_geri_sarma.py`).
- **`hiz_testi.bat`**: Bu bilgisayar 2 telefonu `ayarlar.json`'daki
  çözünürlükte işleyebilir mi? Kamera gerekmez. Görüntü alma, top arama,
  geri sarma kaydı ve ekranı birlikte 10 saniye çalıştırır; işlemci yükünü,
  geri sarmanın ek yükünü ve gerekirse önerileri yazar.
  `hiz_testi.bat --kayitsiz` geri sarmasız ölçer.

## 3. Telefonların yerleşimi

Her dip çizgi için **bir telefon**. Telefon **dip çizginin uzantısında**,
yani çizgiyi ileri doğru uzatırsanız tam onun üstünde durur. Böylece dip
çizgi (ve üstündeki dikey düzlem) görüntüde **tek bir çizgi** olarak görünür:
top izinin çizginin hangi tarafında olduğu tek görüntüden okunabilir.

| | Önerilen | İzin verilen |
|---|---|---|
| Yan çizgiye uzaklık | **4 m** dışarıda (x ≈ −4) | 3–4 m |
| Yükseklik (telefon merceği) | **2 m** | 1,5–3 m |
| Çizginin uzantısından sapma | **0** (aynı hizada) | en fazla ~15 cm |
| Yatay dönüş | sahaya doğru **~9°** (görüntünün ortası sahanın içine) | |
| Aşağı eğim | **~15°** (2 m'de), 1,5 m'de ~8°, 3 m'de ~27° | |
| Telefon yönü | **Yatay** (landscape) | dikey ise `dondur` ayarı |

- **Telefon 1 (`kam1`)**: A dip çizgisinin uzantısında.
  **Telefon 2 (`kam2`)**: B dip çizgisinin uzantısında. İkisi de aynı yan
  çizgi tarafında (x = 0 tarafı, "sol") durur.
- Görüntüde dip çizginin **iki köşesi** ve çizginin **~1,5 m önü ve arkası**
  görünmelidir. Uzak köşe görüntünün kenarına çok yakın olmamalı.
- Tripod / sabit bir dayanak kullanın. Telefon **kesinlikle oynamamalı**;
  oynarsa kalibrasyonu yenileyin.
- Telefonu şarja takın, ekran kapanmasını ve bildirimleri kapatın.
- 3 m uzaklıkta 2–3 m yükseklikte file / anten görüntüye girmez; o zaman
  kalibrasyon için yere işaret koyun (bkz. 5).

## 4. DroidCam ile bağlantı

Telefonlar bilgisayara **DroidCam** uygulamasıyla kamera olarak bağlanır.

1. Telefonlara **DroidCam** (Android / iPhone) uygulamasını, bilgisayara
   **DroidCam Windows istemcisini** kurun (dev47apps.com).
2. **Çözünürlük:** Ücretsiz sürüm **480p (640x480)** verir. **720p ve 1080p
   için DroidCam Pro** (ücretli yükseltme) gerekir. Varsayılan ayar 1080p'dir;
   ücretsiz sürümde `ayarlar.json`'da `genislik`/`yukseklik` değerini 640/480
   yapın (doğruluk düşer, bkz. 8).
3. **Bağlantı türü:**
   - **USB (önerilen):** Android'de *Geliştirici seçenekleri → USB hata
     ayıklama* açılır, telefon kabloyla takılır, istemcide **USB** seçilir.
     Zaman oynaması daha az, görüntü daha kararlı.
   - **Wi-Fi:** Telefon ve bilgisayar aynı ağda olmalı (mümkünse 5 GHz).
     Uygulamada yazan IP adresi istemciye girilir. Zamanlar daha oynaktır;
     `zaman_duzenle: true` kalmalıdır.
4. **Windows istemcisi en fazla 3 cihazı** aynı anda bağlar (DroidCam Source
   1, 2, 3). İki telefon için istemciyi iki kez açın, birini Source 1'e,
   diğerini Source 2'ye bağlayın.
5. **`kameralari_listele.bat`** çalıştırın. Her kameranın **numarasını** ve
   verdiği çözünürlüğü yazar; `kamera_ornekleri` klasöründe her numaranın
   görüntüsü olur. Hangi numaranın hangi telefon olduğunu buradan bulup
   `ayarlar.json`'da `kaynak` alanına yazın (dizüstü bilgisayarın kendi
   kamerası genelde 0'dır; o zaman telefonlar 1 ve 2 olur).
6. **İstemcisiz (ağ adresiyle) kullanım:** `kaynak` olarak telefonun adresi
   tırnak içinde yazılabilir: `"http://192.168.1.20:4747/video"`.
   Bu durumda Windows istemcisi o telefona bağlı olmamalıdır (telefon aynı anda
   tek bağlantıya görüntü verir).

## 5. Ayarlar ve kalibrasyon

### 5.1 `ayarlar.json`
Not Defteri ile açın. Her telefon (`kam1`, `kam2`) için:

| Alan | Varsayılan | Anlamı |
|---|---|---|
| `kaynak` | 0 / 1 | Kamera numarası (4. adım 5) veya DroidCam ağ adresi |
| `genislik`, `yukseklik`, `fps` | 1920, 1080, 30 | DroidCam'de seçilen çözünürlükle aynı olmalı |
| `dondur` | 0 | Görüntü yan / ters geliyorsa 90, 180 veya 270 |
| `zaman_duzenle` | `true` | Kare zamanlarındaki Wi-Fi / USB oynamasını düzeltir. Kapatmayın. |
| `yatay_gorus_acisi` | 70 | Yaklaşık değer yeter, kalibrasyon düzeltir |
| `mjpeg` | `false` | Telefonlarda gerekmez |

`cizgiler` bölümü hangi telefonun hangi dip çizgiye karar verdiğini yazar:
`kam1 → A_dip_cizgi`, `kam2 → B_dip_cizgi`. File yüksekliği
`file_yuksekligi_m` (erkek 2,43 / kadın 2,24).

### 5.2 Kalibrasyon
**`kalibrasyon.bat`** çalıştırın. Her telefon için bir görüntü açılır; üstte
tıklamanız gereken noktanın adı yazar. Sıra (görünmeyenleri **N** ile atlayın):

| Nokta | Yeri |
|---|---|
| `A_dip_sol`, `A_dip_sag` | Telefonun dip çizgisinin iki köşesi (B telefonunda `B_dip_...`) |
| `A_hucum_sol/sag` | Aynı yarının 3 m (hücum) çizgisinin yan çizgiye değdiği yer |
| `orta_sol/sag` | Orta çizginin (file altı) yan çizgiye değdiği yer |
| `file_alt_sol/sag` | File ağının alt kenarı, yan çizgi hizasında |
| `file_ust_sol/sag` | File üst bandı, yan çizgi hizasında (anten dibi) |
| `anten_ust_sol/sag` | Antenin tepesi |
| `B_hucum_sol/sag` | Karşı yarının hücum çizgisi uçları |
| (ek noktalar) | `ek_kalibrasyon_noktalari` içinde yazdıklarınız |

"Sol" taraf `x = 0` yan çizgisidir (telefonların durduğu taraf). Telefonun
tam karşısında kalan **uzak yan çizgi** üzerindeki noktalar görünür.

Önerilen yerleşimde (4 m, 2 m) görünen **8 nokta**: dip çizginin 2 köşesi,
uzak yan çizgide hücum ucu, orta çizgi ucu, file alt, file üst, anten
tepesi ve karşı hücum ucu. 4 m / 3 m ve 3 m / 1,5 m'de 6 nokta görünür
(file üst ve anten çıkar). Çizimde (PNG) her telefonun gördüğü noktalar
işaretlidir.

- Noktaya **çizgilerin dış köşesinden** tıklayın (sağ üstte büyüteç var).
- **N**: görünmüyor, atla. **Z**: geri al. **Enter**: bitir.
- En az **6 nokta** gerekir. File / anten gibi **yüksekteki** noktalar
  doğruluğu çok artırır.
- Sonunda saha çizgileri görüntünün üstüne çizilir (karar verilen dip çizgi
  kırmızı). Gerçek çizgilerle **örtüşüyorsa S** ile kaydedin, değilse **R**.
  Hata 2 pikselin altında olmalı. Telefon çizginin uzantısından 15 cm'den
  fazla saparsa uyarı çıkar: telefonu kaydırıp yeniden kalibre edin.

**Yeterli nokta görünmüyorsa** (ör. 3 m uzaklıkta), yere küçük bant
işaretleri koyup metreyle yerlerini ölçün ve `ayarlar.json`'a yazın
(x: yan çizgiden içeri, y: A dip çizgisinden fileye doğru, z: yükseklik, metre):

```
"ek_kalibrasyon_noktalari": {
  "isaret_dip_orta": [4.5, 0.0, 0.0],
  "isaret_ic":       [4.5, 3.0, 0.0],
  "isaret_dis":      [4.5, -2.0, 0.0]
}
```

Bir sehpa / direk üstündeki işaret (z > 0) yerdeki işaretlerden daha
faydalıdır; tüm noktalar yerdeyse program uyarır.

## 6. Çalıştırma

**`baslat.bat`**. Açılışta konsola geri sarma için ayrılacak tahmini bellek
yazılır. Ekranda iki telefonun canlı görüntüsü görünür; top adayları ince
gri, top olarak seçilen nesne kalın sarı daireyle işaretlenir. Her karar
için konsolda şöyle bir satır çıkar:

```
[3] A_dip: OUT  A_dip_cizgi  +4.2 cm (hata payi +/-1.3 cm)  nokta x=3.120 y=-0.042
```

- `+` sayı: top izi çizginin o kadar dışında. `-`: çizgiye değmiş / içeride.
- **KARARSIZ**: ölçülen mesafe hata payından küçük **veya** 3B hesap ile
  görüntüdeki taraf birbirini tutmuyor. Geri sarıp kendiniz bakın.
- Yalnızca dip çizgiye **~1,5 m** yakın (ve yan çizgilerden en fazla 1 m
  dışarıda) temaslara karar verilir. Diğerleri ve oyuncu temasları yalnızca
  günlüğe yazılır:
  ```
  [-] A_dip: cizgiden uzak temas, karar verilmedi (...)  nokta x=4.10 y=3.75
  [-] A_dip: oyuncu temasi, karar verilmedi (...)
  ```
- Tekrar videoları ve olay bilgisi `kayit` klasörüne
  (`olay_0003_kam1.mp4`, `olay_0003.json`). Videolar 3 kat yavaştır.
- Tüm olaylar `kayit\hakem.log` dosyasına da yazılır (1 MB'de döner, 5 eski
  dosya saklanır). Bir sorun olursa bu dosyayı gönderin.
- Kararlar Unity'ye UDP ile gönderilir (`127.0.0.1:5005`).

Önceden çekilmiş videolarla: `baslat.bat --video kam1=video1.mp4 kam2=video2.mp4`

### 6.1 Geri sarma (son 2 dakika)
Program her iki telefonun son **120 saniyesini** bellekte tutar.

| Tuş | Görevi |
|---|---|
| **Boşluk (SPACE)** | Duraklat / canlıya dön |
| **Sol ok** (veya **A**) | 1 kare geri |
| **Sağ ok** (veya **D**) | 1 kare ileri |
| **Aşağı ok** (veya **S**) | 1 saniye geri |
| **Yukarı ok** (veya **W**) | 1 saniye ileri |
| **L** | Canlıya dön |
| **Q** (veya Esc) | Programdan çık |

- Duraklatınca iki telefon **aynı anda** durur. Üstte **DURAKLATILDI**,
  canlıya göre fark (ör. `-00:37.4`), her telefonun kare zamanı görünür;
  topun konumu ve verilen kararlar karelerin üstüne işaretlenir.
- Duraklatılmışken **kayıt ve kararlar devam eder**; yeni kararlar alt
  çubukta görünür.
- Ok tuşları çalışmazsa harf yedeklerini (A / D / W / S) kullanın.

**Bellek (RAM) ihtiyacı** (`geri_sarma` → `sure_sn`, `jpeg_kalitesi`, `olcek`):

| Ayar | 2 telefon × 120 sn |
|---|---|
| 1080p, `olcek` 1,0 (varsayılan) | **~1,1–2,3 GB** (sade görüntüde ölçülen 1,06 GB; kalabalık salon görüntüsünde ~2,3 GB) |
| 1080p, `olcek` 0,5 | ~0,6 GB |
| 720p, `olcek` 1,0 | ~1,0 GB |

12 GB RAM'li bilgisayarda varsayılan rahatça sığar. 8 GB veya daha az ise
`olcek` 0,5 yapın ya da 720p'ye geçin. Gerçek değer ekranın üst çubuğunda
(MB) yazar.

## 7. İşlemci yükü

`hiz_testi.bat` ile eski 4 çekirdekli bir i7 sınıfı makinede, 2 × 1080p30:

| Durum | Yük |
|---|---|
| Görüntü alma + top arama + ekran (geri sarmasız) | ~2,1 çekirdek (%52) |
| + geri sarma kaydı (JPEG, ayrı iş parçacığında) | +0,3 çekirdek |
| + takip ve temas hesabı | **toplam ~2,4 çekirdek (%60)** |
| `olcek` 0,5 ile | ~%57 |
| 720p ile | ~%52 |

Kare başına: top arama 11–13 ms, JPEG kaydı ~6 ms (`olcek` 0,5'te ~2 ms).
Temas hesabı atış başına ~0,1 sn sürer ve ayrı iş parçacığında çalışır,
görüntüyü yavaşlatmaz.

**Yük fazlaysa** (hiz_testi %80'i geçiyor veya kapanışta "kare atlandi"
yazıyorsa), sırayla:
1. `geri_sarma` → `olcek`: 0,5
2. Telefonları 720p yapın (DroidCam'de ve `ayarlar.json`'da 1280x720)
3. `tespit` → `islem_olcegi`: 0,4

## 8. Doğruluk (simülasyon sonuçları)

`test.bat` sonuçları: 30 fps, piksel gürültüsü, kayıp kareler, Wi-Fi/USB
zaman oynaması, gürültülü kalibrasyon, hava direnci ve topspin ile; her
satırda ~160 atış (dip çizgilere yakın + uzak). Hata = gerçek temas
noktasının çizgiye uzaklığındaki hata.

| Senaryo | Medyan hata | %90 | Yanlış karar | KARARSIZ | Top bulundu | Oyuncu temasına IN/OUT |
|---|---|---|---|---|---|---|
| **Önerilen: 4 m, 2 m, 1080p, Wi-Fi, düzenleme açık** | **0,6 cm** | 1,6 cm | **0 / 132** | %23 | %93 | **0 / 28** |
| 4 m, 1,5 m | 0,4 cm | 1,1 cm | 0 | %18 | %93 | 0 / 27 |
| 4 m, 3 m | 0,5 cm | 1,4 cm | 0 | %33 | %86 | 0 / 33 |
| 3 m, 1,5 m | 0,4 cm | 1,3 cm | 0 | %16 | %92 | 0 / 31 |
| 3 m, 2 m (+ yer işaretleri) | 0,5 cm | 1,5 cm | 0 | %32 | %96 | 0 / 29 |
| 3 m, 3 m (+ yer işaretleri) | 0,4 cm | 1,3 cm | 0 | %27 | %88 | 0 / 23 |
| 720p | 1,1 cm | 2,8 cm | 0 | %42 | %91 | 0 / 30 |
| 480p (DroidCam ücretsiz) | 1,6 cm | 4,2 cm | 0 | %60 | %94 | 1 / 31 |
| Wi-Fi, zaman düzenleme **kapalı** | 1,2 cm | 3,1 cm | 0 | %68 | %68 | 0 / 30 |
| USB, düzenleme açık | 0,6 cm | 1,5 cm | 0 | %21 | %93 | 0 / 27 |
| USB, düzenleme kapalı | 0,6 cm | 1,5 cm | 0 | %29 | %92 | 0 / 33 |
| 480p, Wi-Fi, düzenleme kapalı | 2,2 cm | 6,8 cm | 0 | %55 | %67 | 0 / 33 |

- **Gerçek sekmelerde yanlış IN/OUT hiçbir senaryoda yok.** Emin olunmayan atışlar KARARSIZ.
- Çizgiden uzak düşen atışlara hiçbir senaryoda karar verilmedi (doğru).
- **Sahte sekme (oyuncu teması):** yere değmeden oyuncuya çarpan topların
  %7–30'u ilk bakışta sekme gibi görünüyor; bunlar KARARSIZ veya "oyuncu
  temasi" olarak ayrılıyor. Son sütun bunlardan IN/OUT verilen sayıyı
  gösterir: yalnızca 480p'de 31'de 1 (bu yüzden 720p/1080p önerilir).
- **Top benzeri nesneler** (oyuncu kafası, eller, beyaz ayakkabı) varken:
  60 atışın 30'unda temas bulundu, 11 KARARSIZ, **0 yanlış**; nesneler
  yokken 45 bulundu.
- `demo.bat` (1080p, 20 atış): 13 karar, 11 doğru IN/OUT, 2 KARARSIZ
  (çizgiye 0,6 ve 1,8 cm), yanlış yok.

**Isınma:** Program her telefon için topun görüntüdeki büyüklüğünü ilk
**~4 iyi sekmede öğrenir** (`kalibrasyon\kam1_boyut.json`). İlk birkaç
atışta KARARSIZ biraz daha sık çıkar.

Gerçek sahada sonuçlar ışığa, telefonların sabitliğine ve kalibrasyonun
özenine bağlıdır. Simülasyon iyimser bir üst sınırdır.

## 9. Sınırlamalar

- **Yan çizgilere karar verilmez.** Yalnızca A ve B dip çizgileri; yan
  çizgiden en fazla 1 m dışarıdaki temaslar dikkate alınır.
- **Uzak köşe:** Telefondan uzak taraftaki (x ≈ 9) köşeye düşen toplar
  küçük görünür ve oyuncular arkasında kalabilir; KARARSIZ daha sık.
- **Tek görüntüden derinlik:** Topun telefona uzaklığı topun büyüklüğünden
  ve yörüngeden çıkarılır; taraf ise doğrudan görüntüden okunur. İkisi
  tutmazsa KARARSIZ verilir.
- **Yere çok yakın oyuncu temasları** (20–25 cm, ör. ayak) tek kamerayla
  yerden sekmeden her zaman ayırt edilemez; bunlar KARARSIZ çıkar.
- **Kalabalıkta** (top oyuncunun arkasında, top benzeri nesneler) topun
  temas anı bulunamayabilir; o atış için karar verilmez.
- **Neredeyse dikey inen toplar** (yatay hız < 2 m/s) güvenilir ölçülemez
  ve reddedilir.
- File teması, dokunma, ayak hatası gibi kararlar yoktur.

## 10. Sorun giderme

| Sorun | Çözüm |
|---|---|
| Telefon görüntüsü gelmiyor | DroidCam istemcisinin bağlı olduğunu ve `kaynak` numarasını `kameralari_listele.bat` ile kontrol edin. |
| Ekranda "GORUNTU GELMIYOR" | Wi-Fi koptu veya telefon uyudu. Program 3 sn'de bir yeniden bağlanmayı dener; telefonu şarja takın, ekran kapanmasını kapatın. |
| Görüntü yan / ters | `dondur`: 90, 180 veya 270 |
| Çok sık KARARSIZ | USB'ye geçin, 1080p kullanın, kalibrasyonu file / anten noktalarıyla yenileyin; telefonun tam çizgi uzantısında olduğunu kontrol edin. |
| Top bulunmuyor | Işığı artırın. Sahada başka hareketli şeyler varsa `tespit` → `maske` ile siyah-beyaz bir maske resmi verin (beyaz = bakılacak alan). Sarı-mavi top için `tespit` → `renk_filtresi`: `"voleybol"`. |
| Bilgisayar yavaş, kapanışta "kare atlandi (bilgisayar yavas)" yazıyor | Bkz. 7 (olcek 0,5 / 720p). |
| Bellek yetmiyor | `geri_sarma` → `olcek` 0,5 veya `sure_sn` 60. |
| Program garip davranıyor | `kayit\hakem.log` dosyasına bakın (veya gönderin). |

Diğer ayarlar (`takip`, `hesap` → `tek_kamera`, `sekme_dogrulama_tek_kamera`,
`karar` → `guven_katsayisi`) genelde değiştirilmez. `guven_katsayisi`
düşürülürse (ör. 1,5) daha az KARARSIZ çıkar ama hata riski artar.

## 11. Dört kameralı (stereo) kip

Eski kurulum (her yarı sahaya 2 kamera, toplam 4 kamera, tüm çizgiler)
**artık varsayılan değildir** ama kod duruyor. `ayarlar.json`'da `cizgiler`
yerine `yarilar` bölümü yazılırsa program bu kipte çalışır
(ör. `"yarilar": [{"ad": "A", "kameralar": ["kam1", "kam2"]}, ...]`).
Bu kipin testi `test_stereo.py` dosyasındadır.

## 12. Dosyalar

| Dosya | Görevi |
|---|---|
| `ana.py` | Ana program (canlı görüntü, geri sarma, kararlar) |
| `hakem/kamera.py` | Telefon / kameradan zaman damgalı kare okuma, zaman düzenleme, yeniden bağlanma |
| `hakem/tespit.py` | Görüntüde top adaylarını bulma |
| `hakem/takip2b.py` | Tek görüntüde top takibi, sekme sonrası yeniden yakalama |
| `hakem/tek_kamera.py` | Tek kameradan 3B yörünge oturtma, temas noktası, sahte sekme reddi, top boyutu öğrenme |
| `hakem/karar.py` | IN / OUT / KARARSIZ (görüntüden taraf kontrolü dahil) |
| `hakem/geri_sarma.py` | 2 dakikalık JPEG halka kaydı ve geri sarma |
| `hakem/yerlesim.py` | Önerilen telefon bakışı, sanal kamera (test ve demo için) |
| `hakem/kalibrasyon.py` | Kamera konumu ve odak hesabı |
| `hakem/saha.py` | Saha ölçüleri, kalibrasyon noktaları |
| `hakem/cikti.py` | Unity'ye gönderme (UDP 5005), tekrar videosu |
| `hakem/gunluk.py` | `kayit\hakem.log` olay günlüğü |
| `hakem/takip.py`, `ucgenleme.py`, `yorunge.py` | Dört kameralı (stereo) kip |
| `kalibre_et.py` | Kalibrasyon aracı |
| `demo.py`, `test_simulasyon.py`, `test_geri_sarma.py`, `test_stereo.py`, `hiz_testi.py` | Deneme ve testler |

## 13. Sonraki adımlar

- Unity 6 tarafı: 3B saha, izdüşüm animasyonu, karar ekranı (UDP 5005'i dinleyecek)
- Gerçek salonda çekilmiş videolarla deneme ve ayar
- File teması için titreşim sensörü (ESP32 + MPU6050)
