# Voleybol Çizgi Hakemi — Python Bölümü

Bu program kameralardan topu takip eder, topun yere değdiği noktayı **izdüşüm**
yöntemiyle hesaplar ve **IN / OUT / KARARSIZ** kararı verir. Her karar için
iki kameranın tekrar videosunu kaydeder ve sonucu ileride Unity'ye gönderir.

Python bilmenize gerek yok: her şey çift tıklanan `.bat` dosyalarıyla çalışır.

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

- **`demo.bat`**: Sanal bir sahada 8 atış üretir, iki sanal kameradan
  çekilmiş gibi videoya döker ve sistemi bu videolarla çalıştırır.
  Ekranda topun takibini, konsolda kararları görürsünüz. Konsolun başında
  **gerçek** temas noktaları da yazar, karşılaştırabilirsiniz.
  Tekrar videoları `demo\kayit` klasörüne kaydedilir.
  Sahada 3 sanal oyuncu da gezinir (gövde, kafa, eller, beyaz ayakkabılar);
  bunlar topu şaşırtmak içindir. Oyuncusuz denemek için `demo.bat --oyuncu 0`.
- **`test.bat`**: Doğruluk testi (ekran açmaz, ~3 dk sürer). Üç bölümü var:
  1. 300 atış yere düşer: temas noktası hatası ve kararlar.
  2. 200 atışın çoğunda top yere değmeden oyuncuya çarpar (0,2–1 m yükseklikte):
     sistem bunları "yerden sekme" sanıyor mu?
  3. 100 atış, sahada oyuncu kafası / eli / ayakkabısı gibi top benzeri
     nesnelerle: top yine doğru bulunuyor mu?
- **`hiz_testi.bat`**: Bu bilgisayar 4 kamerayı aynı anda işleyebilir mi? Kamera
  gerekmez, `ayarlar.json`'daki çözünürlüklerle 10 saniye test eder; her kameranın
  işlenen fps'ini, işlemcinin ne kadar dolduğunu ve gerekirse önerileri yazar.

## 3. Gerçek kameralarla kullanım

### 3.1 Kameraları bulma
Bütün kameraları takın ve **`kameralari_listele.bat`** çalıştırın. Program her
kameranın **numarasını** ve gerçekte verdiği çözünürlük/fps değerlerini yazar.
`kamera_ornekleri` klasöründe her numaranın görüntüsü olur, hangisinin hangi
kamera olduğunu buradan anlarsınız.

### 3.2 Ayarlar
`ayarlar.json` dosyasını Not Defteri ile açın. Her kamera için:

| Alan | Anlamı |
|---|---|
| `kaynak` | Kamera numarası (3.1'de bulduğunuz). Telefonla ağ üzerinden görüntü alıyorsanız adres de yazılabilir: örneğin Android **IP Webcam** uygulaması için `"http://192.168.1.20:8080/video"` (tırnak içinde). Çözünürlük ve fps o zaman telefondaki uygulamadan ayarlanır. |
| `genislik`, `yukseklik`, `fps` | Çözünürlük ve fps (kameranın desteklediği bir değer) |
| `mjpeg` | `true` kalsın (USB 2.0'da yüksek çözünürlük için gerekli) |
| `pozlama` | `null` = otomatik. Top bulanıksa `-6`, `-7` gibi değerler deneyin (küçük sayı = kısa pozlama). Işık iyi olmalı. |
| `yatay_gorus_acisi` | Kameranın görüş açısı (A4Tech PK-910H için 70). Kalibrasyon bunu düzeltir, yaklaşık olması yeter. |

`yarilar` bölümünde hangi iki kameranın aynı yarı sahayı gördüğü yazar.
Varsayılan: A yarısı `kam1` + `kam2`, B yarısı `kam3` + `kam4`.

### 3.3 Kameraların yerleşimi
Her yarı için **iki kamera**, farklı açılardan, **yüksekten**:

Çizimli anlatım: `voleybol-hakem/kamera-yerlesimi.png`.

- **Dip çizgi arkası:** sahanın ortası hizasında, dip çizginin ~6 m gerisinde,
  ~5 m yükseklikte, sahanın ortasına (fileye doğru) bakar.
- **File köşesi:** yan çizginin ~4 m dışında, fileyi ~3 m geçmiş, ~4 m
  yükseklikte, kendi yarısının ortasına çapraz bakar.

70°'lik webcam'ler dar açılıdır: kamera sahaya çok yakın olursa kendi dip
çizgisini göremez. Kurduktan sonra **her iki kameranın da yarı sahanın 4
köşesini ve çizgilerin dışında ~1 m'lik bölgeyi** gördüğünü kontrol edin.

Kameralar **kesinlikle oynamamalı**. Oynarsa kalibrasyonu yenileyin.

### 3.4 Kalibrasyon
**`kalibrasyon.bat`** çalıştırın. Her kamera için bir görüntü açılır, üstte
tıklamanız gereken noktanın adı yazar:

| Nokta | Yeri |
|---|---|
| `A_dip_sol`, `A_dip_sag` | A yarısının dip çizgisi ile yan çizgilerin köşeleri |
| `A_hucum_sol`, `A_hucum_sag` | A yarısının 3 m (hücum) çizgisinin yan çizgilere değdiği yerler |
| `orta_sol`, `orta_sag` | Orta çizginin (file altı) yan çizgilere değdiği yerler |
| `B_...` | Aynı noktalar B yarısında |
| `file_ust_sol`, `file_ust_sag` | File üst bandının yan çizgi hizasındaki noktası (anten dibi) |

"Sol" taraf `x = 0` yan çizgisidir. A dip çizgisinden fileye bakarken
**sol** taraftaki yan çizgi. Bütün kameralarda aynı tarafı "sol" kabul edin.

- Noktayı görüyorsanız **çizgilerin dış köşesine** tıklayın (sağ üstte büyüteç var).
- Görünmüyorsa **N** tuşuyla atlayın. **Z** geri alır. **Enter** bitirir.
- En az **6 nokta** gerekli. File üst noktaları doğruluğu çok artırır.
- Sonunda hesaplanan saha çizgileri yeşil olarak görüntünün üstüne çizilir.
  Gerçek çizgilerle **örtüşüyorsa S** ile kaydedin, örtüşmüyorsa **R** ile
  baştan yapın. Hata 2 pikselin altında olmalı.

File yüksekliği `ayarlar.json` içinde `file_yuksekligi_m` (erkek 2,43 / kadın 2,24).

### 3.5 Top rengi (isteğe bağlı)
Varsayılan olarak renge bakılmaz (`"renk_filtresi": null`). Sarı-mavi bir
voleybol topu (Mikasa V200W gibi) kullanıyorsanız `tespit` bölümünde:

```
"renk_filtresi": "voleybol",
"renk_kullanimi": "puan"
```

- `"puan"`: sarı-mavi olan adaylar öne çıkar, ama renk tutmasa da top bulunur
  (ışık değişince güvenli seçenek).
- `"zorunlu"`: sadece sarı-mavi pikseller aranır. Sahada sarı/mavi forma veya
  pano varsa kullanmayın.
- Kendi renk aralığınızı da yazabilirsiniz: `[[[18,90,90],[38,255,255]], ...]`
  (HSV alt / üst sınırları).

### 3.6 Çalıştırma
**`baslat.bat`**. Ekranda dört kamera görünür. Hareket eden top benzeri her
şey ince gri daireyle, sistemin top olarak seçtiği nesne kalın sarı daireyle
işaretlenir. Her temas için konsolda şöyle bir satır çıkar:

```
[3] A yarisi: OUT  sag_yan_cizgi  +6.7 cm (hata payi +/-6.1 cm)
```

- `+` sayı: top izi çizginin o kadar dışında. `-` sayı: çizgiye değmiş / içeride.
- **KARARSIZ**: ölçülen mesafe hata payından küçük. Tekrar videosuna bakın.
- Tekrar videoları ve olay bilgisi `kayit` klasörüne kaydedilir
  (`olay_0003_kam1.mp4`, `olay_0003.json`). Videolar 3 kat yavaştır.
- Çıkmak için görüntü penceresinde **Q**.
- Bütün olaylar (kararlar, uyarılar, hatalar) ayrıca `kayit\hakem.log`
  dosyasına yazılır. Dosya 1 MB'yi geçince eskisi `hakem.log.1` olur
  (en fazla 5 eski dosya saklanır). Bir sorun olursa bu dosyayı gönderin.

Önceden çekilmiş videolarla çalıştırmak için:
```
baslat.bat --video kam1=video1.mp4 kam2=video2.mp4
```
Videolar bitince program kendiliğinden kapanır (son tekrar videoları
kaydedildikten sonra).

### 3.7 Oyuncu teması ve sahte sekme
Top yere değmeden bir oyuncuya (manşet, plonjon, ayak) çarpıp yön
değiştirirse, bu bir "yerden sekme" değildir ve çizgi kararı verilmemelidir.
Sistem her sekmeyi kontrol eder:

- Sekmeden önceki ve sonraki yörüngeler **yerde** (top yarıçapı yüksekliğinde)
  buluşuyor mu?
- Top yerden sekmiş gibi mi çıktı? (Yerden sekmede top hızının en fazla ~%80'i
  ile yukarı çıkar; bir vuruşta bundan çok daha hızlı çıkabilir.)
- Yatay yönü veya hızı birden değişti mi? (Yerden sekmede değişmez.)
- Top inerken yeterince hızlı mıydı ve sahaya yakın mı?

Bunlardan biri tutmazsa konsolda karar yerine şu çıkar:
```
[-] A yarisi: oyuncu temasi, karar verilmedi (temas yerden 37 cm yukarida)
```
Ölçüm bu kontrolleri yapacak kadar net değilse (ör. inişte top az görüldü)
sistem tahmin yürütmez, **KARARSIZ** der ve sebebini yazar. Bu kontroller
`hesap` → `sekme_dogrulama` ile ayarlanır (aşağıdaki tabloya bakın).

### 3.8 Kamera koparsa
Bir kameradan 1,5 saniye görüntü gelmezse (kablo çıktı, USB takıldı) program
durmaz:

- Konsolda ve ekranda o kameranın üstünde kırmızı **GORUNTU GELMIYOR** uyarısı
  çıkar, alt çubukta "A: CALISMIYOR" yazar.
- Program 3 saniyede bir kamerayı yeniden açmayı dener. Görüntü gelince
  "goruntu tekrar geliyor" yazar ve o yarı kaldığı yerden devam eder.
- Diğer yarı bu sırada normal çalışmaya devam eder.
- Programın içinde beklenmeyen bir hata olursa program kapanmaz; hata
  konsola kısaca, ayrıntısıyla `kayit\hakem.log` dosyasına yazılır.

### 3.9 Yeni ayarlar (`ayarlar.json`)
Bunları genelde değiştirmeniz gerekmez.

| Ayar | Varsayılan | Anlamı |
|---|---|---|
| `tespit` → `aday_sayisi` | 8 | Her karede en fazla kaç top adayı tutulur. Sahada çok hareket varsa 10–12 yapılabilir (biraz daha yavaş). |
| `tespit` → `renk_filtresi` | `null` | `"voleybol"` = sarı-mavi top (bkz. 3.5) |
| `tespit` → `renk_kullanimi` | `"puan"` | `"puan"` veya `"zorunlu"` (bkz. 3.5) |
| `takip` → `kayip_tolerans_s` | 0,4 | Top bu kadar süre görünmezse (oyuncunun arkasında kaldı) takip yine sürer, yeri tahmin edilir. |
| `takip` → `en_az_hiz_mps` | 4 | Bundan yavaş hareket eden nesne top sayılmaz (yürüyen oyuncu, sallanan el). |
| `takip` → `onay_kare_sayisi` | 5 | Yeni bir nesnenin top kabul edilmesi için kaç karede görülmesi gerekir. |
| `takip` → `boyut_toleransi` | 2,5 | Görüntüdeki büyüklüğün, o uzaklıktaki 21 cm'lik topa ne kadar uyması gerektiği (kat). |
| `hesap` → `saat_belirsizligi_ms` | 1 | Kameralar arası saat farkındaki kalan belirsizlik. Hata payına eklenir. |
| `hesap` → `sekme_dogrulama` → `acik` | `true` | `false` yapılırsa oyuncu teması kontrolü kapanır (önerilmez). |
| `... ` → `yukseklik_toleransi_m` | 0,05 | Temas noktası yerden bu kadar (+ ölçüm hatası) yukarıdaysa oyuncu teması sayılır. |
| `... ` → `en_fazla_sekme_katsayisi` | 1,0 | Top yerden inişindeki dikey hızından daha hızlı çıkamaz. |
| `... ` → `en_fazla_yon_degisimi_derece` | 45 | Sekmede yatay yön bundan fazla değişirse oyuncu teması sayılır. |
| `... ` → `en_az_inis_hizi_mps` | 2 | Bundan yavaş inen top (havada asılı / taşınan) yerden sekmiş sayılmaz. |
| `... ` → `alan_payi_m` | 5 | Sahanın bu kadar dışındaki "sekmeler" dikkate alınmaz. |
| `kamera_gozetimi` → `durma_esigi_sn` | 1,5 | Bu kadar süre görüntü gelmezse kamera "çalışmıyor" sayılır. |
| `kamera_gozetimi` → `yeniden_dene_sn` | 3 | Yeniden bağlanma denemeleri arası süre. |

## 4. Doğruluk (simülasyon sonuçları)

`test.bat` sonuçları (30 fps, 1080p, piksel gürültüsü, %10 kayıp kare,
kameralar arası saat farkı, gürültülü kalibrasyon, hava direnci ve topspin ile):

**1. Yere düşen 300 atış**
- Temas noktası hatası: **medyan ~2,5 cm**, %90'ı 5,3 cm'nin altında,
  en kötü 14 cm (eskiden en kötü 55 cm idi; tutarsız ölçümler artık eleniyor)
- Kameralar arası saat farkı otomatik bulunuyor (ortalama ~2 ms hata)
- Karar verilen atışlarda **yanlış karar yok**. Çizgiye çok yakın düşen
  atışlarda sistem "KARARSIZ" diyor. Gerçek sekmelerin %98'i yerden sekme
  olarak kabul ediliyor, kalanı KARARSIZ.

**2. Oyuncu temasları (yere değmeden, 0,2–1 m yükseklikte)**
- Eski sürüm bunların %27'sini sekme sanıyordu ve %26'sında yanlış IN/OUT
  veriyordu.
- Yeni sürüm: %8'i sekme gibi görünüyor ama bunların **hiçbirinde IN/OUT
  verilmiyor** (hepsi KARARSIZ). Bunlar neredeyse hep yerden 20–30 cm
  yükseklikteki temaslar (ör. yere çok yakın ayak teması); bu yükseklikte
  iki kamerayla yerden sekmeden ayırt etmek zor.

**3. Top benzeri nesneler (oyuncu kafası, elleri, beyaz ayakkabılar, lekeler)**
- Eski sürüm bu durumda topu hiç bulamıyordu (100 atışın 100'ünde temas yok).
- Yeni sürüm: 100 atışın 80'inde temas bulunuyor, **yanlış karar yok**,
  temas hatası medyan 2,8 cm (nesneler yokken 2,4 cm).

**Hız:** `hiz_testi.bat` ile 4 kamera (2×720p + 2×1080p) eski bir 4 çekirdekli
i7'de yaklaşık 1,7 çekirdek dolduruyor (%42; önceki sürüm %35 idi).

Gerçek sahada sonuçlar ışığa, kameraların sabitliğine ve kalibrasyonun
özenine bağlıdır. Simülasyon iyimser bir üst sınırdır.

## 5. Sorun giderme

| Sorun | Çözüm |
|---|---|
| Kamera açılmıyor | `kameralari_listele.bat` ile numarayı kontrol edin. Kameraları farklı USB portlarına dağıtın. |
| fps 30'dan düşük | Ortam karanlık. Işığı artırın veya `pozlama` ayarlayın. |
| Top bulunmuyor | Işık, top boyutu (`tespit` → `min_yaricap_px`). Hareketli başka şeyler varsa `tespit` → `maske` ile siyah-beyaz bir maske resmi verin (beyaz = bakılacak alan). |
| Çok fazla yanlış tespit | `tespit` → `hareket_esigi` değerini artırın (ör. 40). Sarı-mavi top kullanıyorsanız `renk_filtresi` = `"voleybol"` yapın. |
| Sarı daire topu değil oyuncunun kafasını / elini takip ediyor | `renk_filtresi` = `"voleybol"` deneyin. `takip` → `en_az_hiz_mps` değerini 5'e çıkarın. |
| Top bir an kayboluyor, takip kopuyor | `takip` → `kayip_tolerans_s` değerini 0,6'ya çıkarın. |
| Gerçek sekmede "oyuncu temasi, karar verilmedi" | Kalibrasyonu yenileyin (file üstü noktalarıyla). Sık oluyorsa `sekme_dogrulama` → `yukseklik_toleransi_m` değerini 0,08'e çıkarın. |
| Ekranda "GORUNTU GELMIYOR" | Kablo / USB bağlantısını kontrol edin. Program kendisi yeniden bağlanmayı dener; hep oluyorsa kamerayı başka bir USB portuna takın. |
| Program garip davranıyor | `kayit\hakem.log` dosyasına bakın (veya gönderin). |
| Çok sık KARARSIZ | Kalibrasyonu daha özenli yapın, file üstü noktalarını ekleyin. Gerekirse `karar` → `guven_katsayisi` değerini 1,5'e düşürün (daha az kararsız, ama hata riski biraz artar). |

## 6. Dosyalar

| Dosya | Görevi |
|---|---|
| `hakem/saha.py` | Saha ölçüleri, çizgiye mesafe |
| `hakem/kamera.py` | Kameradan zaman damgalı kare okuma, kopan kamerayı yeniden açma |
| `hakem/tespit.py` | Görüntüde top adaylarını bulma (şekil + isteğe bağlı renk) |
| `hakem/takip.py` | İki kamerada adayları eşleştirme, 3B top takibi (yerçekimli Kalman) |
| `hakem/gunluk.py` | `kayit\hakem.log` olay günlüğü |
| `hakem/kalibrasyon.py` | Kamera konumu ve odak hesabı |
| `hakem/ucgenleme.py` | İki kameradan 3B konum, kamera saat farkı tahmini |
| `hakem/yorunge.py` | Sekme bulma, yerden sekme / oyuncu teması ayrımı, izdüşüm ile temas noktası ve hata payı |
| `hakem/karar.py` | IN / OUT / KARARSIZ |
| `hakem/cikti.py` | Unity'ye gönderme (UDP 5005), tekrar videosu |
| `ana.py` | Ana program |

## 7. Sonraki adımlar

- Unity 6 tarafı: 3B saha, izdüşüm animasyonu, karar ekranı (UDP 5005'i dinleyecek)
- File teması için titreşim sensörü (ESP32 + MPU6050)
- Tek kameranın gördüğü durumlar için ek hesap
