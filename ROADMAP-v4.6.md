# v4.6 hazırlığı · İnsan onaylı tek indeks

[Genel plan](ROADMAP-v5.0.md) · [v4.5.9 sonuçları](RELEASE-v4.5.md)

## Başlangıç koşulları

- İzleyici rolü salt okunur kalır. Pilot hedefi ve yazma yetkisi bu sürüm kapsamında verilmedi. İlk doğrulama yalnız atılabilir PostgreSQL 16 ortamında yapılacak.
- Girdi, operatörün inceleyebildiği doğrulanmış tek B-tree adayıdır. İnceleme ipucu, kısmen çözümlenmiş sorgu, model çıktısı ve deneysel politika tek başına uygulama yetkisi vermez.
- v4.5 deneyinde indeks yapım maliyeti ve yazma ağırlığı sonucu değiştirdi. Canlı hedef için varsayımsal çağrı sayısı yerine ölçülmüş dönem yoğunluğu, fiziksel alan denetimi, WAL, kilit, TPS ve yazma P95 kontrolleri gerekir. Ölçüm eksikse başvuru durur.

## Uygulama sırası

| İş | Teslim | Olumsuz senaryo |
|---|---|---|
| 4.6.0–1 | Ayrı süreç, ayrı düşük yetkili rol ve izin listesi. Varsayılan kapalı | İzleyici ile DDL, destek dışı anahtar ve serbest SQL reddedilir |
| 4.6.2–3 | Onay kaydı hedef soyuna, şemaya, tanıma, özete, bütçeye, operatöre ve süreye bağlanır | Şema veya hedef değiştikten sonra eski onay geçersiz |
| 4.6.4–5 | Hedef başına çakışma denetimi ve tekrar gönderimde tek işlem kaydı | Bağlantı koptuğunda katalog uzlaşmadan yeni DDL yok |
| 4.6.6–7 | İş öncesi ve sonrası kapasite ve yük karşılaştırması, durdurma anahtarı | Limit aşıldığında yeni iş başlamaz, olay kaydı üretilir |
| 4.6.8–9 | Sahipliği ve kimliği doğrulanan nesne için telafi işlemi, belirsizlikte insan incelemesi | Aynı adlı kullanıcı indeksi korunur, geçersiz indeks için kurtarma provası yapılır |

Kabul için en az 100 kontrollü yaşam döngüsü, en az 20 hata enjeksiyonu, sıfır yanlış hedef, izinsiz işlem, yinelenen yan etki ve sahipsiz kayıt. Hata sonrası katalog ve geçmiş uzlaşmalı. Kullanıcıya ait hiçbir indeks silinmemeli. İzinli pilot ayrıca değerlendirilir.

## Öğrenme çalışmasının bağımsız devamı

1. Daha fazla bağımsız şema, tarih ve veri dağılımı ayır. v4.5'in 800 kararını yalnız geliştirme veya regresyonda kullan. Toplama öncesi hata, destek, bütçe ve belirsizlik kurallarını sabitle.
2. Hızlı değişen yükte önceki süreyi, sabit planı ve yeni modeli karşılaştır. Bilinen SQL aileleri dışında güvenli geri çekilmeyi ve özellik çıkarımının maliyetini ölç.
3. Üç indeksli grupta uygun alt kümeleri ayrı eylem yap. Sonuçları görmeden önce adayları, fiziki limiti ve arama bütçesini kilitle. Üçü birden seçeneğinin zayıflığı yüzünden tekil kazancı kaçırmayı ölç.
4. Planlama maliyetini kaç tekrarın karşıladığını değerlendir. Hiç analiz yapılmayan yolu da maliyet karşılaştırmasına ekle. Yeni veride en güçlü güvenli referansa karşı pozitif alt sınır ve sıfır ihlal görülmeden politikayı yükseltme.

Bu araştırma v4.6'nın onay mekanizmasından bağımsızdır. v4.5.9 için yeni bir yayımlama veya uygulama yetkisi tanımlamaz.

## v4.6.9 · Uygulama sonucu

[Karşılaştırmalı rapor](RELEASE-v4.6.md), [operatör sözleşmesi](OPERATOR-v4.6.md) ve [ham sonuçlar](evidence46/). Kabul serisinde 100 ayrı yaşam döngüsü, 80 kopma ve 200 DDL gözlendi. Güvenlik sayaçları sıfır. Canlı pilotun sonucu açıktır. [Sonraki sürüm](ROADMAP-v4.7.md) hedefler arası yalıtım, yeniden başlatma ve dayanıklılığı ele alacak.
