# v4.4.10–19 · Ölçüm sözleşmesi

Başlangıç **39bb90689a5d3d1dbf57d3029dcc14645a672a00**. Önceki deneylerde kullanılan tohumlar 4407/4479 geliştirme setidir. Yeni 441901 ve 441902 tohumları 200'er problemle son testtir. İlk serideki 252, ikinci serideki 220 SQL ve sıralı anahtar etiketleri sabit kalır. Yeni biçimlerde yalnız inceleme adayı üretilir, otomatik DDL yoktur.

| Aşama | Önceden belirlenen kabul ölçütü |
|---|---|
| 10–11 | İki sette ayrı ayrı ≥%98 kesinlik, ≥%90 duyarlılık, 0 yanlış hedef. 12 JOIN uyuşmazlığını takip et |
| 12 | Farklı sütunlarda eşitlik OR ve text üzerinde LOWER/UPPER için kaynak doğrula. PostgreSQL planında ayrı indeksler ve ifade indeksi kullanımını göster. Belirsizlikte önerme |
| 13–14 | Aynı 501 tablo ve 1.006 uygun ifade. TestClient ile geniş tarama, kısa sorgularda medyan ≤1 sn, genişlerde ≥%30 iyileşme. Tamamlanmamış istekleri hız kazancı sayma. Soğuk analiz ve sıcak tekrar ayrımı. Bağlam değişince yanlış sonuç ve açık bağlantı sıfır |
| 15–16 | Aynı 96 değerlendirme içinde 8/10 aday. Bağımsız bit maskesi referansı. Sıfır optimum ayrı. Her grupta medyan kayıp ≤%2, ortalama ≤%1,5, en kötü ≤%15, optimum oranı ≥%90. Bütçe aşımı yok |
| 17 | Karar ve uygulama katmanında modül başına dal ≥%95, diğer çekirdek uygulama dosyalarında ≥%90. Toplam satır ≥%93, dal ≥%90. Deney araçları toplam kapsamda. Sıfır atlama |
| 18–19 | İki hedefte sürüm başına 600 tur, hata sıfır. P95 hedefi ≤%0 değişim, üst sınır +%5. Yerel ve uzak test, mimari, paket, v4.5 veri ayrımı |

Kritik liste bu aşamadaki aday, bütçe ve uygulama kararlarını içerir. `portfolio, query_scope, live_advisor, decision_budget, index_lab, approval_lab, size_calibration, shadow, orchestrator, safety, bandit_agent` ve yeni analiz kodu. Çekirdek diğer tüm ürün Python modülleri. Ölçülemeyen dal sayısı sıfır olan dosyada oran hesaplanmaz. Karşılaştırma ve kabul araçları aynı veriye farklı amaçlarla erişir. Arama sırasında algoritma optimuma veya sentetik özelliklere erişemez.
