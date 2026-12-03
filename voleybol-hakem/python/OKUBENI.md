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
- **`test.bat`**: 300 atışlık doğruluk testi (ekran açmaz, 1–2 dk sürer).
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
| `kaynak` | Kamera numarası (3.1'de bulduğunuz) |
| `genislik`, `yukseklik`, `fps` | Çözünürlük ve fps (kameranın desteklediği bir değer) |
| `mjpeg` | `true` kalsın (USB 2.0'da yüksek çözünürlük için gerekli) |
| `pozlama` | `null` = otomatik. Top bulanıksa `-6`, `-7` gibi değerler deneyin (küçük sayı = kısa pozlama). Işık iyi olmalı. |
| `yatay_gorus_acisi` | Kameranın görüş açısı (A4Tech PK-910H için 70). Kalibrasyon bunu düzeltir, yaklaşık olması yeter. |

`yarilar` bölümünde hangi iki kameranın aynı yarı sahayı gördüğü yazar.
Varsayılan: A yarısı `kam1` + `kam2`, B yarısı `kam3` + `kam4`.

### 3.3 Kameraların yerleşimi
Her yarı için **iki kamera**, farklı açılardan, **yüksekten**:

- **Dip çizgi arkası:** sahanın ortası hizasında, dip çizginin ~5 m gerisinde,
  ~4,5 m yükseklikte, sahanın ortasına (fileye doğru) bakar.
- **File köşesi:** yan çizginin ~3 m dışında, fileyi ~2 m geçmiş, ~4 m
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

### 3.5 Çalıştırma
**`baslat.bat`**. Ekranda dört kamera görünür, bulunan top sarı daire ile
işaretlenir. Her temas için konsolda şöyle bir satır çıkar:

```
[3] A yarisi: OUT  sag_yan_cizgi  +6.7 cm (hata payi +/-6.1 cm)
```

- `+` sayı: top izi çizginin o kadar dışında. `-` sayı: çizgiye değmiş / içeride.
- **KARARSIZ**: ölçülen mesafe hata payından küçük. Tekrar videosuna bakın.
- Tekrar videoları ve olay bilgisi `kayit` klasörüne kaydedilir
  (`olay_0003_kam1.mp4`, `olay_0003.json`). Videolar 3 kat yavaştır.
- Çıkmak için görüntü penceresinde **Q**.

Önceden çekilmiş videolarla çalıştırmak için:
```
baslat.bat --video kam1=video1.mp4 kam2=video2.mp4
```

## 4. Doğruluk (simülasyon sonuçları)

300 atışlık testte (30 fps, 1080p, piksel gürültüsü, kayıp kareler, kameralar
arası saat farkı, gürültülü kalibrasyon, hava direnci ve topspin ile):

- Temas noktası hatası: **medyan ~2,6 cm**, atışların %90'ında 6 cm'nin altında
- Kameralar arası saat farkı otomatik bulunuyor (ortalama ~2 ms hata)
- Karar verilen atışlarda **yanlış karar yok**. Çizgiye çok yakın düşen
  atışlarda sistem "KARARSIZ" diyor.

Gerçek sahada sonuçlar ışığa, kameraların sabitliğine ve kalibrasyonun
özenine bağlıdır. Simülasyon iyimser bir üst sınırdır.

## 5. Sorun giderme

| Sorun | Çözüm |
|---|---|
| Kamera açılmıyor | `kameralari_listele.bat` ile numarayı kontrol edin. Kameraları farklı USB portlarına dağıtın. |
| fps 30'dan düşük | Ortam karanlık. Işığı artırın veya `pozlama` ayarlayın. |
| Top bulunmuyor | Işık, top boyutu (`tespit` → `min_yaricap_px`). Hareketli başka şeyler varsa `tespit` → `maske` ile siyah-beyaz bir maske resmi verin (beyaz = bakılacak alan). |
| Çok fazla yanlış tespit | `tespit` → `hareket_esigi` değerini artırın (ör. 40). |
| Çok sık KARARSIZ | Kalibrasyonu daha özenli yapın, file üstü noktalarını ekleyin. Gerekirse `karar` → `guven_katsayisi` değerini 1,5'e düşürün (daha az kararsız, ama hata riski biraz artar). |

## 6. Dosyalar

| Dosya | Görevi |
|---|---|
| `hakem/saha.py` | Saha ölçüleri, çizgiye mesafe |
| `hakem/kamera.py` | Kameradan zaman damgalı kare okuma |
| `hakem/tespit.py` | Görüntüde topu bulma |
| `hakem/kalibrasyon.py` | Kamera konumu ve odak hesabı |
| `hakem/ucgenleme.py` | İki kameradan 3B konum, kamera saat farkı tahmini |
| `hakem/yorunge.py` | Sekme bulma, izdüşüm ile temas noktası ve hata payı |
| `hakem/karar.py` | IN / OUT / KARARSIZ |
| `hakem/cikti.py` | Unity'ye gönderme (UDP 5005), tekrar videosu |
| `ana.py` | Ana program |

## 7. Sonraki adımlar

- Unity 6 tarafı: 3B saha, izdüşüm animasyonu, karar ekranı (UDP 5005'i dinleyecek)
- File teması için titreşim sensörü (ESP32 + MPU6050)
- Tek kameranın gördüğü durumlar için ek hesap
