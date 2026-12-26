# Sürüm geçmişi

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
