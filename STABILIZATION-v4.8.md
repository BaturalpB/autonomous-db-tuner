# v4.8.10–19 · Stabilizasyon ön kaydı

Referans 0b9f16b (4.8.9). Ürün özelliği eklenmez. Yalnız atılabilir PostgreSQL 16, ayrı metadata ve geçici politika. Kayıt eksikse kabul yok. 24 saat ve pilot bu aşamanın dışında.

| Paket | Karar |
|---|---|
| 10 | Referansı, geçmiş hataları, kaynak ve başarı sınırlarını kilitle. |
| 11 | Kopma sonrası 0/1/2 yeni sağlıklı kayıtta 409/409/200. Uygulama öncesinde geçersizleşen izinle sıfır fiziksel etki. |
| 12 | Hedef başına 10 bin ve 250 bin olayla tek SQLite dosyasında 1, 4, 8 eşzamanlı kopya. Kilit hatası, kayıp, tekrar sıfır. Eski kayıt değişikliği saptansın. Aynı makinede ve girdide medyan maliyeti karşılaştır. |
| 13–14 | 1/4/8/10 hedef, 2 süreç, en az iki yavaş hedef, kontrollü kapasite reddi. Kapanışta sıfır rol bağlantısı ve kilit. Isınma sonrası ilk/son 5 dakika RSS medyan artışı en çok 32 MiB, tanıtıcı +8, iş parçacığı +4. Sürekli büyüme eğrisini incele. |
| 15 | Canlı HTTP GET/POST, aynı kararı iki kez deneme, karma eşzamanlılık ve uzun günlük. Desteklenen eşzamanlılıkta istek p95 ≤1.000 ms, beklenmeyen hata sıfır. Doygunluk ayrı ölçülür. |
| 16 | Tam Windows ve Linux, atlama ve hata sıfır. Satır/dal genel ≥96/95, uygulama ≥98/97, araç ≥90/90, kritik modül ve yeni karar doğrulayıcısı dal ≥95, diğer uygulama modülü ≥90. Döngü sıfır. JS ayrı kontrol. |
| 17 | Bozuk veya eksik zaman, kimlik, pencere, yük, arıza ve kaynak verisini reddet. 24 saat için 288 pencere, 86.400 gerçek saniye şart. Kısa provayı uzun sonuç olarak sayma. |
| 18 | Sırayla 900, 3.600, 7.200 gerçek saniye. Her 5 dakikada arıza ve kurtarma. Aktif, boş, metadata. Ayrı süreç kontrolü, AB/BA, izleme, denetçi ve HTTP. Zaman aralığı en fazla 30 sn. Normal başarı ≥%99,9, birleşik p95 artışı ilk iki aşamada ≤%10, son provada ≤%5. |
| 19 | İki kümede 600 eşli tur, hedef başına p95 artışı ≤%5, hata sıfır. Son kod kimliği, ham kanıt ve açık sınırlar. Etkilenen ölçüm düzeltmeden sonra tekrarlanır. |

Başlangıç bulguları v4.8.9'da kopma sonrası onay 200/409/200, 250 bin olay × 8 hedefte 16 çağrıda bir SQLite kilit hatası, 96 kaynak örneğine seyreltilmiş 8 saatlik kaydın yanlış kabulü. Önceki genel satır 7227/7632, dal 2298/2478.
