# v4.4 · Sorgu kapsamı ve fiziksel tasarım için deney planı

[Üst plan](ROADMAP-v5.0.md) · [Başlangıç kodu](monitor.py) · [Geliştirme ölçümü](evidence43/scope44.json)

[Sonuçlar ve sınırlamalar](RELEASE-v4.4.md) · [Ham deneyler](evidence44/) · [Sonraki plan](ROADMAP-v4.5.md)

## İlk gözlem

v4.3.9 üzerinde `python -m tools.scope44` çalıştırıldı. Deney her seferinde atılabilir bir veritabanı oluşturur. Yalnız geliştirme kontrolüdür.

| Girdi | Mevcut sonuç | v4.4 kontrolü |
|---|---|---|
| 99 / 100 / 101 uygun ifade | 99 / 100 / 100 döndü. Dışarıda 0 / 0 / 1 kaldı | İlk sayfanın sırası sabit, sonraki sayfada eksik veya çift kayıt yok |
| 499 / 500 görünür tablo | Beşer tekrarda tam envanter | Aynı nesne kimlikleri ve alanlar geri dönmeli |
| 501 / 2.000 tablo | Beşer tekrarda sınır hatası | Bütçede tamamla veya hangi aşamada eksik kaldığını bildir |

501 ve 2.000 için kayıtlı süreler reddetme süreleridir. Katalog taramasının tamamlandığı anlamına gelmez. İstatistik örneklemesinde `total_exec_time` değişkendir. Sayfaları farklı anlarda yeniden sıralamak aynı sorgunun iki kez sayılmasına yol açabilir.

## Uygulama sırası

1. **4.4.0–1**. Mevcut başlangıç testini v4.3 kanıtında tut. Yeni yol için ayrı test yaz. Tek gözlem anında kimlik sırasını dondur. Katalogda şema, tablo ve OID ile belirli sırada ilerle. Sorgularda toplam süreye ek olarak queryid ve userid ile eşitlikleri çöz. Bellek tepesini, toplam süreyi, tam/kısmi durumu, dışarıda kalan sorgu adedi ile süre payını ölç. Oturum süre sınırı ve iptal davranışını deneyden önce sabitle. Eksik envanterle fiziksel aday üretme.
2. **4.4.2–3**. Fiziksel soy çözümünü şema gölgeleme, aynı adlı sütunlar, CTE, iç içe sorgu, JOIN, NULL, ifade, OR, sıralama ve bileşik ön ekle sınayarak geliştir. Birden çok olası kaynak varsa belirsizlik gerekçesini döndür. İndeksin mevcut olması, sorgunun çözülememesi ve bütçe nedeniyle elenmesi ayrı durumlardır.
3. **4.4.4**. Ayrı bir değerlendirici tarafından etiketlenecek en az 200 yeni SQL örneği ayır. Mevcut 4.0–4.3 örneklerinin tümü geliştirme setinde kalsın. Şema, şablon ve yalnız literal değiştirilmiş eşdeğerleri aynı grupta tut. Test manifestosunu ve ölçütleri geliştirme bitmeden kilitle. Parametre değişikliğini bağımsız sorgu olarak sayma.
4. **4.4.5–6**. Çok sütun, metin, INCLUDE ve kısmi indeks sınıflarını ayrı ele al. Eğitim, ayarlama ve son test tablolarını ayır. Her etkin sınıfta en az 20 test tablosu, NULL oranı, genişlik, satır sayısı ve tekrar çeşitliliği olsun. Mutlak yüzde hata = 100 × |tahmin − gerçek| / gerçek. Gerçek sıfırsa geçersiz ölçüm. Sınıf başına medyan ≤%15 ve P95 ≤%35. Aksi halde ham tahmin ve zorunlu fiziksel kontrol.
5. **4.4.7–8**. Küçük kümelerde tüm uygun alt kümelerin ortak maliyetini ölç. Eşit amaç değerindeki çözümlerin geçerli olup olmadığına bütçe ve ortak faydayla karar ver. Yaklaşık aramada aynı problemin optimumuna göre medyan kayıp ≤%5. Sıfır optimumu ayrı raporla. Gerçek boyutu bütçeyi aşan adayda uygulama sayısı sıfır.
6. **4.4.9**. Aynı v4.3.9 koşullarında yeniden ölç. Doğruluğu şema ve sorgu ailesi düzeyinde, süre ve bellek sonuçlarını büyüklük düzeyinde raporla. Mevcut sürümdeki sınırlı davranışın değiştiğini gösteren ham ölçümleri koru.

## Etiketleme sözleşmesi

Her satırda ayrı kimlik, şema sürümü, şablon grubu, destek durumu, beklenen fiziksel şema/tablo, sıralı sütunlar, varsa çekimserlik gerekçesi ve süre ağırlığı bulunsun. Beklenen cevap aday üreticiden bağımsız hazırlanmalı. Uyuşmazlıklar son test açılmadan çözülmeli. Ham test SQL'i yalnız sentetik veya izinli laboratuvarda tutulmalı.

- Kesinlik = doğru aday / üretilen aday ≥%98. Destek dışı biçimlerde yanlış pozitifleri gizleme.
- Desteklenen biçimlerde duyarlılık = bulunan doğru aday / beklenen doğru aday ≥%90. Çekimserlik gerçek adayı kaçırmışsa paydaya dahildir.
- Yanlış hedef şema veya tablo sayısı sıfır. Payda sıfırsa sonuç bilinmiyor. Eşiği geçmiş kabul etme.
- Süre kapsamını iki paydayla göster. Çözümlenen süreyi hem seçilen örneğe hem filtrelerden geçen tüm uygun süreye böl. Bir sorgu birden çok aday üretse de süreyi tek kez say.

**İlk kod okuması** için [monitor.py](monitor.py) içindeki `TABLES`, `inventory`, `STATEMENTS` ve `sample` sırasını izle. Sonra [live_advisor.py](live_advisor.py) içindeki `resolved_ms` toplamının hangi sorguları kapsadığına bak. 2.000 tabloda sınır hatası varken yalnız LIMIT değerini yükseltmek, yanıt süresi ve bellek garantisi sağlamaz.
