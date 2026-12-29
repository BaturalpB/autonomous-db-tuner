# v4.3.9 · Bir indeks kararına ne kadar güvenebiliriz?

[Plan](ROADMAP-v5.0.md) · [Geçmiş denetimi](AUDIT-v4.3.md) · [Deney dosyaları](evidence43/) · [v4.4 başlangıcı](ROADMAP-v4.4.md)

Başlangıç sürümü v4.2.9, Git `8f178772050dcc00b3886ea049f7b25d230452a3`. Kapsam PostgreSQL 16, yerel Windows/Python 3.11, Docker ve atılabilir sentetik veritabanlarıdır. Bu deneylerde müşteriye ait iş yükü veya üretim uygulama yetkisi kullanılmadı.

## Kararın maliyeti · 4.3.1

Önceki karma yükte okuma süresi kısalırken WAL hacmi yaklaşık %54–56 artmıştı. [Yeni sözleşme](decision_budget.py) aynı iş listesini, okuma sayısını ve INSERT/UPDATE/DELETE sayılarını doğrular. İki faz da commit içermeli. Eksik bütçe, farklı iş yükü, geçersiz sayaç, sıfır payda veya sonlu olmayan ölçümde [gölge değerlendirmesi](shadow.py) çekimser kalır. Geçersiz ölçüm eğitim için ödül üretmez. Eski `review` işlevi v4.2 deneylerinin tarihsel koşullarını korur. Yeni karar yolu `review_mixed → assess` üzerinden gider.

İlk ölçümden önce [deney profilinde](tools/mixed43.py) seçilen sınırlar aşağıdadır. Bunlar hedef işletmecinin belirleyeceği gerçek kapasitenin yerine kullanılamaz.

| Ölçüm | Formül veya kural | Deney sınırı |
|---|---|---|
| WAL/yazma | Küme WAL farkı / başarılı tek satırlık yazmalar | ≤400 bayt |
| WAL/saniye | Aynı fark / faz süresi | ≤200.000 bayt/sn |
| Yazma P95 | Tüm yazmalar, ayrıca her işlem türü | Toplam ≤25 ms, toplam ve tür başına artış ≤%10 |
| Örneklem | Her yazma türü için | En az 20 işlem |
| Alan | Ek indeksin ölçülen boyutu | 0 < boyut ≤5.242.880 bayt |
| TPS | Tüm işlemler / faz süresi | En az 200 ve başlangıçtan düşük olamaz |
| Okuma | Aynı okuma listesinin toplam istemci süresi | Pozitif tasarruf |

Hız ve kaynakların birimleri farklı. Bu yüzden maliyetleri boyutsuz oranlara dönüştürdük. `A` indekssiz, `B` indeksli fazdır.

~~~text
g = 1 − okuma_B / okuma_A
y = 0,25 × max(0, yazma_P95_B / yazma_P95_A − 1)
w = 0,25 × max(WAL_yazma_B / 400, WAL_saniye_B / 200000)
s = 0,25 × indeks_bayt_B / 5242880
net = g − y − w − s
~~~

İki WAL oranı aynı günlüğü ölçtüğü için büyük olanı bir kez cezalandırıyoruz. Sınır ihlali veya net ≤0 durumunda ödül −1, karar çekimserlik. Aksi durumda ödül net değer, karar yalnız insan incelemesidir. Eylemsizlik ödülü sıfırdır. Ceza katsayıları deney tercihidir. Değişirse anahtar değişir. Depolama sınırı tek ek indeksi kapsar. İlk kurulumun WAL hacmi, arşiv birikmesi ve replikasyon gecikmesi ölçülmedi.

## Karma yük · 4.3.4

[Ham fazlar, her ret gerekçesi ve tekrar değerlendirmesi](evidence43/mixed.json). Her senaryoda sekiz çift, dört AB ve dört BA. Dört istemci, altı grup, her grupta istemci başına 100 işlem. Her faz öncesinde aynı 50.000 sipariş ve birincil anahtar kopyalandı. Aday `(customer_id, status, created_at DESC)`. Sorgu parametreleri ve iş sırası eşleşir. Her yazma tek satıra dokunur. Başlangıç bariyeri ve ani geçişte ikinci bariyer kullanıldı. 64 × 2.400 = 153.600 kıyas işlemi ve ayrıca 32 × 400 = 12.800 önceki pencere işlemi var. Isınma, kopyalama ve indeks kurma ölçüm dışı.

| Profil ve SELECT/INSERT/UPDATE/DELETE | TPS A → B | Okuma P95 ms A → B | Yazma P95 ms A → B | WAL bayt/yazma A → B | WAL bayt/sn A → B | İnceleme |
|---|---:|---:|---:|---:|---:|---:|
| Okuma 90/5/4/1 | 514 → 2.182 | 14,75 → 2,64 | 10,52 → 8,47 | 193 → 291 | 9.926 → 68.604 | 6/8 |
| Dengeli 50/20/20/10 | 611 → 1.164 | 12,58 → 2,16 | 10,40 → 7,77 | 184 → 281 | 56.359 → 163.896 | 8/8 |
| Yazma 10/35/35/20 | 675 → 743 | 8,46 → 2,00 | 8,08 → 7,22 | 173 → 269 | 105.409 → 179.528 | 8/8 |
| Ani geçiş 90/5/4/1 → 10/35/35/20 | 571 → 1.128 | 14,56 → 1,76 | 8,71 → 7,39 | 177 → 273 | 50.089 → 153.668 | 6/8 |

Tabloda sekiz fazın medyanı veriliyor. P95 sütunu faz P95 değerlerinin medyanıdır. Her karar kendi eşleşmiş çifti üzerinde alınır. Örnek olarak okuma ağırlıklı yükte WAL/yazma medyanı %50,79 arttı. Aynı iş daha kısa sürdüğü için WAL/sn medyanı %591,18 arttı. Sıfır tabanlı 5. turda indeksli faz 1.259 bayt/yazma ve 271.726 bayt/sn üretti. Hızlı okumaya rağmen iki sınır aşıldı. Aynı profilde 6. turda DELETE, geçişte 1. ve 2. turlarda UPDATE yavaşladı. 2. turda birleşik yazma P95 de geriledi. En büyük indeks 2.080.768 bayt.

WAL farkı küme geneli olduğundan aykırı turun ne kadarının ilgili indeksten geldiğini tek başına söyleyemeyiz. Sonuç çıkarılmadan korundu. Ayrı konteynerlerde aynı makine kaynaklarını paylaşan dayanıklılık yükü vardı. İşlemcinin mutlak kapasitesi ve başka indekslere taşınabilirlik hakkında çıkarım yapmıyoruz.

## Önceki aralıktan karar · 4.3.2

[MixedContext, learn_mixed ve choose_mixed](bandit_agent.py) ayrı bir çevrimdışı yol oluşturur. Eski API ve `Context.key()` korunur. Önceki 400 işlemden yazma oranı, örneklenen 500 müşteride ortalama seçicilik, tablo baytı ve kalan kota çıkarılır. Seçicilik, 1–500 aralığındaki ödenmiş sipariş adedi / (500 × tüm satırlar) şeklindedir. Kapasite deney kotasından mevcut aday boyutunun çıkarılmasıyla bulunur. Kota, sunucu dosya sistemindeki boş alanı temsil etmez.

Yazma oranı dörtte birlik, seçicilik yüzde birlik aralıklara, boyutlar ikili büyüklük sınıflarına ayrılır. Anahtar bağlam sürümünü, bütçelerin ve ağırlıkların özetini ve özellik maskesini kapsar. İlk dört tur eğitim, sonraki dört tur ayrılmış sınamadır. Gelecek ölçümler eğitim sırasında görünmez. Aynı işin tekrar teslimi SQLite ortalamasına ikinci kez katılmaz.

| Aynı 16 ayrılmış karar | Ortalama ödül | Aday seçimi | Ölçüm sonrası veto |
|---|---:|---:|---:|
| Eylemsizlik | 0 | 0 | 0 |
| Sabit indeks önceliği | 0,32735 | 16 | 2 |
| Tam bağlam, en az dört gözlem ve pozitif ortalama | 0,32735 | 16 | 2 |
| Yazma oranı çıkarılmış bağlam | 0,32735 | 16 | 2 |

**Özellik katkısı 0,00000.** Bu örnekte bağlam grupları değişse de eylem değişmedi. Özelliğin tüm veritabanlarında yararsız olduğunu söyleyemeyiz. Ani geçiş öncesindeki okuma penceresi yaklaşan yazma artışını göstermez. İki veto da karar anında öngörülemedi. Bir gözlemde yüksek ortalama olması otomatik uygulamaya yeterli olamaz. UCB1 ve epsilon-greedy için v4.2 ödülleri farklı bir sözleşmeyle üretildi. O değerlerle doğrudan fark hesaplanmadı. Geniş politika karşılaştırması v4.5'e ait.

## Aile bazında model · 4.3.3

[Deney](tools/families43.py) ve [sonuçlar](evidence43/families.json). Aynı kampüs şemasında aile başına eğitim, seçim ve sınama için 20'şer ayrı parametre var. Sırasıyla k = 5i+1, 5i+3, 5i+5 ve i = 0…19. Her çalışma bir ısınma ve beş sunucu yürütme süresinin medyanını kullanır. Özellikler yürütme öncesi plandan alınır. Önceki genel model v4.2 eğitim ve doğrulama verisinden yeniden kuruldu. Yerel medyan, Ridge ve Random Forest arasından doğrulama MAE, eşitlikte P95 mutlak hata ile seçim yapıldı.

| Aile | Seçim | Genel MAE ms | Eğitim medyanı MAE ms | Seçilen MAE ms | Seçilen P95 mutlak hata ms | R² |
|---|---|---:|---:|---:|---:|---:|
| lookup | Medyan | 0,410 | 0,0085 | 0,0085 | 0,020 | −0,068 |
| join | Random Forest | 6,701 | 4,148 | 2,091 | 3,884 | 0,743 |
| group | Ridge | 3,240 | 2,607 | 1,865 | 3,585 | 0,535 |
| rank | Random Forest | 6,678 | 14,947 | 2,026 | 5,080 | 0,974 |
| anti | Random Forest | 1,944 | 1,874 | 1,529 | 3,822 | 0,040 |

Önceden belirlenen düşük değişkenlik eşiği standart sapma / ortalama <0,10. Bu koşulda R² raporlanmaz. Beş ailenin de göreli değişkenliği bu koşuda eşiği geçti. `lookup` süresinin mutlak ölçeği çok küçük olduğu için düşük milisaniye hatasıyla negatif R² birlikte görülebiliyor. `anti` ortalama hatası düştüğü halde P95 hatası medyan referansın 3,434 ms değerini aştı. `rank` sonucu aynı şemada umut verici. Bilinmeyen ailede `family_estimate` plan maliyeti ve boş milisaniye değeri döndürür. Yeni şemalara genelleme ve sıralama üstünlüğü henüz kanıtlanmadı. Varsayılan sıralama ölçülen toplam süreye dayanıyor.

## Bir önerinin izini sürmek · 4.3.5–6

1. [live_advisor](live_advisor.py) çözümlediği aday ile sorgu kimliğini bağlar. [monitor_history.capture](monitor_history.py) izinli alanları, sayaçları ve SQL içermeyen aday verisini ayrı metadata deposuna yazar. Aynı profilde iki uyumlu kayıt gerekir. Eski kayıtlarda yeni alan bulunmuyorsa normal öncelik listesi korunur ve aday kanıtı boş kalır.
2. [shadow_record.records](shadow_record.py) sadece tam aralıkta, iki kayıtta da aynı hedef ve desteklenen şema özetinde, ölçülmüş sorgular için kimlik üretir. Sütun sırası kimliğin parçasıdır. Beklenen kazanç, kalibrasyon yokken boş kalır. `observed_ms` doğrudan tasarruf sayılmaz. Bir adayın sorgu bağlantısı queryid düzeyindedir. Kullanıcıya göre süre öncelikleri ayrı hesaplanır.
3. [approval_lab.measure](approval_lab.py) ayrı ve aynı envantere sahip laboratuvar kopyasında operatörün gözden geçirdiği iş yükünü kullanır. [index_lab.validate](index_lab.py) HypoPG maliyetini ve fiziksel ABBA ölçümünü verir. Adayın adı, sütun sırası, bütçesi veya hedefi eşleşmiyorsa sonuç birleştirilemez. Kopyaya ait iki ölçümden ilkiyle tahmin dondurulur. İkinci ABBA ölçümü ayrı veri verir. Bu ikinci koşu aynı sentetik dağılımdadır.
4. [Prova](tools/proof43.py) yalnız oluşturduğu geçici kopyada, izinli tek aday ve kanıt için kayıt açar. Öneren ve onaylayan roller ayrıdır. Onaylayıcı yalnız onay sütununu değiştirebilir. Süre varsayılan 300 saniye, üst sınır 900 saniyedir. Eşzamanlı iki işçi aynı satır için yarışır. PostgreSQL koşullu güncellemeyle yalnız birine sahiplik verir.
5. Uygulayıcı kilidi alınca şema ve süreyi tekrar denetler. PostgreSQL işlemi içinde sıradan bir B-tree oluşturur. Katalogda geçerli ve hazır olduğunu ve fiziksel boyutu kontrol eder. Zorunlu geri almadan sonra yeni indeksin bulunmadığını denetler. Başarılı durum `rolled_back` olur. İndeks oluşturulduktan sonra bağlantı koparsa sahiplenme kaydı korunur. Yeniden deneme reddedilir. Katalog incelemesi gerekir. Kalıcı DDL sonrası telafi ve otomatik uzlaştırma burada uygulanmıyor.

[Son deneme](evidence43/proof.json) için 60.000 satırlık `sales.events` tablosunda dört `id` aramasının adayı ölçüldü. Tahmin %99,687, iki kalibrasyon çiftinin aralığı %99,639–99,725, yeni okumada kazanç %99,145. Hata −0,542 yüzde puan. HypoPG'nin plan maliyeti düşüşü %99,510. Boyut 1.359.872 bayt. Bu yüksek okuma kazancı tüm iş yüküne genellenemez. [Ön denemede](evidence43/proof_first.json) de ikinci sonuç dar aralığın dışında kaldı. İki noktanın aralığını istatistiksel güven aralığı olarak kullanmıyoruz. Son denemede izin kaydı kanıtın özetiyle de bağlandı.

Her iki denemede bir istek reddedildi, biri geri alındı. Kaynak ve kopyada kalan yeni indeks sayısı sıfır. [Arıza testinde](tests/test_lab43.py) indeks varlığı doğrulandıktan sonra PostgreSQL oturumu dışarıdan sonlandırıldı. Süre aşımı, yanlış hedef, değiştirilmiş kanıt, değiştirilmiş şema, izin listesi ve alan aşımı ayrıca sınandı. Bu deneme gerçek bir operatörün üretim onayı sayılmaz. Karma trafik vetosu ile laboratuvardaki fiziksel prova ayrı deneylerdir. Kalıcı uygulamaya geçiş yoktur.

## Profil, rol ve saklama · 4.3.7

- Mevcut tek anahtar ve profil erişimleri korunur. Çok anahtarlı kurulumda `TUNER_MONITOR_ACCESS` ile izinli profilleri tanımlayın. Örneğin `{"TUNER_KEY_VIEWER":["sales"],"TUNER_KEY_COLLECTOR":["sales"]}`. Anahtar değerleri ortamdan gelir. `TUNER_MONITOR_VIEWERS` için `["TUNER_KEY_VIEWER"]` ayarlandığında bu kimlik yalnız okuyabilir. Tanımsızsa mevcut yakalama yetkisi sürer. Yetkisiz profil 404, yetkili profil üzerinde görüntüleyicinin yakalama isteği 403 döndürür.
- İzleme rolüne DDL yetkisi gerekmez. Gölge görünüm GET çağrısı kayıt oluşturmaz. Geçersiz girişler ve veritabanı hataları için genel yanıtlar kullanılır. [Sızıntı testi](tests/test_monitor.py) yanıtlarda, yakalanan uygulama günlüğünde ve metadata anlık görüntülerinde yerleştirilen SQL, literal, DSN, parola ve token işaretlerini bulmadı. Bu sınama ters vekil, PostgreSQL sunucu günlükleri ve yedekleri kapsamıyor. Nesne adları hassas olabilir.
- [Saklama aracı](tools/retention43.py) HTTP uygulamasının dışında çalışır. Ayrı bir bakım kimliğiyle `TUNER_RETENTION_DSN` tanımlayın. Yalnız bakım kimliğine ilgili metadata tablolarında SELECT ve `runs` için DELETE gerekir. İzleme uygulamasına DELETE vermeyin. `python -m tools.retention43 sales INSTANCE_UUID --days 30` bir önizlemedir. Süre 1–3.650 gün. Silme için ayrıca `--apply` gerekir. Her çalıştırmada yalnız eşleşen profil ve instance için tam süreden eski en fazla 1.000 kayıt seçilir. Varsayılan zamanlayıcı yoktur. Çok eski kayıtların tümü silinirse yeniden iki kayıt alınana kadar dönem kanıtı oluşmaz. Aktif kullanıcı verisinde silme çalıştırılmadı.

## v4.2.9 karşılaştırması · 4.3.9

[Ölçümler](evidence43/comparison.json) aynı iki PostgreSQL 16 kümesinde aynı okuma rolleriyle alındı. Her sürüm için ayrı Python süreci, 12 ısınma ve hedef başına 600 tur. AB/BA sırasıyla sürümler dönüşümlü çalışır. İki hedef aynı anda okunur. 2.000 tekrar ile eşleşmiş ikili bloklar örneklendi. Sıralı 600 örneğin 570. değeri P95'tir.

| Hedef | P50 ms önce → sonra | P95 ms önce → sonra | P95 değişimi | Farkın %95 aralığı ms | Hata |
|---|---:|---:|---:|---:|---:|
| Sales | 18,138 → 18,554 | 29,697 → 28,503 | −%4,02 | [−3,486, +1,345] | 0/1.200 |
| Logistics | 18,440 → 18,403 | 29,976 → 28,304 | −%5,58 | [−2,944, +0,666] | 0/1.200 |

İki hedef de %10 gerileme sınırının içinde. Sales medyanı 0,417 ms arttı. Her iki P95 fark aralığı sıfırı içeriyor. Kalıcı hızlanma kanıtı yok. Ölçülen yol `inspect_target` işlevinden geçer. HTTP, yakalama ve gölge GET gecikmeleri bu tablonun dışında. Aynı makinedeki uzun yükler mutlak süreyi etkileyebilir.

| Yerel kontrol | v4.2.9 | v4.3.9 | Kabul |
|---|---:|---:|---|
| Test | 357 | 402 | 45 yeni, eski kimlik kaybı 0 |
| Atlanan / başarısız / hata | 0 / 0 / 0 | 0 / 0 / 0 | Sıfır |
| Satır | 4.033/4.221 · %95,55 | 4.707/4.914 · %95,79 | ≥%93 |
| Dal | 1.313/1.434 · %91,56 | 1.493/1.626 · %91,82 | ≥%90 |
| Birleşik | %94,54 | %94,80 | İzleme |
| Modül / kenar / döngü | 60 / 201 / 0 | 63 / 208 / 0 | Döngü yok |
| JUnit süresi | 251,28 sn | 315,24 sn | Farklı test sayısı ve arka plan yükü |

[Dosya bazında sonuçlar](evidence43/checks.json) ve [bağımlılık grafiği](evidence43/architecture.json). Yerel temiz kopyada bağımlılık kontrolü, PostgreSQL, HypoPG, pg_stat_statements, Chrome ve CI'ın kapsam ve atlama kontrolleri geçti. Tek Starlette TestClient/httpx kullanım dışı kalma uyarısı sürüyor. 207 çalıştırılmayan satır, 133 kapsanmayan dal var. Test sayısı güvenlik veya doğruluk garantisi vermez.

## Yeniden üretme ve yükseltme

1. [README](README.md) kurulumuyla Python 3.11 ortamını, uygun bağımlılıkları, coverage ve Chrome/Chromium'u hazırla. Docker imajında PostgreSQL 16, HypoPG ve pg_stat_statements olmalı. Bu çalışmada yerel imaj kimliği `7194b9345aba65cc01ead1d72fb7508c749ac284a0b90c73b998798e6659b9a2`. Her geçici konteyner 2 CPU, 768 MiB ve 20 bağlantı sınırıyla çalıştı. GitHub iş akışı kendi Linux ortamını oluşturur.
2. Yalnız atılabilir kümeler kullan. `LAB_A` ve `LAB_B` ayrı kümelerin yönetim bağlantılarıdır. `V34_TEST_DSN` ile `DATABASE_URL` test sunucusunu göstersin. Parolaları komut geçmişine veya kanıt dosyalarına yazma. Test kurulumunda geçici veritabanı ve rol oluşturma, laboratuvar bağlantısı sonlandırma ve metadata test veritabanı bağlantısını geçici kapatma yetkileri gerekir. Üretim izleyicisine bu izinleri verme.
3. Kıyas için ayrı dizinde `git archive v4.2.9` çıktısını aç. Aşağıdaki komutları depo kökünden çalıştır. Her deney JSON çıktısını standart çıktıya verir. Uzun deney ilerlemesi standart hataya gider. Kaydedilen referansların üzerine yazmak yerine yeni bir sonuç dizini kullan. Karma yük sırasında aynı kümede başka ölçüm çalıştırma.
4. Yerel CI için aşağıdaki testlerden sonra [.github/workflows/ci.yml](.github/workflows/ci.yml) içindeki bağımsız satır, dal ve atlanan test denetimini uygula. [regression.yml](.github/workflows/regression.yml) elle tetiklenir. İş akışındaki karşılaştırma tabanı aynı 8f17877 commit'idir.

~~~text
python -m pip check
python tools/import_graph.py
python -m tools.mixed43
python -m tools.families43
python -m tools.proof43
python -m tools.scope44
python -m tools.reliability42 compare ../baseline429
python -m tools.endurance43
python -m coverage run -m pytest -q -rs --junitxml=results.xml
python -m coverage json -o coverage.json
~~~

İlk tam yerel koşuda 402 test 292,31 saniyede, ikinci koşuda 402 test 325,86 saniyede geçti. Uzak CI bulgusunun ardından son paket kopyasında 402 test 315,24 saniyede geçti. Süreler JUnit kaydından alındı. İlk iki koşunun satır ve dal sayıları aynı. Son koşuda iki yeni kaynak satırı var. Küçük kesinti testinin kapanışında kaynak sayısı ilk sorguda başlangıçla eşleştiği için bekleme dalına girilmedi. Deney kanıtı testleri dondurulmuş JSON dosyalarından ödül, veto, P95, tahmin, kanıt kimliği ve sıra bilgilerini yeniden hesaplar. Tam saatlik test CI içinde bir saniyelik arıza yoluyla ayrıca kontrol edilir. Kısa deney hiçbir zaman bir saatlik kabul sayılmaz.

**Yükseltme.** Mevcut metadata tabloları değişmedi. Yeni alanlar snapshot JSON'una eklenir. Geçişte iki yeni yakalama alın. Yeni SQLite tablosu yalnız çevrimdışı karma değerlendirme kullanıldığında açılır. Üretim politikası ve mevcut öneri uçları eski ağırlıklarını kullanır. Önceki sürüme dönüş için v4.2.9 uygulama dosyalarını geri yükle. Görüntüleyici yetki kısıtı eski sürümde uygulanmadığından önce bu anahtarları devre dışı bırak. Korunan geçmiş kayıtlarını silme. Saklama bakımında silinen veriler ancak yedekten kurtarılabilir.

## Dayanıklılık · 4.3.8

[Birincil kabul dosyası](evidence43/soak.json) toplam 3.600,343 saniye, 12 beş dakikalık pencere ve 35.372 başarılı izleme raporu içeriyor. Dört işçi, dört bağlantı ve gruplar arasında 350 ms bekleme kullanıldı. Her pencere sonunda bir kesinti yapıldı. Beklenmeyen hata sıfır. Pencere P95 değerleri 62–79 ms. Her kesintiden sonra dört farklı PID ile sorgu çalıştırıldı. Havuzda çalışan 0, hazır 4 bağlantı kaldı. Kapatıldıktan sonra iki veritabanının deney yönetimi dışındaki istemci oturumları ve bunların kilitleri başlangıçtaki 0/0 düzeyine döndü.

| Kesinti | Durum | Dört kontrol süresi ms | Medyan ms |
|---|---|---|---:|
| Etkin sorgu sırasında oturum sonlandırma | AdminShutdown | 157, 141, 204, 157 | 157 |
| Havuzda bekleyen oturumu sonlandırma | idle_replaced | 125, 141, 156, 141 | 141 |
| Metadata bağlantısını geçici kapatma | OperationalError | 234, 235, 188, 234 | 234 |

Süre, arızanın oluşturulmasından dört oturumun doğrulanmasına kadardır. Metadata kesintisinde hedef okuması ayrıca denetlendi, erişim açıldıktan sonra kayıt ve geçmiş yeniden okundu. Arızalar kontrollü pencere sınırlarında yapıldı. Aktif sorgu için beklediği doğrulanan bir test sorgusu sonlandırıldı. Bu çalışma sunucuyu tamamen yeniden başlatmadı ve doygunluk testi yapmadı.

[Ayrı ön koşu](evidence43/soak_reader.json) 3.600,328 saniyede 35.936 rapor, 12 kontrollü kesinti ve sıfır beklenmeyen hatayla sonuçlandı. O koşunun son sayımı yalnız izleme rolünü kapsıyordu. Bu nedenle kaynak sayımını genişlettik. İki çalışma aynı makinede farklı kümelerde kısmen eşzamanlı koştu. Süreleri ardışık iki saat olarak toplamayın. Uzun koşular geliştirme sırasında başlatıldı. İzleme ve havuz yolu aynı kaldı. Sonradan tamamlanan kopya kimliği, onay ve API yetki değişiklikleri nihai ağaçta entegrasyon testleriyle sınandı.

## Kabul ve erteleme

| Paket | Plan payı | Yerel karar |
|---|---:|---|
| 4.3.0 | 8 | [Denetim](AUDIT-v4.3.md) hazır. Özgün 16 madde metni eksik olarak işaretlendi |
| 4.3.1 | 12 | Bütçe sınırları ve eksik veri sınamaları geçti |
| 4.3.2 | 15 | Sürüm ayrımı ve özellik etkisi ölçüldü. Üstünlük gözlenmedi |
| 4.3.3 | 12 | Beş aile ve bilinmeyen aile dönüşü ölçüldü. Genel model yükseltmesi yok |
| 4.3.4 | 10 | Senaryo başına dört çift hedefinin üzerinde sekiz çift ölçüldü |
| 4.3.5 | 12 | Kayıt ve kopya eşleştirildi. İki çiftle belirsizlik kalibrasyonu yetersiz |
| 4.3.6 | 12 | Laboratuvar geri alma ve arıza testleri geçti. Kalıcı uygulama yok |
| 4.3.7 | 7 | Profil sınırları, test sırları ve süreye göre saklama kontrolleri geçti |
| 4.3.8 | 7 | Bir saat, 12 olay ve kapanışta iki veritabanında 0/0 |
| 4.3.9 | 5 | Yerel testler ve iki küme karşılaştırması geçti. Uzak sonuçlar [Actions](https://github.com/BaturalpB/autonomous-db-tuner/actions?query=branch%3Arelease%2Fv4.3.9) üzerinden commit kimliğiyle izlenir |

Bu 100 puan v4.3 iş paketlerinin paydasıdır. İlk 16 maddenin tam eşleşmesi, modelin güvenli referansı geçmesi ve üretime hazır olma farklı sorulardır. [v4.4 hazırlığı](ROADMAP-v4.4.md) sonraki kod değişikliklerinin referansını verir. İlk iş 500 tablo ile 100 sorgu sınırlarının farklı sonuçlarını gidermek ve eksik örneklemde gerekçeli çekimserlik sağlamak.

### Kod okuma ve öz kontrol

Önce [karma yükte](tools/mixed43.py) `previous → prior → pair` sırasını, ardından [bütçede](decision_budget.py) `reasons` ve `parts` alanlarını izle. Son olarak [prova kodunda](approval_lab.py) sahiplenme güncellemesinin neden zorunlu geri alma işleminin dışında kaldığına bak.

**Alıştırma.** Aynı indekste 1.000 yazma 300.000 bayt WAL üretirse 2 saniye ve 1 saniye için iki maliyet sınırını karşılaştır. Sahiplenme kaydı indeksle aynı işlemde geri alınsaydı ikinci işçi ne görürdü?

**Kontrol.** Her iki koşuda 300 bayt/yazma. İlkinde 150.000 bayt/sn ile iki WAL koşulu sağlanır. İkincisinde 300.000 bayt/sn tavanı aşar. Diğer bütçeleri incelemeden veto konur. Sahiplenme de geri alınsaydı kayıt tekrar bekliyor görünür ve aynı onayla ikinci uygulama başlayabilirdi.

## Platformlar arası tekrar doğrulaması

İlk uzak koşuda [performans deneyi](https://github.com/BaturalpB/autonomous-db-tuner/actions/runs/52577790614) geçti. [Python CI](https://github.com/BaturalpB/autonomous-db-tuner/actions/runs/52577768728) 401 başarılı ve bir başarısız testle durdu. SQLite AVG ile aynı kayıtların ortalaması Windows ve Linux ortamlarında 0,5005899362117099 ve 0,5005899362117098 çıktı. Sıfıra yakın ödüllerde yuvarlama farkı seçim yönünü etkileyebilir.

[Karar kodunda](bandit_agent.py) gözlemleri sabit iş yükü sırasıyla okuyup `math.fsum` ile topluyoruz. Kayıtlı 32 ham çift korundu. Tam ve azaltılmış bağlamın 32 tahmininden 20'sinde ortalamanın son basamağı değişti. En büyük fark 1,11 × 10⁻¹⁶. Ödül, seçim, veto, destek sayısı ve kabul eşikleri aynı. Test birebir eşitlik kontrolünü koruyor. Ek iptal örneğinde 0,5 + 10⁻¹⁸ − 0,5 + 0 girdilerinin ortalamasının pozitif kaldığı doğrulanıyor. Hesaplama bağlamdaki gözlem sayısıyla doğrusal bellek kullanıyor. Uzun süreli üretim depolarında bu politika etkin değil.
