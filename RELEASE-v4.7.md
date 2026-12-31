# v4.7.9 · Operasyonel dayanıklılık

[Ön kayıt](PROTOCOL-v4.7.md) · [İşletim ve kurtarma](OPERATOR-v4.7.md) · [Ham kanıtlar](evidence47/) · [Sonraki adımlar](ROADMAP-v4.8.md)

Başlangıç [v4.6.9](RELEASE-v4.6.md) `340dfd9`. Kabul planı `272dd26`, kesintisiz izleme yolunun dondurulduğu sürüm `41379a7`. Windows, Python 3.11 ve atılabilir PostgreSQL 16 kümelerinde sentetik iş yükü. Üretim verisi, pilot ve gerçek kullanıcının sunucusu kapsam dışı. Deneyde kimlik ve yetkiler ayrı laboratuvar rollerine verildi. Uygulama varsayılan kapalı.

## Karar özeti

| Paket | v4.6.9'da açık kalan konu | v4.7.9'da gözlenen sonuç |
|---|---|---|
| 4.7.0 | Paylaşılan süreç havuzu | Hedef başına eşzamanlılık, takma ad kotası, beklemeden ret |
| 4.7.1 | Worker sayısı dışındaki bağlantı payları | Replika, CLI, yönetim, metadata ve ayrılmış bağlantılar dahil üst sınır |
| 4.7.2 | Yavaş veya kilitli hedefin diğer raporlara etkisi | 2 süreçte 1, 4, 10 profil. Her süreçte dolu hedef yanında diğer hedef rapor üretti |
| 4.7.3 | Başarısız yakalama sonrasında görünmeyen boşluk | Metadata ve hedef ayrı kesildi. İlk aralık belirsiz, ikinci aralık ölçülebilir |
| 4.7.4 | Elle uzlaşma ve yeniden başlama öncesindeki izinler | Ayrı denetçi, nesil ve başlangıç damgası. Kopyada iki ret, sıfır DDL |
| 4.7.5 | İki depoda farklı commit anları | 150 olay, 130 onay bekleyen, 110 yeni ödül, 0 kayıp ve 0 tekrar |
| 4.7.6 | Günlüğün hedefle kaybı, indeks inşa maliyeti | 51 olaylık ayrı kopya, 20 yazıcı beklemesi ve işlem türü bazında WAL |
| 4.7.7–9 | Kısa deneyle uzun süreli kararlılığı ayırt edememe | Süre ve kaynak kabulü aşağıdaki bağımsız deneyde değerlendirildi |

## Ölçek ve gözlem

[İşlem sınırı](resilience47.py) · [Yük sürücüsü](tools/scale47.py) · [Profil bazında sonuçlar](evidence47/scale.json) · [Katalog kilidi](evidence47/catalog.json)

Tek PG kümesinde birbirinden ayrı 10 veritabanı. Her süreçte üç bağlantı. 1, 4, 10 profil gruplarında sırasıyla 24, 84 ve 204 başarılı rapor, 2, 4 ve 4 planlı ret. Aynı hedef iki yuvayı doldurduğunda sonraki istek beklemeden reddedildi. Diğer hedef üçüncü bağlantıda yürüdü. Üç yuva birden dolduğunda farklı hedef de reddedildi. Tek profilde üç yuva kullanılabildi. Tüm havuzlar kapandıktan sonra test rollerinde 0 bağlantı. Rapor adedi, yavaş SQL ve yalnızca kapasite tutan kontrol işlemlerini içermez.

Örnek bütçe 2 süreç × 2 replika × 3 yuva + 1 CLI + 2 yönetim + 2 metadata + 3 ayrılmış bağlantı = 20. Havuz başına 4, toplamı 24'e çıkarır. Bu örnek sınır hesabıdır. Yük deneyinde iki süreç çalıştı. Gerçek topolojide denetçi ve diğer istemciler de bütçeye eklenmeli.

Tek kullanımlık ilk kümenin pg_constraint kataloğu bir işlemde kilitlendi. Diğer küme 17,89 ms'de rapor verdi. İlk küme 515,24 ms'de uyarı içeren kısmi yanıt verdi, kilit bırakılınca toparlandı. [API testi](tests/test_isolation47.py) ayrıca istatistik görünümünü kilitler. HTTP 200 içinde gelen zaman aşımı artık başarılı ölçüm sayılmaz.

[Ayrı sunucu kesintileri](evidence47/gaps.json) laboratuvarında erişim engelinin konmasından ikinci sağlıklı kayda kadar metadata 255,19 ms, hedef 175,10 ms. [capture ve delta](monitor_history.py) başarısız kayıt ile yeni nesil arasındaki süreyi observation_gap kabul eder. Örneğin 5 dakikada bir ölçüm yaparken ortadaki kayıt kaybolursa 10 dakikalık toplamdan iki ayrı 5 dakikalık etki çıkaramayız. Bu aralığa gölge karar kanıtı verilmez. Süre hesaplamasını sınamak için kayıt saatleri ayrıca sekiz saat geriye taşındı. Bu senaryo aşağıdaki gerçek zaman deneyinden ayrıdır.

## Onay, olay kaydı ve kurtarma

- [Gerçek v4.6.9 şema geçişi](evidence47/upgrade.json) kapalı durumda bitti. İzinli oluşturma ve telafi sonucunda beş olay eşleşti. [Denetçi](watchdog47.py) operasyon işlevini çağıramaz. SQL içinde [sweep](watchdog47.sql) sadece durum düzeltir. Süresi geçmiş, yetkisi kaybolmuş veya başlangıçtan kalan onay uygulamaya dönüşmez. Onay sonrası gözlem 60 saniyede gelmezse review, belirsiz telafi manual olur.
- [Fiziksel kopya provası](evidence47/physical.json) pg_basebackup ile aynı sistem kimliğini taşıyan bir kopya açtı. Eski iznin süresi henüz geçmemişken iş doğrudan reddedildi. İkinci işi tarayıcı reddetti. Yeniden başlatma ve kontrol 1,10 saniye sürdü. Kopyada 0 indeks ve karantina, özgün sunucuda iki operatör iptali. [Test kodu](tools/physical47.py) yalnızca atılabilir konteynerin kendi yerel soketini kullanır.
- [Politika kurtarması](evidence47/replay.json) 151 geçmiş satırı içerir. Bir satır eski biçim, 150 ödül olayı. 20 tamamlanmış, 20 SQLite commit'i sonrası PostgreSQL onayı eksik, 110 henüz işlenmemiş. [Tekrar oynatma](policy_backup.py) 130 kaydı tamamladı. SQLite'ta benzersiz event_id aynı 20 ödülün yeniden eklenmesini engelledi. Politika durumu sıfırdan eğitilen referansla aynı. İkinci turda işlenen 0. Yedek alınırken yazıcı kilidi, bozuk dosya, farklı politika ve dolu hedef de sınandı.
- [Ayrı günlük ve yazıcı deneyi](evidence47/ddl.json) 10 oluşturma, 10 geri alma ve bir duruşta toplam 51 durum kaydını kopyaladı. Tekrar tarama 0 kayıt ekledi. Son kopyadan sonra hedefin tamamen kaybı hâlâ risk. SQLite kopyası eşzamanlı felaket kurtarma garantisi sağlamaz.

| Medyan, 10 tekrar | Oluşturma | Telafi |
|---|---:|---:|
| DDL içeren sunucu çağrısı | 32,85 ms | 3,50 ms |
| Çağrı sırasında küme WAL farkı | 1.230.032 B | 1.340 B |
| Kilitsiz INSERT | 2,15 ms | 2,16 ms |
| Kilit altındaki INSERT | 70,44 ms | 63,11 ms |

[DDL ölçümü](tools/ddl47.py) işlem açıkken diğer bağlantıda INSERT başlatır. PostgreSQL'de verilmemiş RowExclusiveLock görülünce işlem özellikle 50 ms daha tutulur. Böylece yazıcının beklediğini doğrudan sınarız. Bu gecikmeden normal trafik için bakım süresi çıkarılamaz. WAL, commit öncesindeki küme geneli LSN farkıdır. İndeks dışındaki günlük yazıları da dahildir.

## Önceki iş yükünün tekrarı

[Kontrol](evidence47/control.json) · [Aday](evidence47/candidate.json) · [Özet](evidence47/lifecycles.json)

Aynı makinede sırayla iki ayrı sürümün [lab46](tools/lab46.py) deneyleri koşturuldu. Her biri 60 bin satır, 100 ayrı onaylı iş, 200 kalıcı DDL, commit sınırında 80 kesinti. Bu deney ortak uygulayıcıyı karşılaştırır. Yeni denetçi ayrı provalarda açık. Her iki kolda yanlış hedef, yetkisiz uygulama, tekrarlı etki, sahipsiz indeks ve kullanıcı indeks kaybı sıfır.

| Her deneyde pencere medyanı | v4.6.9 önce → sonra | v4.7.9 önce → sonra |
|---|---:|---:|
| 20 okuma süresi | 78,27 → 16,20 ms | 79,13 → 16,21 ms |
| 60 yazma P95 | 7,566 → 4,073 ms | 7,552 → 4,070 ms |
| INSERT P95 | 4,183 → 3,912 ms | 4,219 → 3,887 ms |
| İşlem/s | 186,1 → 343,8 | 185,1 → 348,1 |
| WAL/pencere | 6.584 → 7.864 B | 6.584 → 7.864 B |
| Doğrulandı / inceleme | 90 / 10 | 92 / 8 |

Her iki seride bütün incelemeler INSERT gecikmesinden kaynaklandı. İndeksten sonra WAL %19,44 arttı. İki ek doğrulama, sıralı ölçümdeki doğal oynama nedeniyle tek başına sürüm üstünlüğü göstermez. v4.6.9'un kendi kapanışındaki 87/13 ayrı bir koşudur.

## Kısa karşılaştırma ve kod kalitesi

[600 AB/BA turu](evidence47/comparison.json) her hedef ve sürüm için 600 ölçüm. Her iki kolda 0 hata. A hedefinde P95 16,691 → 15,728 ms (−%5,77), B'de 16,872 → 15,833 ms (−%6,16). Eşik en fazla %5 artış. Eşleştirilmiş yeniden örneklemeyle %95 fark aralıkları [−1,718, +0,200] ve [−1,850, +0,088] ms. İkisi de sıfırı içeriyor. P50 iki hedefte de yaklaşık 0,1 ms yükseldi. Hızlanma iddiası için ek tekrar gerekir. Bu sürücü inspect_target çağrısını ölçer. HTTP, bağımsız denetçi veya tüm uçtan uca iş akışı dahil değildir.

[Kontrol sonuçları](evidence47/checks.json) · [Kapsam ayrımı](evidence47/coverage_split.json) · [Bağımlılık grafiği](evidence47/architecture.json)

| Gösterge | v4.6.9 | v4.7.9 | Eşik |
|---|---:|---:|---|
| Geçen testler | 510 | 522 | Eski kimliklerin tamamı |
| Hata / atlama | 0 / 0 | 0 / 0 | 0 |
| Satır | %95,73 | %94,57 | ≥%93 |
| Dal | %93,75 | %92,61 | ≥%90 |
| Uygulama satır / dal | %97,99 / %97,09 | %98,06 / %97,12 | Kritik dal ≥%95, diğer ≥%90 |
| Ölçüme dahil araçların satır / dal kapsamı | %90,31 / %84,46 | %87,36 / %81,32 | Genel toplama dahil |
| Modül / yönlü bağımlılık / döngü | 68 / 215 / 0 | 71 / 220 / 0 | 0 döngü |

İlk koşuda 519 test geçti. Eski hata maskeleme testi yeni yaşam döngüsünü eksik kurduğu için başarısız oldu. Gerçek sınırlayıcı eklenerek dört hata tipi ve sayaç temizliği doğrulandı. Ek iki testle temiz son koşu 405,58 saniye. Uygulamadaki 19 kritik modül sınırı geçti. Yeni politika yedeği 23/24 dal, denetçi 14/14, hedef kotası 10/10. Araçlar için kapsam pytest'in yüklediği dosyalar üzerinden hesaplandı. Ayrı süreçteki sekiz saatlik sürücü pytest kapsamına eklenmedi. SQL ve tarayıcı davranışlarını ayrıca entegrasyon testleri sınar. Starlette TestClient ile httpx kullanımında bir kullanım ömrü uyarısı kaldı. Uzak v4.7.9 CI kontrolü kullanıcı kararıyla ertelendi.

## Gerçek zamanlı sekiz saat

[Başlangıç](evidence47/start.json) · [96 pencere ve tüm örnekler](evidence47/samples.jsonl) · [Sonuç ve arıza süreleri](evidence47/summary.json) · [Yeniden hesaplama ve saatlik tablo](evidence47/audit.json)

31 Aralık 2026, Türkiye saatiyle 08.12.59–16.13.00. Hassas süre sayacında **28.800,23 saniye**, duvar saatinde 28.800,53 saniye. 96 tam beş dakikalık pencere ve 1.056 kaynak ölçümü. En uzun istek turu aralığı 1,026 saniye, kaynak örnekleme aralığı en çok 29,053 saniye. Hızlandırma yapılmadı. Ön denemede Windows saatinin düşük çözünürlüğü sıfır süreler ürettiği için iki kol da aynı yüksek çözünürlüklü sayaçla ölçüldü.

| Ölçüm | v4.6.9 kontrol | v4.7 izleme yolu | Karar |
|---|---:|---:|---|
| Normal rapor | 57.792 / 57.792 | 57.792 / 57.792 | İki kolda %100, alt sınır %99,9 |
| Birleştirilmiş P95 | 19,210 ms | 19,610 ms | +0,400 ms, +%2,08, üst sınır +%10 |
| Son bağlantı / kilit | 0 / 0 | 0 / 0 | Geçti |

[Deney](tools/soak47.py) çiftini iki bağımsız PostgreSQL 16 kümesi ve iki ayrı süreç oluşturdu. Her turda her kol iki eşzamanlı rapor üretti. İşlem sırası AB/BA değiştirildi. Kontrol yeni kabul katmanını kullanmadı. Aday hedef kotasından geçti. Hedefler tek makinedeki CPU, bellek ve Docker altyapısını paylaştı. Geliştirme ve kısa testler aynı bilgisayarda paralel ilerledi. Bu tasarım sunucu farkını ve makine üzerindeki diğer yükü tamamen ayıramaz.

Normal ölçüm yolu [inspect_target](monitor.py) ve [Isolation.request](resilience47.py). Bu dosyalar, havuz, uzun deney sürücüsü ve kontrol işçisi son sürümdekiyle karşılaştırıldı. Başlangıçtan sonra metadata sürekliliği, API ve yetkili uygulama kodu değişti. Kesinti yardımcıları dondurulmuş sürümün capture kodunu kullandı. Sekiz saatlik kabul bu nedenle rapor okuma yoluna aittir. Son sürümdeki tüm hizmetlerin birlikte sekiz saat yüklendiği anlamına gelmez. 96 planlı arıza normal istek paydasından ayrı tutuldu. Gerçek kullanıcı trafiği, HTTP kapasitesi ve kesinti dahil hizmet kullanılabilirliği bu deneyden hesaplanamaz.

P95, 57.792 geçerli sürenin küçükten büyüğe sıralanmasıyla 54.903. değerden hesaplandı. Pencere yüzdeliklerinin ortalaması alınmadı. Değişim = 100 × (19,610 / 19,210 − 1). Saatlik artışlar %1,99 ile %4,71 arasında. 1, 29, 37, 62 ve 72. pencerelerde fark %10'u geçti. En yüksek fark 62. pencerede 25,296 → 30,654 ms ile +%21,18. Ön kayıt birleştirilmiş P95'i esas aldı. Beş dakikalık aralık başına aynı sınırı sağlayamıyoruz. Kısa karşılaştırmanın yönü ters. Kısa deney ortak okuma işlevini karşılaştırırken uzun deneyde aday tarafında ek hedef kotası, farklı sunucu, kesinti ve farklı örnekleme temposu bulunur. 0,4 ms'yi tek bir bileşene atfetmek için aynı sunucuda sıraları değiştirerek bileşenleri tek tek ölçmek gerekir.

| Planlı olay | Sayı | Medyan | P95 | En uzun |
|---|---:|---:|---:|---:|
| Aktif bağlantının kesilmesi | 32 | 149,53 ms | 173,65 ms | 179,07 ms |
| Boş bağlantının kesilmesi | 32 | 132,76 ms | 137,74 ms | 138,25 ms |
| Metadata bağlantısının kesilmesi | 32 | 155,88 ms | 203,50 ms | 206,84 ms |

Süreler arıza oluşturma ve ardından dört bağlantının kullanılabildiğini doğrulama işlemlerini kapsar. Metadata için başarılı yeniden yazma ve geçmiş okuma da dahildir. Ölçümler kısa süreli kontrollü arızalardır. Kalıcı sunucu kaybı sonrası kurtarma süresi farklıdır.

Aday süreçte ilk ve son 60 kaynak örneğinin medyanları karşılaştırıldı. Fiziksel bellekte tutulan süreç verisi (RSS) 23,03 → 22,80 MiB. Windows açık tanıtıcı sayısı 261 → 268. İzin verilen artış 8, gözlenen artış 7. Son saatlerde 261–275 arasında tekrar eden çevrimler görülüyor. Son iki yarım saatte de 261'e dönüyor. Bu sekiz saatte sürekli yükselen bir eğri gözlenmedi. Daha uzun süre için sızıntısızlık garantisi çıkarılamaz. Havuz her örnekleme sonrasında 4 boş, 0 etkin bağlantı, 0 bekleyen işlem ve 0 kilit gösterdi. Kaynak ölçümü rapor çiftinin bitiminde yapıldığı için işlem içi geçici zirveler bu sayılara dahil değildir. Kapanışta iki test kümesi de kaldırıldı.

## Tekrar ve kod okuması

Atılabilir iki ayrı PostgreSQL 16 kümesi, HypoPG, pg_stat_statements, Python 3.11, Playwright, tarayıcı ve coverage gerekir. LAB_A, LAB_B farklı kümelere, V34_TEST_DSN ile DATABASE_URL geçici test kümesine işaret eder. Fiziksel kopya sürücüsünde TUNER47_LAB_CONTAINER, LAB_A için yerel geçici portla açılmış otomatik kaldırılan Docker konteynerinin 64 haneli kimliğidir. Ayrı ve temiz baseline469 dizini v4.6.9 kaydından çıkarılmalıdır. Arşivdeki koşuyu tam tekrarlamak için soak47 komutunu 41379a7 ağacında, audit47 komutunu güncel ağaçta çalıştır.

```powershell
python -m pip install -r requirements-lab.txt
python -m pip check
python -m coverage run -m pytest -q -rs --junitxml=results.xml
python -m coverage json
python -m tools.gate419
python -m tools.scale47
python -m tools.gaps47
python -m tools.replay47
python -m tools.physical47
python -m tools.ddl47
python -m tools.lab46 ../new-lifecycle47.json
python -m tools.reliability42 compare ../baseline469
python -m tools.soak47 ../baseline469 ../new-soak47
python -m tools.audit47 ../new-soak47
python -m tools.audit47 evidence47
```

Okuma sırası [monitor_api.execute](monitor_api.py) → [Isolation.request](resilience47.py) → [MonitorPool.session](monitor_pool.py). Bir hedefin kendi kotasını ve havuzun tamamını doldurması farklı olaylardır. Sonra [denetçi](watchdog47.py) → [durum geçişleri](watchdog47.sql) → [asıl izin kontrolü](execution46.sql) akışını incele. Denetçi kapanırsa yazmayı engelleyen son kontrol veritabanında kalır.

**Kısa alıştırma.** SQLite commit'inden hemen sonra bağlantı koparsa PostgreSQL'de neden hâlâ 130 iş beklerken yalnızca 110 yeni ödül yazılır? [Deneyde](tools/replay47.py) 40 ve 20 koşullarını takip et. 20 işlem daha önce ödülünü aldı. Yeniden teslimde kimlik tekrarı yeni ödülü engeller, PostgreSQL onayı yine tamamlanır.
