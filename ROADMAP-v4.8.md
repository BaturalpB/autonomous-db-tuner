# v4.8 · Operatör deneyimi

[Ürün planı](ROADMAP-v5.0.md) · [Dayanıklılık sonuçları](RELEASE-v4.7.md) · [Mevcut operasyon sözleşmesi](OPERATOR-v4.7.md)

## Yerel kabul

[Sonuç ve karşılaştırma](RELEASE-v4.8.md) · [Kurulum](OPERATOR-v4.8.md) · [Sonraki sürüm](ROADMAP-v4.9.md)

539 test, 0 atlama, 14 tarayıcı senaryosu, iki hedefte 600 tur/sürüm ve 100 HTTP raporu yerel eşikleri geçti. Önceki v4.7.9 Python CI başarılı. Yeni dalın uzak durumunu GitHub Actions'ta ilgili commit ile denetle. Pilot kararı ayrı tutulur.

## Giriş kararı

v4.7 sonuçlarının yanında açık riskleri ayrı göster. Uzak CI durumunu doğrulamadan birleşim kararı verme. Gerçek pilot, eğitim verisi, bakım penceresi ve güvenilir fiziksel disk ölçümü ayrı yetkilendirme gerektirir. Öğrenen politika deneysel ve yürütme kapalı kalır.

| Aşama | Değişiklik | Gözlenebilir sonuç |
|---|---|---|
| 4.8.0–2 | Demo ve canlı hedef ekranlarını ayır. Yetki, hedef kimliği, veri kapsamı, örnek yaşı, havuz doluluğu ve kesinti uyarısını göster | Hedef değişiminde önceki rapor ve açık karar temizlenir. Eksik ölçüm kazanç olarak gösterilmez |
| 4.8.3–5 | Karar ayrıntısında fiziksel sütun, aday, alternatif, ret gerekçesi ve bütçe göster | Gerçek ölçüm, tahmin ve simülasyon etiketleri bulunur. P95, kilit beklemesi ve DDL WAL ayrı birimlerle gösterilir |
| 4.8.6–7 | Onay, ret, iptal, durdurma, sonuç, manuel inceleme ve telafi geçmişini bağla | Tarayıcıya uygulayıcı kimliği, DSN veya serbest SQL taşınmaz. Eski istek yeni profilde çalışamaz. Günlük kopyasının yaşı görünür |
| 4.8.8–9 | CLI, API, ekran ve dışa aktarılan raporu aynı sözleşmeyle doğrula | Aynı iş için durum ve birimler eşleşir. En az 10 tarayıcı senaryosu, klavye, çevrimdışı, boş ve hatalı durumlar dahil |

Başlangıç tarayıcı senaryoları demo geçişi, profil değişimi, yetkisiz görüntüleme, eksik istatistik, gözlem boşluğu, eski onay, iki kez gönderme, ağ kesintisi, acil durdurma, yanlış fiziksel kimlikle telafi, günlük uyuşmazlığı ve yalnız klavye ile işlem. Her senaryoda kullanıcıya görünen sonuçla sunucu günlüğünü karşılaştır.

## v4.7'den izlenecek işletim sınırları

- Birden fazla API sürecinde tek toplayıcı seçimi, farklı DNS adlarının aynı hedefe ait olması ve ortak kapasite payları kurulumda doğrulanır.
- Dış olay kopyası son başarılı taramaya kadar dayanır. Tüm geçmişin her turda okunması için büyüyen günlükle yük testi gerekir. Kopya gecikmesini panelde görünür kıl.
- Fiziksel kopyada karantina test edildi. Yetkili yöneticinin iki yazıcıyı ayrı ayrı etkinleştirmesini önlemek için pilotta bağımsız tek yazıcı denetimi gerekir.
- Tek istemcili 60 bin satır laboratuvarından üretim bakım süresi çıkarma. Uzun dönem ölçümü ve kısa performans karşılaştırmasını ayrı raporla.
