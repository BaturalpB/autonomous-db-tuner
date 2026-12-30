# v4.4.9 · Sorgu kapsamı ve fiziksel indeks tasarımı

[Önceki sürüm](RELEASE-v4.3.md) · [Deney planı](ROADMAP-v4.4.md) · [Ölçümler](evidence44/) · [v4.5 hazırlığı](ROADMAP-v4.5.md)

Başlangıç `35f78362da768fd2c919100ae57626454a839b04`. Çalışmalar `release/v4.4.9` dalındadır. Veriler PostgreSQL 16 laboratuvarında sentetik olarak üretildi. Kalıcı DDL, gözetimsiz yürütme veya yeni bir varsayılan öğrenen politika açılmadı.

## 4.4.0–1 · Katalog, örneklem ve çalışma sınırları

[monitor.py](monitor.py) içinde `catalog_rows → inventory → read_target → render_report` sırasını izle. Aynı salt okunur REPEATABLE READ işleminde şema, tablo ve OID anahtarına göre 500'lük katalog sayfaları okunur. 501. satır sonraki sayfanın varlığını gösterir. İmleç son teslim edilen 500. satırın anahtarına dayanır. Böylece fazladan okunan satır atlanmaz. İndeks ve yabancı anahtar çözümü katalog tamamlanınca yapılır.

İzleyicinin yeni sınırı 2.500 görünür tablodur. Varsayılan havuzda her SQL komutu için 4 saniye süre ve 500 ms kilit bekleme sınırı var. Gözlem için 8 saniyelik yazılım bütçesi sayfa ve aşama geçişlerinde, ayrıca çevrimdışı sorgu analizi sırasında kontrol edilir. Devam eden tek komutu veya SQL ayrıştırmasını anında kesen katı bir HTTP son süresi yoktur. İptal, kilit zaman aşımı veya katalog sınırında rapor `partial`, aday listesi boş olur. Eksik katalog üzerinden kayıt üretilmez. Kayıt alma çağrısı bu durumda hata verir.

### [Aynı tablolarda önce](evidence44/paging_before.json) ve [sonra](evidence44/paging_after.json)

Her büyüklükte beş ölçümün medyanı. Ayrı bir tekrarda Python bellek tepesini `tracemalloc` ile ölçtük. PostgreSQL sunucu belleği ve sürecin tamamı dahil değildir. Zaman ölçümü havuz oturumu, envanter sorguları ve beklenen alan kontrolünü kapsar.

| Görünür tablo | v4.3.9 ms | v4.4.9 ms | v4.4.9 Python tepe bayt | Sonuç |
|---:|---:|---:|---:|---|
| 499 | 11,47 | 15,74 | 609.153 | Tam |
| 500 | 12,41 | 12,60 | 569.244 | Tam |
| 501 | 14,30 (ret) | 15,08 | 570.463 | Tam |
| 2.000 | 12,55 (ret) | 40,87 | 2.388.352 | Tam |
| 2.501 | 9,00 (ret) | 37,16 (ret) | 1.987.558 | Sınırda durdu |

499 tabloda ilk ölçüm grubunda yaklaşık %37 artış gözlendi. Bu küçük seri ayrı süreçlerde alındı, sıra ve makinenin arka plan yükü etkili olabilir. 501 ve 2.000 için eski süre yalnız hataya kadar geçen süredir. Yeni ölçümü eski başarılı bir taramayla karşılaştıramayız. 2.000 tablo deneyinde bir ana tablo ve dar tek sütunlu tablolar var. Geniş ve çok indeksli kataloglar ayrıca değerlendirilmelidir.

### Sorgu sayfaları

Varsayılan 100 sorgu korunuyor. `python monitor_cli.py --profile sales --full` ve `GET /profiles/sales?full=true` ile en fazla 1.000 ifade alınabilir. Tam yakalama için `--capture --full` veya `POST /profiles/sales/runs?full=true` kullanılabilir. Rol ve profil kontrolleri aynıdır.

`pg_stat_statements` sayaçları hareketlidir. Tek SQL değerlendirmesinde toplam süre, queryid ve userid sırasını dondurup aynı sonuç kümesinden 100'lük gruplar alıyoruz. Bu işlem bir istemci cursor'ı üzerinden yürür. Sunucuda farklı zamanlarda yeni OFFSET sorguları çalıştırmaz. Üst sınırdaki satırlar istemci belleğine alınabilir.

| Uygun sorgu | Önce | Yeni geniş tarama | Yeni kapsam dışı |
|---:|---:|---:|---:|
| 99 | 99 | 99 | 0 |
| 100 | 100 | 100 | 0 |
| 101 | 100 | 101 | 0 |
| 1.001 | 100 | 1.000 | 1 |

Deneyde her alınan kayıt tekil çıktı. `selection.excluded_ms` filtreleri geçen ancak sınır nedeniyle seçilmeyen süreyi, `coverage.unresolved_sample_ms` seçilip çözülemeyen süreyi verir. Örnek hesapta uygun süre 150 ms, seçilen 105 ms ve çözümlenen 100 ms ise örnek içi kapsam %95,24, tüm uygun süreye göre kapsam %66,67 olur. Payda sıfırsa sonuç boştur. Sunucunun istatistiklerden daha önce düşürdüğü kayıtlar ve ilk SQL filtrelerinin dışındaki ifadeler bu paydalara girmez.

## 4.4.2–4 · Doğru fiziksel sütun

[query_scope.py](query_scope.py) içindeki `rename` görünür sütun isimlerini konumsal olarak fiziksel kökenlerle eşler. Örneğin fiziksel sıra `rack, lane, zone, slot` iken `queue q(lane,slot,rack,zone)` yazıldığında `q.rack` fiziksel `zone` sütunudur. CTE kolon listeleri, iç içe kapsamlar ve nitelikli yıldızlar aynı eşlemeyi taşır. ORDER BY çıktı adı önceliği ile GROUP BY giriş sütunu önceliği ayrılır. İki kaynaklı JOIN USING her iki fiziksel tarafa gider. Karma OR, çözülemeyen sütun, materyalize CTE, belirsiz USING ve desteklenmeyen sıralamalarda muhafazakâr davranılır. IS NULL eşitlik ön eki olabilir. IS NOT NULL ayrı tutulur.

Eski beklentilerde üç örnek artık destekleniyor. [v4.1 testleri](tests/test_release41.py) IS NULL, açık CTE sütun listesi ve çıktı adına göre sıralamada fiziksel sütunu bekliyor. İki şemadaki aynı adlı tablonun USING çözümünde takma adlar ayrışmıyorsa motor çekimser kalır. Farklı takma adlarla her iki fiziksel anahtar doğrulanır. Eski 500 tablo koruması [başlangıç deneyinde](tools/scope44.py) açıkça 500 sınırıyla çalıştırılıyor. Yeni limit ve geniş tarama ayrı testte ele alındı.

### Ölçüm kusuru ve ikinci veri seti

[İlk 252 örneğin manifestosu](tools/manifest44.py) aday motoru değişmeden önce sabitlendi. [İlk koşu](evidence44/first_run.json) 504 doğru, 24 fazla ve 12 eksik aday gösterdi. SQLGlot'un IS NOT NULL için kullandığı `negate` alanı ele alındı. Diğer 12 farkta JOIN koşulunda y sonra x geçerken etiket x sonra y bekliyordu. Eşitlik sütunlarının farklı sıraları aynı portföy adayı sayılmıyor. Etiketler değiştirilmeden [bu veri setindeki son sonuç](evidence44/accuracy.json) %97,67 kesinlik ve %97,67 duyarlılıktır. İlk sette %98 kesinlik eşiği sağlanmadı.

Bu set geliştirme verisi olarak ayrıldı. [Son değerlendirme](tools/holdout44.py) 10 ayrı kaynak biçimi × 22 sorgu biçiminden oluşur. 220 farklı SQL bulunur. Sadece parametre değişiklikleri kullanılmadı. Yeni şemalar, farklı sütunlar, mevcut bileşik indeks ve sıralı anahtar beklentileri var. [PG16 doğrulayıcısı](evidence44/holdout.json) fiziksel alanları ayırt etmek için farklı değerli satırlar kullandı ve EXPLAIN ile bütün ifadelerin planlanabilirliğini denetledi. Etiketlerin özeti değerlendirmeden önce sabitlendi. Aday çıkarıcı ve etiket üreticisi ayrıdır. SQL sonuçları bağımsız insan uzman tarafından etiketlenmedi. Çapraz ürünün bileşenleri ortak olduğu için bu 220 satırın tamamı birbirinden bağımsız iş yükü sayılmaz.

### [Önce](evidence44/holdout_before.json) ve [sonra](evidence44/holdout_after.json)

| Ölçüm | v4.3.9 | v4.4.9 | Kabul |
|---|---:|---:|---|
| Doğru / fazla / eksik aday | 201 / 22 / 259 | 460 / 0 / 0 | Fiziksel sıra dahil |
| Kesinlik | %90,13 | %100 | ≥%98 |
| Duyarlılık | %43,70 | %100 | ≥%90 |
| Beklenen hedef kümesi dışına çıkan eşleşme | 5 | 0 | 0 |
| Çözülen sentetik süre ağırlığı | %24,66 | %72,73 | Ayrı rapor |

İlk sürümdeki beş hedef kümesi dışı sonuç, aday beklenmeyen karma OR örneklerindedir. Bu sayı tek başına beş farklı yanlış şemaya erişildiği anlamını taşımaz. Ölçüt her örnekte beklenen hedef kümesini temel alır.

| Şema / aile | Örnek | Doğru aday | Son ağırlıklı kapsam |
|---|---:|---:|---:|
| west44 | 110 | 238 | %72,32 |
| east44 | 110 | 222 | %73,14 |
| NULL | 30 | 82 | %100 |
| Aralık | 20 | 64 | %100 |
| Aynı alan OR | 20 | 57 | %100 |
| Sıralama | 30 | 50 | %100 |
| Gruplama | 20 | 35 | %100 |
| JOIN | 30 | 140 | %100 |
| USING | 10 | 32 | %100 |
| Karma OR / ifadeler / olumsuz NULL / karma yön | 60 | 0 | %0 |

Her desteklenen ailede ve her iki ana şemada kesinlik ve duyarlılık %100. Destek dışı ailelerin ölçüm paydaları boş olduğu için kesinlik ve duyarlılık tanımsız. 4.137 sentetik ağırlığın 3.009'u kapsandı. Diğer 1.128 birim 60 çekimser örneğe ait. Bunlar fiziksel yürütme milisaniyesi değildir. Yüksek aday doğruluğu ve düşük süre kapsamı aynı anda görülebilir.

## 4.4.5–6 · Boyut kalibrasyonu

[Deney](tools/storage44.py) her sınıfta 24 eğitim, 8 seçim, 24 test tablosu oluşturdu. Her çalışma 224 tablo içerir. İndeksin PostgreSQL üzerindeki gerçek boyutu, HypoPG tahminiyle aynı tablo üzerinde ölçülür. Kayıtlar işlem sonunda geri alınır. Tabloların satır sayısı, değer tekrarı, NULL oranı ve metin genişliği değişir. Kısmi indeksin seçiciliği boolean alanla değişir.

İlk koşuda [uzun ve tekrarlı metin](evidence44/storage_discovery.json) için ham tahmin o kadar yüksekti ki eski çarpan kontrolü geçerli eğitim katsayısını dışarıda bıraktı. Metin P95 mutlak yüzde hatası %1.356,10 oldu. Genel çarpan sınırını koruduk. [Yeni yöntem](size_calibration.py) bu dar sınıfta iki sabit sayfa dışında kalan bayt / satır medyanını öğrenip sonucu 8 KiB sayfaya yuvarlıyor. Değer sayısı çok düşükken B-tree aynı anahtara ait satır referanslarını bir arada depolayabilir. Bu nedenle aynı uzun metnin her satır için yeniden yazıldığını varsaymak yanıltıcı olur. Diğer sınıflarda fiziksel / ham boyut oranının grup medyanı kullanılıyor.

[Yeni sınama tabloları](evidence44/storage.json) önceki testten farklı satır sayıları, metin uzunlukları ve tekrar parametreleri içerir. Eğitim ve doğrulama düzeni sabit bırakıldı. Yöntem doğrulamada seçildi. Her sınıfta medyan hata ≤%15, P95 hata ≤%35 ve en az 20 test tablosu şartı arandı.

| Sınıf | Test tablosu | Ham medyan → yeni | Ham P95 → yeni |
|---|---:|---:|---:|
| İki int4 anahtar | 24 | %145,76 → %2,54 | %293,10 → %10,34 |
| text | 24 | %260,57 → %2,64 | %1.344,44 → %13,89 |
| int4 INCLUDE (text) | 24 | %27,44 → %6,73 | %43,30 → %19,76 |
| int4 WHERE boolean | 24 | %92,08 → %5,41 | %200,00 → %9,80 |

**Kullanım sınırı.** Katsayılar yalnız laboratuvarda isteğe bağlıdır. `index_lab.py` için `--calibration evidence44/storage.json` seçeneği vardır. Desteklenen PostgreSQL 16, 8 KiB sayfa, alan biçimi ve istatistik bulunmazsa ham tahmin korunur. Yüksek tekrarlı metin modeli 10.000–50.000 satır ve en fazla 64 farklı değer için sınırlandı. INCLUDE ve kısmi biçimler kontrollü ölçüm tasarımlarıdır. Canlı öneri ya da onay ekranına yeni bir DDL türü eklenmedi. Gerçek bütçe kontrolü her zaman gereklidir. Sınıfların dışında farklı veri dağılımları ve kısmi indeks koşulları ayrıca doğrulanmalıdır.

## 4.4.7–8 · Portföy seçimi

[choose](portfolio.py) gerçek değeri adayların birlikte sağlayacağı fayda olarak ölçer. Altı veya daha az uygun adayda tüm kümeler incelenir. Testlerde tam arama sınırı sekize çıkarılıp bağımsız bit maskesi referansıyla sonuç ve eşitlikte maliyet kontrol edildi. Büyük kümelerde n aday için n(n+1)/2 tekli ve ikili deneme sonrasında en az 3n değerlendirme kalıyorsa önce çiftler taranır. Bütçe darsa önce bayt başına ek faydaya göre bir portföy büyütülür. Bu sıra 12 aday ve 48 deneme koşulunda bütçeyi ikililerde tüketmeyi engeller. Sonra toplam yarar ve bayt başına marjinal yarar ile iki yol takip edilir. Varsayılan 96 değerlendirmeden bütçe kalırsa tek bir indeksi çıkarma veya değiştirme denenir. Süper toplamsal iki indeksin her biri tek başına önemsiz olsa bile birlikte seçilebilir. Çok daha büyük aday listelerinde tüm ikilileri bütçeye sığdırma garantisi yoktur.

[Önce](evidence44/search_before.json) · [İlk yöntem](evidence44/search_discovery.json) · [Yeni yöntem](evidence44/search.json). İki farklı tohumda 200'er sentetik problem var. Her gruptaki beş sıfır optimum ayrı tutuldu. 8 ve 10 adaylı problemlerde örtüşen kapsam ve ek çift faydası kullanıldı. Göreli kayıp = 100 × (optimum − bulunan) / optimum. Her iki grupta da medyan kayıp önce ve sonra %0. Hedef ≤%5. Tam aramanın çalıştırıldığı 200 küçük örnekte 200 eşleşme.

| Grup | Optimumu kaçıran | Ortalama kayıp | P95 kayıp | En kötü kayıp |
|---|---:|---:|---:|---:|
| 4407, önce → sonra | 90 → 38 | %8,35 → %1,64 | %34,38 → %11,49 | %54,78 → %27,30 |
| 4479, önce → sonra | 84 → 31 | %8,19 → %1,78 | %32,66 → %14,71 | %63,87 → %23,28 |

İlk yaklaşımın 4407 grubunda en kötü kaybı %31,92 idi. Yerel değişim adımı bunu %27,30'a indirdi. 4479 ikinci kontrol grubudur. Bu sentetik maliyetleri SQL süre kazanımı olarak yorumlamayın. Ayrıca gerçek PostgreSQL kopyasında yedi HypoPG adayı için 28 değerlendirmeyle aynı optimum bulundu.

Fiziksel hata deneyinde zamanlama ve karar zincirini kontrol etmek için boyut bilinçli olarak düşük tahmin edildi. 500.000 bayt sınırına 278.528 baytlık tahminle sığan indeks gerçekte 1.359.872 bayt çıktı. Sonuç `physical_budget`, `physically_verified=[]`, kalan indeks sayısı 0. `selected` alanı tahmini seçimi denetim amacıyla korur. [Onay provası](approval_lab.py) izin verilen tanıma sonradan eklenen INCLUDE gibi alanları da reddeder.

## 4.4.9 · Sürüm karşılaştırması ve sınamalar

[Ham eşleşmiş ölçümler](evidence44/comparison.json). İki ayrı PostgreSQL 16 kümesinin her birinde 2 CPU ve 768 MiB sınırı kullanıldı. Her sürüm ve hedef için 12 ısınma turu sonrasında 600 ölçüm alındı. Aynı turda iki hedef eşzamanlı çalıştı. Önce çalışan sürüm dönüşümlü değişti. İki ardışık turun sırası 2.000 yeniden örneklemede korundu. Ölçüm havuzlu `inspect_target` çağrısı ve varsayılan örneklem içindir. HTTP, geçmiş kaydı, geniş tarama ve gölge raporu bu seriye dahil değildir.

| Hedef | v4.3.9 P95 | v4.4.9 P95 | Değişim | P95 farkı %95 aralığı | Hata |
|---|---:|---:|---:|---:|---:|
| sales | 32,134 ms | 32,493 ms | +%1,12 | −3,231 … +2,432 ms | 0/1.200 |
| logistics | 33,095 ms | 30,738 ms | −%7,12 | −5,006 … +1,023 ms | 0/1.200 |

Gözlenen iki P95 değişimi de en fazla %10 artış koşulunu geçiyor. İki aralık sıfırı içerdiğinden istikrarlı bir hızlanma veya yavaşlama çıkarımı yapılamaz.

Ayrı sorgu örneklemesi deneyinde her satırın ilk değeri varsayılan v4.3.9, ikinci değeri v4.4.9 geniş taramadır. Yalnız `sample` ve bağlantı oturumunu içerir. Ölçümler beş tekrarlık medyan ve ek bir çalışmadan Python bellek tepesidir.

| Uygun sorgu | Süre ms | Python tepe bayt |
|---:|---:|---:|
| 99 | 8,97 → 9,47 | 41.418 → 41.794 |
| 100 | 8,39 → 12,96 | 41.880 → 42.256 |
| 101 | 8,05 → 10,15 | 42.150 → 42.725 |
| 1.001 | 24,38 → 38,82 | 278.298 → 1.719.440 |

1.001 ifadede on kat satır alınırken süre ve bellek de artıyor. Bu yüzden mevcut kullanıcılar 100 sorguda kalıyor. Daha geniş örneklem için seçim açıkça yapılır.

### İlk koşuda görülen kusurlar

İlk tam çalışmada 426 testin dördü başarısız oldu. Eksik `writable` test alanı eklendi. Aynı adlı iki tabloya ayrı adlar verilmemişken çekimserlik beklentisi korundu ve farklı adlarla başarı eklendi. Çift taramasının 48 değerlendirmede daha uzun planları engellediğini önceki ortak maliyet testi yakaladı. Dar bütçede önce derinleşme ve bunu sabitleyen yeni bir test eklendi.

Dördüncü hata istatistik sayfalama deneyindeydi. İlk koşunun `dealloc` sayacı bilinmiyor. Bu nedenle ilk arızanın nedeni kesinleştirilemedi. Yeniden üretim için özellikle küçük bir `pg_stat_statements.max=500` ile [negatif kontrol](evidence44/paging_evictions.json) çalıştırıldı. 21 tahliye döngüsü görüldü. Üretilen 1.001 sorgudan 487'si görünür kaldı. Test beklendiği gibi başarısız oldu. [Ayrı kontrol](evidence44/paging_confirm.json) 0 tahliye ve 1.000 tekil sonuç verdi. Ortak test sunucusu ardışık deneylerin sayaçlarını tutabilmek için 20.000 yuva kullanıyor. Bu değişiklik kullanıcı veritabanına uygulanmaz. `selection.complete` yalnız anlık görünür ve uygun satırlar içindir. Sunucunun daha önce sildiği istatistikleri geri getirmez.

### Geniş sorgu stresi

[API deneyi](evidence44/api_stress.json) ayrı geçici sunucuda, tam testlerle aynı makinede ve aynı sırada çalıştı. FastAPI TestClient ağ gecikmesini içermez. Her senaryoda [sales fixture](tools/release41.py) üzerine 500 dar tablo ve 1.001 farklı `SELECT … FROM sales.events LIMIT 0` ifadesi eklendi. Kısa senaryoda i=1…1.001 için i'nin 10 bitlik gösterimindeki her bir 1 yerine id ve 0 yerine customer kullanıldı. Geniş senaryoda id alanı i kez yazıldı. Böylece iki durumda da 501 tablo ve 1.006 uygun ifade vardı. İstek sırası ilk 100, geniş tarama, tekrar ilk 100 oldu.

- Kısa ifadeler için geniş istek 997,69 ms içinde 1.000 satır döndürdü. 6 satır kapsam dışı kaldı.
- Geniş ifadelerde 8.063,10 ms sonunda `analysis_deadline` ve `partial` görüldü. Öneri listesi boştu. 100'lük sonraki istek tamamlandı. Tüm çağrılar bittiğinde havuzda kullanımda olan bağlantı sayısı 0 idi.
- HTTP 200 tek başına yeterli değildir. İstemci `status`, `warnings` ve varsa `selection.complete` değerlerini incelemelidir. Tekil gözlemler yük testi veya P95 iddiası için yeterli değildir.

### Yerel kabul

[Önceki ve yeni test özeti](evidence44/checks.json) · [Statik bağımlılıklar](evidence44/architecture.json). Temiz Windows kopyası, PostgreSQL 16, HypoPG, pg_stat_statements, Chrome ve Python bağımlılık denetimi kullanıldı. Test kimlikleri karşılaştırıldı. Önceki 402 kimlik korundu, 26 yenisi eklendi. Değişen beklentiler yukarıdaki davranış farklarına karşılık geliyor. Tüm testlerden sonra tek uyarı Starlette TestClient'ın httpx desteği için kullanım dışı bırakma bildirimi oldu. Bağımlılık geçişi ayrıca sınanmalı.

| Ölçüm | v4.3.9 | v4.4.9 | Eşik |
|---|---:|---:|---:|
| Başarılı test | 402 | 428 | Tümü |
| Atlanan / hatalı / başarısız | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| Satır | %95,79 | %95,81 (5.211/5.439) | ≥%93 |
| Dal | %91,82 | %92,05 (1.701/1.848) | ≥%90 |
| Uygulama modülleri / bağımlılık / döngü | 63 / 208 / 0 | 63 / 208 / 0 | Döngü yok |

Eşikler projenin toplamına uygulanır. Örneğin `external_validation.py` dal kapsamı %70 ile takibe değer. Ortak dosyalarda birleşik kapsam kaybı yok. Statik modül sayımına deney araçları ve testler dahil edilmedi. Kapsam sayımında deney araçları dahildir.

### Yeniden çalıştırma

Ayrı ve atılabilir iki PostgreSQL 16 sunucusu, 8 KiB sayfa, HypoPG, `shared_preload_libraries=pg_stat_statements` ve veritabanı/rol oluşturabilen laboratuvar hesabı gerekir. Ortam değişkenleri `LAB_A` ve `LAB_B` iki sunucuyu, `DATABASE_URL` ve `V34_TEST_DSN` test sunucusunu gösterir. Tam paket için `pg_stat_statements.max=20000`, negatif sayfalama kontrolü için yalnız ayrı kümede 500 kullan. Tarayıcı bağımlılıkları ve eşikler [CI dosyasında](.github/workflows/ci.yml). Yerel Chrome için `TUNER_BROWSER_CHANNEL=chrome`. Önceki sürümü boş bir kardeş dizine aç.

```sh
git worktree add --detach ../baseline439 35f78362da768fd2c919100ae57626454a839b04
python -m pip check
python -m tools.paging44 ../baseline439
python -m tools.paging44
python -m tools.lineage44
python -m tools.holdout44
python -m tools.accuracy44 ../baseline439
python -m tools.accuracy44 .
python -m tools.accuracy44 ../baseline439 --final
python -m tools.accuracy44 . --final
python -m tools.storage44
python -m tools.search44
python -m tools.reliability42 compare ../baseline439
python -m coverage run -m pytest -q -rs --junitxml=results.xml
python -m coverage json
python tools/import_graph.py
```

Doğruluk ve boyut araçlarında JSON içindeki `passed` alanını ayrıca kontrol et. İlk manifestodaki olumsuz sonucun korunması beklenir. Son SQL seti, fiziksel şekiller ve portföy kontrolleri [otomatik sınamalarda](tests/test_release44.py) değerlendirilir. [Uzak koşular](https://github.com/BaturalpB/autonomous-db-tuner/actions?query=branch%3Arelease%2Fv4.4.9) için iki işin de aynı commit üzerinde başarılı olması gerekir.

### Geri dönüş ve v4.5

Geniş tarama maliyetli ise `--full` veya `full=true` seçimini kaldır. Laboratuvar kalibrasyonunu kapatmak için `--calibration` parametresini kaldır. Tam geri dönüş için v4.3.9 kodunu yeniden dağıt. Bu sürüm metadata DDL'i değiştirmedi. Geri dönüşte 500 tablo sınırı yeniden geçerlidir. Farklı örneklem büyüklüğündeki iki kaydın ortak sorguları dışında kalan süreyi doğrudan karşılaştırma.

[Sonraki aşamada](ROADMAP-v4.5.md) öğrenen politikayı seçmeden önce şema, sorgu ve zaman ayrımını kilitle. Bu sürümün SQL setleri ve deneyleri artık geliştirme verisidir. Gerçek iş yükünde bağımsız doğrulama ve kalıcı indeks uygulaması açık kalıyor.

**Kod okuması.** [monitor.sample](monitor.py) → [advise](live_advisor.py) → [analyze](query_scope.py) → [choose](portfolio.py). İlk üç adım adaylar ve süre kapsamı üretir. Son adım laboratuvarda bir bütçe ve ortak fayda fonksiyonu gerektirir.

**Alıştırma.** 12 aday, 48 ortak plan değerlendirmesi ve yeterli disk alanı varsa tekli ve ikili kümeleri sırayla taramak neden eksik kalır? Kaç çift henüz ölçülmemiş olur?

**Kontrol.** 12 tekli ve 66 çift toplam 78 deneme ister. İlk 48 değerlendirme 36 çifti görür. Kalan 30 çift ve üçlülerin tamamı incelenmemiştir. Bu yüzden dar bütçede önce bir çözüm büyütülür. Bu tercih her çiftin yakalanmasını garanti etmez.
