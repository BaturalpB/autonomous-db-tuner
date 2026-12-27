# Sürüm geçmişi

## 4.0.9

- 4.0.0–2 · Hazırlık denetimi, izleme havuzu, isimli bağlantı profilleri.
- 4.0.3–5 · Katalog, yönlü yabancı anahtarlar, pg_stat_statements üzerinden birikimli iş yükü.
- 4.0.6–8 · Sorgu parmak izi, şemadan türetilen indeks adayları, salt okunur izleme API ve CLI.
- 4.0.9 · İki veritabanında havuzlu ve yeni bağlantılı ölçüm. [Kurulum ve doğrulama](MONITOR-v4.0.md).

## 3.9.7

- 3.9.0–2 · Import denetimi, demo ve sorgu paketleri, bağlantı profilleri. Genel asistan kanıtları seçilen veritabanını izler.
- 3.9.3–5 · Tipli analiz ve döngü girdileri, PostgreSQL olay deposu, politika sözleşmesi, ortak analiz, öneri ve kilit servisleri.
- 3.9.6 · Ham hata metinleri yerine sabit kategoriler. Süreç başına sekiz dinamik HTTP isteği sınırı, 503 ve Retry-After. Statik dosyalar hariçtir.
- 3.9.7 · [Mimari notlar](ARCHITECTURE-v3.9.md) ve yeni regresyon testleri. Eski CLI ve SQL kataloğu girişleri korunur. Ayrı bir veritabanı şeması geçişi gerekmez. Hata metinlerini ayrıştıran istemcileri güncelleyin.

## 3.8.7

- CLI, API ve panel aynı sürüm numarasını gösterir. [Teknik özet](TECHNICAL-v3.8.md) mimariyi, deneyleri ve açık riskleri kapsar.
- Tekrarlanabilir indeks, karışık yük, ajan, dış doğrulama ve ayar arama deneyleri eklendi. Ajanın varsayılan ayar araması üç denemedir.
- Geçersiz politika kayıtları ayrılır. Eşleşmeyen onaylar hata verir. CLI analizleri API ile ortak kilit kullanır. HypoPG hata temizliği iç transaction kullanır.
- Satır ve dal kapsamı ayrı raporlanır. Kaynak paketinde kişisel ortam, SQLite durumu, eğitim CSV dosyası ve model ağırlıkları yoktur.
- Mevcut kurulumlarda yükseltmeden önce PostgreSQL ve SQLite durumunu birlikte yedekleyin. Eski modelleri yeni Python bağımlılıklarıyla kullanmadan önce uyumluluğu doğrulayın.

## 3.4–3.7

Bu ara geliştirmeler aynı yerel sürüm kaydında birleştirildi. Global indeks bütçesi, birleşik plan ölçümü, sayfalama, ağırlıklı ödül, çevrimdışı panel, sorgu bazlı DBA Assistant ve yeniden doğrulama eklendi.

## 3.3

Önceki Git kaydı 73227c1. Tek döngü, semantik sorgu dönüşümü ve haftalık raporlar.
