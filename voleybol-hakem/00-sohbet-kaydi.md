# Voleybol Çizgi ve File Hakem Sistemi — Sohbet Kaydı

Tarih: 2–3 Aralık 2026
Amaç: Voleybol sahasında file ve çizgi kararları için evde, düşük maliyetle, kendi kamera sistemimizi kurmak.

---

## 1. Profesyonel sistemler nasıl çalışır?

- Sahanın çevresinde 8–16 yüksek hızlı kamera (150–500+ fps) bulunur.
- Maçtan önce kalibrasyon yapılır: sahanın 3B modeli çıkarılır, her kameranın konumu, açısı ve lens bozulması hesaplanır.
- Top her karede otomatik bulunur. Birden fazla kameradan **üçgenleme** ile 3B konum hesaplanır.
- Yörünge ve fizik modeliyle yere temas anı ve noktası bulunur. Topun herhangi bir kısmı çizgiye değerse IN sayılır. Hata payı milimetre düzeyindedir.
- File teması, anten ve blok teması çoğunlukla çok açılı ağır çekim video incelemesiyle (challenge) karara bağlanır. Bazı sistemlerde file titreşim sensörü de kullanılır.

## 2. Ev yapımı sistem: temel fikirler

- Yazılım: Python + OpenCV (ücretsiz).
- Kalibrasyon: saha köşelerine tıklanarak homografi / kamera kalibrasyonu.
- Top tespiti: renk filtresi + hareket farkı veya YOLO.
- Temas anı: topun dikey hareketinin aşağıdan yukarıya döndüğü an.
- Tekrar: son ~10 saniye sürekli bellekte tutulur, itirazda ağır çekim gösterilir.
- File teması: ESP32 + ivmeölçer (MPU6050) ile titreşim sensörü (~250–400 TL) ve/veya fileye bakan kamera.
- Çizgiye çok yakın düşen toplarda sistem "kararsız" deyip görüntüyü göstermeli.

## 3. FPS ve çözünürlük konusunda varılan sonuçlar

- Webcam firmware'i değiştirilerek fps artırılamaz. Sınır sensör, kamera çipi ve USB bant genişliğidir.
- Asıl hata kaynağı genelde **fps**, çözünürlük değil:

| FPS | Top (80 km/s) iki kare arasında |
|---|---|
| 30 | ~74 cm |
| 60 | ~37 cm |
| 120 | ~18 cm |
| 240 | ~9 cm |

- Dar alana bakan kamerada düşük çözünürlük bile yeterli olabilir (ör. 320 px / 3 m ≈ 0,9 cm/piksel).
- Alt-piksel ölçüm, yörünge hesabı ve "kararsız bölge" hatayı azaltır.
- Eski webcam'lerde: güçlü ışık, otomatik pozlamayı kapatma, kısa pozlama, MJPEG modu, kameraları farklı USB denetleyicilerine dağıtma, aktif USB uzatma kablosu.

## 4. Kamera yerleşimi (karar verilen)

Her yarı saha için 2 kamera, toplam 4 kamera:
- **Dip çizgilerin arkasında, yüksekte** (her yarıya 1 kamera, sahaya boylamasına bakıyor)
- **File köşelerinde, yüksekte (3–4 m)** (her biri bir yarıyı çapraz görüyor)

İki kamera arasındaki ~45–60° açı farkı üçgenleme için uygundur.
Kameralar sabit olacak, takibi yazılım yapacak (motorlu pan-tilt önerilmedi: yavaş ve kalibrasyonu bozar).

Beklenen başarı (basit yöntemle):
- Yan çizgiler: iyi
- Dip çizgi: orta (dip kamerası çizgiyi karşıdan gördüğü için)
- File teması: kısmi (titreşim sensörü önerilir)
- Anten: makul

3 cm altı hassasiyet için ideal olan, çizgi hizasında alçağa konmuş 120–240 fps kameralardı (PS3 Eye, ELP/Arducam USB 240 fps). Bu seçenek şimdilik ertelendi.

## 5. Elimizdeki kameralar

| Kamera | Özellik | Önerilen yer |
|---|---|---|
| **A4Tech PK-910H** | Gerçek 1080p, 30 fps, 70° görüş, sabit odak, USB 2.0 | File köşesi, yüksekte |
| **Sony Xperia XA1 Ultra** (telefon) | 1080p, 30 fps, ağır çekim yok. DroidCam / IP Webcam ile kamera olarak | File köşesi, yüksekte |
| **Everest SC-HD01** | Ucuz, 720p/1080p (belirsiz), 30 fps | Dip çizgi arkası |
| **Microcase ZR806 (AL5151)** | 720p (bazı ilanlarda Full HD), muhtemelen 30 fps | Dip çizgi arkası |

Notlar:
- Bütün kameralar 30 fps sınıfında.
- OBS Studio'da (Video Yakalama Aygıtı → Çözünürlük/FPS türü: Özel) gerçek modlar kontrol edilmeli.
- 240 fps telefon fikri (ikinci el iPhone 7/8, Galaxy S8/S9) şimdilik **iptal edildi**.

## 6. Ana yöntem: İZDÜŞÜM (yörünge) takibi — karar verildi

30 fps'in zayıflığını yazılımla telafi etmek:
1. Top yere inerken 5–10 karede görünür.
2. Aynı yarıyı gören iki kameradan her karede topun 3B konumu hesaplanır.
3. Noktalara fizik modeli oturtulur (yerçekimi, hava direnci, yaklaşık dönüş etkisi).
4. Yörünge yere kadar uzatılır → temas noktası.
5. Sekme sonrası yörünge de hesaplanır. İki yörüngenin kesişimi temas noktasını doğrular.

Beklenen hata payı:
- İyi ışık, iki kamera topu net görüyor: **~2–4 cm**
- Sert smaç / bulanık top: ~4–6 cm
- Top kapanıyor / tek kamera görüyor: 6–10 cm veya karar yok

Dikkat edilecekler:
- **Kamera senkronizasyonu** (en kritik konu): webcam'ler arasında 0–33 ms fark olur. Zaman damgası + yazılımla zaman farkı tahmini yapılacak.
- Topun dönüşü (topspin, float servis)
- Hareket bulanıklığı → kısa pozlama ve güçlü ışık
- Oyuncuların topu kapatması
- Dikkatli kalibrasyon

## 7. Gösterim: gerçek görüntü + izdüşüm animasyonu — karar verildi

1. Gerçek görüntü ağır çekimde tekrar edilir, üzerine topun yolu çizilir.
2. 3B saha animasyonuna geçilir: top hesaplanan yörüngede iner, kamera temas noktasına yaklaşır.
3. Yerde oval temas izi gösterilir.
4. Büyük **IN** (yeşil) / **OUT** (kırmızı) yazısı, altında çizgiye mesafe ve hata payı.
5. Hata payı mesafeden büyükse: "Kesin karar verilemedi" + gerçek görüntü yakın planda.

Not: Animasyon hassasiyeti artırmaz, sadece hesaplanan sonucu anlaşılır gösterir. Gerçek görüntü her zaman yanında sunulmalı.

## 8. Sistem mimarisi — karar verildi

Kullanıcı Unity 6 biliyor, Python bilmiyor. **Karma sistem** seçildi:

```
[4 Webcam] → [Python: görüntü işleme] → (UDP / JSON) → [Unity 6: animasyon + ekran]
```

**Python tarafı** (Claude yazacak, kullanıcı sadece `baslat.bat` ile çalıştıracak):
- Zaman damgalı kamera kaydı
- Kalibrasyon aracı
- Top tespiti ve takibi
- 3B konum + izdüşüm hesabı
- IN/OUT kararı + hata payı
- Tekrar videolarının kaydı
- Sonuçların Unity'ye gönderilmesi
- Ayarlar `ayarlar.json` dosyasında (kodu açmaya gerek yok)

**Unity 6 tarafı** (kullanıcı yönetecek, C# betikleri Claude hazırlayacak):
- 3B saha, file, çizgiler, top
- Yörünge animasyonu, temas izi, kamera hareketi
- IN/OUT ekranı, hata payı
- Gerçek tekrar videosunun oynatılması
- Hakem paneli (itiraz, skor)

Örnek veri (Python → Unity):
```json
{
  "olay": "temas",
  "zaman": 1733212345.482,
  "yorunge": [[0.0, 0.0, 0.0, 0.0]],
  "temas_noktasi": [4.47, 8.98],
  "en_yakin_cizgi": "dip_cizgi_A",
  "cizgiye_mesafe_cm": 1.8,
  "hata_payi_cm": 2.5,
  "karar": "IN",
  "video": ["kayit/kam1_0042.mp4", "kayit/kam3_0042.mp4"]
}
```
Koordinatlar metre cinsinden; sahanın bir köşesi (0,0). Saha 9 m × 18 m.

Sistem kullanıcının **kendi bilgisayarında** çalışacak.

## 9. Geliştirme sırası

1. Unity prototipi: saha, top, örnek yörüngeyle izdüşüm animasyonu + IN/OUT ekranı (kamerasız test)
2. Python: kamera bağlantısı + kalibrasyon
3. Python: top takibi + izdüşüm hesabı
4. Python → Unity canlı bağlantı
5. Tekrar videosu: gerçek görüntü + animasyon
6. Sahada test ve ince ayar
7. (İleride) File titreşim sensörü (ESP32 + MPU6050), yüksek fps çizgi kameraları

## 10. Açık sorular / yapılacaklar

- [ ] Bilgisayar işletim sistemi (Windows?) ve Python kurulumu
- [ ] Her kameradan kaç adet olduğu
- [ ] OBS ile kameraların gerçek çözünürlük/fps modlarının listesi
- [ ] Proje bu repoda `voleybol-hakem/` klasöründe mi kalacak, yoksa ayrı bir repo mu açılacak?
- [ ] Unity prototipiyle başlanması

---

## 11. İlerleme (3 Aralık 2026)

Kararlar:
- Bilgisayar: **Windows**.
- Önce **Python** tarafı yapılacak, Unity sonra.
- Kod burada yazılıp GitHub'a gönderilecek, kullanıcı ZIP olarak indirip kendi bilgisayarında çalıştıracak.

Yapılanlar (`voleybol-hakem/python/`, ayrıntılar `OKUBENI.md`'de):
- Kamera okuma (zaman damgalı), top tespiti, kalibrasyon aracı, iki kameradan 3B konum,
  kameralar arası saat farkının otomatik bulunması, izdüşüm ile temas noktası + hata payı,
  IN/OUT/KARARSIZ kararı, tekrar videosu, Unity'ye UDP gönderimi.
- Windows için çift tıklanan dosyalar: `kurulum.bat`, `demo.bat`, `test.bat`,
  `kameralari_listele.bat`, `kalibrasyon.bat`, `baslat.bat`.
- Kamerasız demo ve 300 atışlık simülasyon testi.

Simülasyondan öğrenilenler:
- 70°'lik webcam'ler dar: kamera sahaya çok yakın olursa kendi dip çizgisini göremiyor.
  Önerilen yer: dip kamerası dip çizginin ~5 m gerisinde, ~4,5 m yükseklikte;
  file köşesi kamerası yan çizginin ~3 m dışında, fileyi ~2 m geçmiş, ~4 m yükseklikte.
- Top çizgi dışına sekince kadrajdan çıkabiliyor. Bu durumda sadece iniş yolu uzatılıyor.
- Sonuç (30 fps, 1080p): temas noktası hatası medyan ~2,6 cm, %90'ı 6 cm altında.
  Karar verilen atışlarda yanlış karar yok, çizgiye çok yakın atışlarda "KARARSIZ".

---

## 12. İlerleme: güvenilirlik iyileştirmeleri (3 Aralık 2026)

Yapılanlar (`voleybol-hakem/python/`, ayrıntılar `OKUBENI.md` 3.5–3.9 ve 4. bölümde):
- **Sahte sekme reddi:** Her sekme fizikle kontrol ediliyor (yörüngeler yerde buluşuyor mu,
  sekme katsayısı makul mü, yatay yön/hız değişti mi, iniş hızı, saha yakınlığı). Yere
  değmeyen oyuncu temasları "oyuncu temasi, karar verilmedi" olarak günlüğe yazılıyor;
  ölçüm yetersizse KARARSIZ. Simülasyonda oyuncu temaslarında yanlış IN/OUT: %26 → %0.
- **Sağlam takip:** Tespit her karede birden çok aday veriyor; iki kamera arasında geometri
  (yeniden projeksiyon + top boyutu) ile eşleştirme, yerçekimli 3B Kalman takip (kısa
  kayıplarda tahminle devam). İsteğe bağlı sarı-mavi voleybol rengi (`"renk_filtresi": "voleybol"`).
  Kafa/el/ayakkabı gibi top benzeri nesneler varken eski sürüm topu hiç bulamıyordu,
  yeni sürüm 100 atışın 80'inde buluyor, yanlış karar yok.
- **Dayanıklılık:** Kamera donarsa/koparsa uyarı + otomatik yeniden bağlanma, diğer yarı
  çalışmaya devam ediyor; iş parçacıklarındaki hatalar programı durdurmuyor;
  `kayit/hakem.log` dönen günlük dosyası.
- Demo'ya sanal oyuncular eklendi (`demo.bat --oyuncu 0` ile kapatılabilir), test 3 bölüm oldu.
- İşlemci yükü (4 kamera): %35 → %42.

Kalan sınırlamalar: yere çok yakın (20–30 cm) oyuncu temasları yerden sekmeden
ayrılamıyor (KARARSIZ veriliyor); oyuncu topa çok yakınken gerçek sekme ara sıra
"oyuncu temasi" sayılabiliyor (karar verilmiyor, yanlış karar değil).

## 13. Karar: 2 telefon (DroidCam), yalnızca dip çizgiler (5 Aralık 2026)

**Karar:** Varsayılan kurulum artık 4 webcam değil, **DroidCam ile bağlı 2 telefon**.
Her telefon bir **dip çizginin uzantısında** durur (yan çizginin ~4 m dışında, ~2 m
yükseklikte, sahaya ~9° dönük, ~15° aşağı bakar) ve yalnızca o dip çizgiye karar verir.
Varsayılan çözünürlük her iki telefonda **1920x1080 @ 30** (DroidCam Pro; ücretsiz sürüm 480p).
Çizim: `kamera-yerlesimi-2-telefon.png`. 4 kameralı stereo kip kodda duruyor ama varsayılan değil.

Yapılanlar (`voleybol-hakem/python/`, ayrıntılar `OKUBENI.md`):
- **Tek kamera hesabı:** Telefon çizginin dikey düzleminde olduğu için çizgi görüntüde tek
  bir çizgi; topun izinin hangi tarafta olduğu görüntüden okunuyor. Ayrıca tek kameradan
  3B balistik yörünge oturtuluyor (top boyutu ipucu, boyut ilk ~4 sekmede öğreniliyor).
  3B sonuç ile görüntüdeki taraf tutmazsa **KARARSIZ**.
- Yalnızca çizgiye ~1,5 m yakın (yan çizgilerden en fazla 1 m dışarı) temaslara karar;
  diğerleri ve oyuncu temasları günlüğe yazılıyor. Sahte sekme reddi tek kameraya uyarlandı.
- Telefon zamanlarındaki Wi-Fi/USB oynaması düzeltiliyor (`zaman_duzenle`).
- **Canlı görüntü + 2 dakika geri sarma:** SPACE duraklat, oklarla kare / saniye adımı,
  L canlı; duraklatılmışken kayıt ve kararlar sürüyor.
- Kalibrasyon dip çizgi telefonlarına uyarlandı (önerilen yerleşimde 8 nokta görünüyor;
  gerekirse yere ölçülü işaretler).

Sonuçlar (simülasyon, önerilen yerleşim, 1080p, Wi-Fi): temas hatası medyan 0,6 cm,
%90'ı 1,6 cm altında; **gerçek sekmelerde yanlış karar 0 / 132**, %23 KARARSIZ, topun
%93'ü bulunuyor; oyuncu temaslarına IN/OUT 0 / 28. 720p'de medyan 1,1 cm (%42 KARARSIZ),
480p'de 1,6 cm (%60 KARARSIZ, oyuncu temasında 31'de 1 yanlış). Zaman düzenleme kapalıyken
Wi-Fi'de top bulunma %93 → %68'e düşüyor. İşlemci (eski 4 çekirdekli i7, 2 × 1080p):
toplam ~%60; geri sarma belleği 2 × 1080p × 120 sn için ~1,1–2,3 GB (12 GB RAM'e sığar;
gerekirse `olcek` 0,5 veya 720p).

Kalan sınırlamalar: yan çizgilere karar yok; uzak köşede ve kalabalıkta top kaçabiliyor;
yere çok yakın (20–25 cm) oyuncu temasları KARARSIZ; neredeyse dikey inen toplar reddediliyor.
