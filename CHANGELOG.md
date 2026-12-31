# Sürüm geçmişi

## 4.8.19 · Stabilizasyon ve optimizasyon

- 4.8.10–11 · Karşılaştırma protokolü, kopma sonrası ayrı süreçten onay ve uygulama koruması. Operatör hedefi için çevrimdışı kurulum ve ayrı işaretleyici rolü gerekir.
- 4.8.12–14 · Tek süreçte SQLite yazıcı sırası, eski satırların parçalı doğrulanması, iki yavaş hedefte kapasite ve izleme havuzunda daha az ağ turu.
- 4.8.15–17 · Gerçek HTTP karar yarışı, tarayıcıdaki değerler, ayrı kapsam eşikleri ve ham kayıt doğrulaması.
- 4.8.18–19 · Üç süreli prova, iki kümede eşli kıyas, kaynak eğrileri ve [sınırlar](RELEASE-v4.8.19.md).

## 4.8.9 · Operatör paneli

- 4.8.0–2 · Ayrı operatör servisi, örnek veri, profil bazlı yetki, kapsama ve son ölçüm bilgisi.
- 4.8.3–5 · Fiziksel anahtarlar, sorgu ailesi, plan tahmini, klon ve hedef ölçümleri, bütçe, kilit alma ve DDL WAL.
- 4.8.6–7 · Profil, nesil ve ölçüm kontrolü. Onay, ret, iptal, durdurma, elle inceleme ve telafi geçmişi.
- 4.8.8–9 · CLI, API ve JSON sözleşmesi. Çevrimdışı ve dar ekran davranışı, tarayıcı ve PostgreSQL entegrasyon testleri.
- [Geçiş ve işletim](OPERATOR-v4.8.md) · [Deney ve karşılaştırma](RELEASE-v4.8.md).

## 4.7.9 · Operasyonel dayanıklılık

- 4.7.0–2 · Hedef kotası, süreç ve replika bütçesi, yetkili profil sağlığı, 1/4/10 profil ve doygunluk.
- 4.7.3–4 · Ölçüm sürekliliği, yaşam işareti, sınırlı denetçi ve eski izinlerin iptali.
- 4.7.5–6 · PostgreSQL ve SQLite kurtarması, olay kopyası, fiziksel yedek karantinası, DDL WAL ve yazıcı beklemesi.
- 4.7.7–9 · Eşleştirilmiş çalışma, kaynak eğrileri, arıza toparlanması ve ham kayıttan doğrulama.
- [Geçiş](OPERATOR-v4.7.md) · [Karşılaştırma ve sınırlar](RELEASE-v4.7.md).

## 4.6.9 · Onaylı tek indeks

- 4.6.0–3 · İzleyiciden bağımsız CLI, ayrı roller, kapalı kurulum, izinli anahtar listesi, kanıt ve süre denetimi.
- 4.6.4–5 · Hedef düzeyinde sıralama, aynı kimlikle teslim ve DDL ile ortak günlük.
- 4.6.6–7 · Ölçülmüş karma yük sınırları, işlem sonrası gözlem, durdurma anahtarı ve eski izinlerin iptali.
- 4.6.8–9 · Fiziksel kimlik doğrulaması, açık telafi talebi, kopma ve geçersiz indeks provaları.
- [İşletim ve geri dönüş](OPERATOR-v4.6.md) · [Karşılaştırma](RELEASE-v4.6.md). Pilot hedefte değişiklik yapılmadı.

## 4.5.9 · Çevrimdışı model ve politika doğrulaması

- 4.5.0–2 · Ön kayıt, geçmiş şablonların ayrımı, 300 eğitim, 200 seçim ve 300 son test kararı. PostgreSQL 16 üzerinde 960 son test sonucu.
- 4.5.3–5 · Eğitimde maliyet dönüşümü, Ridge ve Random Forest, v4.4.19 ve önceki gözlemle karşılaştırma, aile ve destek kontrolü.
- 4.5.6–9 · Altı politika, beş tohum, ortak bütçe, iki eksenli eşleştirilmiş belirsizlik hesabı, destek yetersizliğinde ve kaymada geri çekilme. UCB1 deneysel kaldı.
- [Sonuçlar ve açıklar](RELEASE-v4.5.md). Kalıcı şema değişikliği, yeni canlı yetki ve otomatik indeks işlemi yok.

## 4.4.19 · Stabilizasyon

- 4.4.10–12 · Önceki iki SQL seti, JOIN anahtar sırası ve PostgreSQL planıyla doğrulanmış ayrı inceleme bulguları.
- 4.4.13–14 · Yalın SELECT analizinde kısa yol, bağlamı ayrılmış önbellek, soğuk başlangıç ve bellek kontrolü.
- 4.4.15–16 · İkili etkileşimlere dayalı portföy araması, yedi yöntem ve 800 sentetik problem.
- 4.4.17–19 · Modül bazında kapsam denetimi, eski sürümle eşleştirilmiş regresyon ve [sonuçlar](RELEASE-v4.4.19.md).

## 4.4.9 · Sürüm adayı

- 4.4.0–1 · Sınırlı katalog sayfalama, isteğe bağlı geniş sorgu örneği, süre paydaları ve iptal durumları.
- 4.4.2–4 · Fiziksel sütun ve takma ad çözümü, JOIN USING, NULL, sıralama, destek dışı sorgular ve iki etiketli SQL grubu.
- 4.4.5–6 · Dört fiziksel indeks sınıfı için PostgreSQL boyut deneyi ve laboratuvarda koşullu kalibrasyon.
- 4.4.7–9 · Birlikte seçim, arama bütçesi, fiziksel ret, [karşılaştırma raporu](RELEASE-v4.4.md) ve [v4.5 hazırlığı](ROADMAP-v4.5.md).

## 4.3.9 · Yerel sürüm adayı

- 4.3.0–2 · [Geçmiş hedefler](AUDIT-v4.3.md), sürümlü WAL, TPS, yazma ve disk bütçeleri, önceki zaman aralığından politika bağlamı ve ayrı SQLite olayları.
- 4.3.3–4 · Beş sorgu ailesi için kalibrasyon, dört trafik profili ve aynı ayrılmış kararlar üzerinde özellik çıkarma deneyi.
- 4.3.5–7 · Gölge kayıtlarını laboratuvar ölçümüyle eşleştirme, ayrı onay rolü, tek kullanımlık başvuru, işlem içi geri alma, isteğe bağlı görüntüleme anahtarları ve kapsamı sınırlı saklama aracı.
- 4.3.8–9 · [Kesinti, karşılaştırma ve kabul raporu](RELEASE-v4.3.md), [sonraki deneylerin başlangıcı](ROADMAP-v4.4.md).

## 4.2.9 · Yerel

- 4.2.0 ve 4.2.8 · İki kümeli P95 denetimi, isteğe bağlı Actions iş akışı, havuz kesintisi ve sürekli yük deneyi.
- 4.2.1–2 · Commit dahil karma trafik, WAL farkı, işlem türü eşikleri ve tek int4 sütunlu laboratuvar indeksleri için isteğe bağlı boyut kalibrasyonu.
- 4.2.3–6 · Ayrı model seçim ve sınama şemaları, iş yükü sıralaması, beş politika ve ek seçici kural deneyi. Deney sonuçları [raporda](RELEASE-v4.2.md).
- 4.2.7 · Yetkili profillerde CLI ve API üzerinden salt okunur gölge raporu. Metadata şema değişikliği yok. Eğitim ve kalibrasyon sonuçları kendiliğinden etkinleşmez.

## 4.1.9

- 4.1.3–5 · Şema bağlamı, CTE ve alt sorgu kapsamı, aralık ve sıralama analizi, sınırlı bileşik adaylar. SQLGlot sürümü kilit dosyasıyla eşlendi.
- 4.1.6–7 · Yalıtılmış HypoPG deneyi, gerçek indeks boyutu, okuma ve yazma ölçümü. Bütçe seçiminde ortak maliyet yeniden hesaplanıyor.
- 4.1.9 · [İki PostgreSQL sunucusunda yerel karşılaştırma](RELEASE-v4.1.md), etiketli SQL kontrolü, CI satır ve dal alt sınırları ve atlanan test kontrolü.

- 4.1.2 iş paketi · Profil ve hedef kimliği altında son iki kayıt için rol ve sorgu bazında çağrı, süre ve hız farkları. Sayaç kopması, ilk 100 değişimi ve eski snapshot durumları ayrı raporlanır. Tablo değişikliği gerekmez.

- 4.1.1 iş paketi · Ayrı PostgreSQL deposunda açık istekle analiz kaydı, hedef kimliği, yinelenen teslim koruması ve son 20 kayıt. CLI ve izleme API desteği.

## 4.1.8

- İzleme HTTP servisinde token başına izinli profil listesi ve yeniden başlatmada token değişimi. Eski tek token modu korunuyor. Karma yapılandırma reddedilir.
- Bağlantıyı kapatma hatasında bile kapasite izni iade edilir. İki süreçli gerçek PostgreSQL kesinti testi eklendi.
- Sürüm numarası öne alınan iş paketini izliyor. 4.1.1–7 henüz tamamlanmadı.

## 4.1.0

- Sütun takma adları katalog sırasına göre eşlenir. Aynı tablo örneğinin kendi sütunları arasındaki karşılaştırmalar ve olumsuz koşullar doğrudan indeks adayı üretmez.
- SQL ifadesi sayısı ayrıştırıcıyla belirlenir. Metin içindeki noktalı virgül tek başına ret sebebi olmaktan çıktı.
- İzleme API ve CLI çıktısına selection, coverage ve workload satırlarına status eklendi. [Ölçüm tanımları ve sınırlar](ROADMAP-v4.1.md).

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
