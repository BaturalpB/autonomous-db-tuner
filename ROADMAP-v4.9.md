# v4.9 · Sürüm adayı

[v5.0 kabul planı](ROADMAP-v5.0.md) · [v4.8 karşılaştırması](RELEASE-v4.8.md) · [Panel işletimi](OPERATOR-v4.8.md)

[Stabilizasyon raporu](RELEASE-v4.8.19.md) · [Ölçüm eşikleri](STABILIZATION-v4.8.md)

v4.9'da başlangıç noktası v4.8.19, birincil kontrol v4.8.9, uzun dönem karşılaştırma referansı v4.2.9. Adayın kod ve yapılandırma kimliğini deneyden önce kaydet. Pilot ortamı ve veri kullanımı için ayrıca yetki gerekir.

| Paket | Deney ve çıkış kararı |
|---|---|
| 4.9.0–2 | Özellikleri dondur. Temiz Windows ve Linux, boş ve dolu metadata, v4.2.9 ve v4.7.9 geçişleri, eksik eski kanıt, yedek geri yükleme ve ters geçişi doğrula. Yeni ve eski durum adları birlikte değerlendirilmeden eski worker'ı açma |
| 4.9.3–5 | Ayrı ortamda 24 saat gerçek süre. Bağımsız kontrol yükü, hem izleme hem denetçi hem panel, farklı profiller ve uzun olay geçmişi. Beş dakikalık ve birleşik P95, açık tanıtıcı, bellek, havuz ve kilit eğrilerini ayrı göster. Gerçek hedef yetkisi varsa en az yedi takvim günü salt okunur gölge pilotu |
| 4.9.6–7 | Bağımlılıklar, roller, bağımsız günlük, tek yazıcı, disk ölçümü, sır taraması, arşiv ve felaket kurtarma. Kişisel operatör kimliği, yetki iptali ve teslim geçmişi netleşmeden pilotta web kararlarını açma |
| 4.9.8–9 | Aynı koşullarda iki küme ve 600 turla referansı karşılaştır. Ölçüm başına karar, destek matrisi, gerileme açıklamaları ve açık pilot maddeleri. Kritik düzeltme sonrası etkilenen ölçümleri tekrarla |

## v4.8'den gelen takip listesi

- 100 satırlık panel, 10 bin olay ve yarışan kararlar v4.8.19'da sınandı. 24 saatte farklı profilleri, artan gerçek olay hızını ve tek dosyada yazıcı beklemelerini birlikte izle. Denetçi halen tüm geçmişi okuyor.
- Süreç başına kota ve iki yavaş hedef doğrulamasını ortak küme bütçesine genişlet. İşaretin hedefe hiç ulaşmadığı arızaları ve karar sonrası kaybolan HTTP yanıtlarını ayrı değerlendir. Geçiş matrisine işaretleyici rolü, eski onay ve durdurulmuş kurulumla v4.8.9 → v4.8.19 adımını ekle.
- DDL kilit alma ve yazıcı bekleme sürelerini ayır. Küme WAL ölçümüne gürültü ekleyen başka yazıcıları ayrıca izle.
- PostgreSQL kimlikleri, tek kullanımlık tarayıcı anahtarı yönetimi ve son kopyadan sonra hedef kaybı için işletim kararları yazılı hale gelsin.
- Kararlar kapalı, öğrenen politika deneysel kalır. Pilot kanıtı olmadan üretim uygunluğu beyan etme.
