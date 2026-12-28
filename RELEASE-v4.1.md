# v4.1.9 yerel sürüm raporu

Karşılaştırma noktası v4.0.9 etiketi (b045e2f). Ağırlıklar v4.0.9 denetimindeki v4.1 iş planına aittir. Bu puanlar ürünün genel hazır olma yüzdesini veya beklenen hızlanmayı göstermez. Bu sürüm için kullanıcı yerel doğrulama ve paketleme istedi. GitHub Actions çalıştırılmadı.

## Test ve mimari karşılaştırması

| Ölçü | v4.0.9 | v4.1.9 |
|---|---:|---:|
| Geçen / toplam | 213/213 | 331/331 |
| Atlanan / başarısız | 0 / 0 | 0 / 0 |
| JUnit süresi | 139,04 s | 185,17 s |
| Satır | 2827/3064 (%92,27) | 3575/3759 (%95,11) |
| Dal | 862/1002 (%86,03) | 1157/1282 (%90,25) |
| Birleşik | %90,73 | %93,87 |
| Modül / statik bağımlılık / döngü | 52 / 179 / 0 | 57 / 191 / 0 |

[Dosya bazında sonuçlar](checks-419.json) ve [bağımlılık raporu](architecture-419.json). Önceki 213 test kimliği korundu. Bileşik indeks için beklenen çıktı güncellendi. Yeni 118 test ile toplam süre yaklaşık %33 arttı. Ara verilen koşunun süresi dışarıda bırakıldı, son koşu temiz kopyada kesintisiz tamamlandı. Her iki sürümde Starlette TestClient ile httpx kullanımına ilişkin bir kullanımdan kaldırma uyarısı görüldü. pip check temiz. CI dosyasındaki %90 satır, %85 dal ve sıfır atlama kontrolü yerelde geçti. GitHub Linux çalıştırıcısı doğrulanmadı.

ML tahmininde dal kapsamı %65 → %90, ajan değerlendirmesinde %71,88 → %96,88. Dış doğrulamada satır kapsamı %56,36 → %92,73, veri seti oluşturucuda %79,75 → %97,53. Dış doğrulama testinde 20 sentetik eğitim satırıyla üretilen geçici model, ayrı PostgreSQL veritabanında 80 gerçek sorgu ölçümü ve sayaç sızıntısını reddetme denendi. Ajanın beş politikası üç tohumla aynı tarihsel veride tekrar oynatıldı. Bağımsız değerlendirme kararı sayısı hâlâ altı.

## Deney sonuçları

**Karar** — Salt okunur pilot ve yalıtılmış indeks deneyleri için yerel paket hazır. Canlı indeks uygulaması için bir onay çıkarılmıyor. İzleme raporunun gecikmesi ile önerilen indeksin sorgu süresine etkisi ayrı deneylerde ölçüldü.

### Sürümler arası izleme maliyeti

| Deney ve hedef | v4.0.9 P50 → v4.1.9 P50 (ms) | P50 fark | P95 (ms) | P95 fark | Hata (eski / yeni) |
|---|---:|---:|---:|---:|---:|
| Ön deney A | 17,052 → 17,249 | +%1,16 | 27,375 → 28,643 | +%4,63 | 0/30 ve 0/30 |
| Ön deney B | 16,947 → 17,319 | +%2,19 | 28,321 → 29,462 | +%4,03 | 0/30 ve 0/30 |
| Son deney A | 20,429 → 19,729 | −%3,42 | 28,502 → 26,257 | −%7,88 | 0/30 ve 0/30 |
| Son deney B | 21,467 → 20,546 | −%4,29 | 27,768 → 29,759 | +%7,17 | 0/30 ve 0/30 |

[Ön deney](release-419-pilot.json) CTE ve büyük harf düzeltmelerinden önce, [son deney](release-419.json) paketlenen kodla yapıldı. İkisini tek dağılımda birleştirmedik. A sales, B logistics şemasını kullanıyor. Son deneyde B için medyan 0,92 ms düştü ama yavaş uçta P95 yaklaşık 1,99 ms arttı. Bir turda yalnızca iki en yavaş gözlem P95 ve üstünde kaldığından kalıcı performans değişikliği atfetmek için veri az. Bu sayıların hiçbiri TPS değil.

Son deneyde ölçüm sırasını korumak için art arda gelen AB ve BA turlarını çift olarak yeniden örnekledik. 15 çift, 10.000 tekrar, sabit tohum. A için yeni eksi eski P50 farkının merkezî %95 bootstrap aralığı [−3,078, +0,453] ms, P95 aralığı [−6,693, +13,225] ms. B için sırasıyla [−2,432, +1,811] ve [−7,218, +5,437] ms. Dört aralık da sıfırı içeriyor. Bu küçük deney ne kalıcı hızlanmayı ne de eşdeğerliği kanıtlıyor.

~~~python
import json, random, statistics
m = json.load(open("release-419.json"))["monitor"]
for old,new in zip(m["v4.0.9"],m["v4.1.9"]):
    rng = random.Random(419)
    diffs = [[],[]]
    for _ in range(10000):
        ids = [2*i+j for i in rng.choices(range(15),k=15) for j in (0,1)]
        a,b = [sorted(x["samples"][i] for i in ids) for x in (old,new)]
        diffs[0].append(statistics.median(b)-statistics.median(a))
        diffs[1].append(b[28]-a[28])
    print([(sorted(d)[249],sorted(d)[9749]) for d in diffs])
~~~

### İndekssiz ve indeksli kopyanın karşılaştırılması

| Deney | HypoPG maliyet düşüşü | Ağırlıklı okuma (ms) | Okuma düşüşü | Yazma P95 (ms) | Yazma farkı |
|---|---:|---:|---:|---:|---:|
| Ön A | %70,39 | 54,279 → 11,326 | %79,13 | 1,2596 → 1,6432 | +%30,45 |
| Ön B | %70,35 | 60,615 → 10,922 | %81,98 | 1,0645 → 1,8211 | +%71,08 |
| Son A | %69,45 | 59,390 → 10,484 | %82,35 | 1,0602 → 1,1086 | +%4,57 |
| Son B | %70,35 | 56,711 → 10,538 | %81,42 | 1,1924 → 1,1780 | −%1,21 |

Her deneyde `customer` ve `day` tek sütun indeksleri seçildi. 3.000.000 bayt bütçe altında tahmin 2.785.280, gerçek boyut 991.232 bayt. Tahmin yaklaşık 2,81 kat yüksek. Fazla tahmin bütçeye sığabilecek başka adayları eleyebilir. `id=125` sorgusu doğrudan bu indekslerle karşılanmıyor. Toplam kazancı her sorguya genellemek hatalı olur. Her iki sunucuda da fiziksel indeks ve oturumdaki sanal indeks sayısı deney sonunda sıfırdı.

Yazma sonuçları iki koşu arasında kararsız. Tek satır deneyiyle bir yazma bütçesi belirlemedik. Otomatik karar vermeden önce kopyada gerçek değer değişimi, INSERT, DELETE, eşzamanlı istemciler ve commit içeren yük altında tekrar ölçülmeli. Aynı veri dağılımındaki iki küme, farklı sektörlerdeki iki bağımsız iş yükü kadar güçlü kanıt sağlamaz.

## Kabul kanıtları

| Paket | Puan | Davranış ve kontrol |
|---|---:|---|
| 4.1.0 | 12 | Fiziksel sütun eşleme, kendisiyle karşılaştırma ve belirsizlik nedenleri. [Birim örnekleri](tests/test_v410.py) ve PostgreSQL üzerinde sütun yer değiştirme deneyi |
| 4.1.8 | 12 | Profil sınırı, token değişimi, kapatma hatası. [Erişim](tests/test_v418.py) ve [iki süreç, kopma ve kapasite iadesi](tests/test_monitor.py) |
| 4.1.1 | 14 | Ayrı metadata deposu, hedef kimliği, ham sorgu ve DSN içermeyen kayıt, eşzamanlı tekrar teslim. [Geçmiş](monitor_history.py) |
| 4.1.2 | 12 | Zaman aralığı, sıfırlama, sıralamaya giren ve çıkan sorgular. [Sayaç testleri](tests/test_delta.py) ve okuma esnasında değişim |
| 4.1.3 | 10 | Kaynak şema sırası yoksa şemasız tablo için çekimser kalma. [Kapsam](query_scope.py) |
| 4.1.4 | 10 | [22 etiketli örnek](tools/labels41.py) için [eski](labels-409.json) ve [yeni](labels-419.json) kategori sonuçları |
| 4.1.5 | 8 | Eşitlik ön eki, aralık ve sıralama, en fazla 3 sütun ve 64 öneri. Mevcut INCLUDE sütunu anahtar sayılmaz. Kısmi indeks koşulsuz kapsam sağlamaz. Yeni INCLUDE veya kısmi indeks DDL üretimi yok |
| 4.1.6 | 12 | [Laboratuvar](index_lab.py) ile iki ayrı kopyada tahmini maliyet, fiziksel okuma, yazma P95 ve boyut |
| 4.1.7 | 5 | [100 sabit tohumlu örnek](tests/test_release41.py) üzerinde bağımsız tam arama ile amaç ve eşit kazançta minimum boyut kontrolü. Çakışma örneğinde A+C seçiliyor |
| 4.1.9 | 5 | [Deney](tools/release41.py), [ham ölçümler](release-419.json), yerel test ve paket. Uzak CI sonucu açık |

## Hangi karar değişti?

Bir sorguda `WHERE customer=32 AND day BETWEEN 5 AND 7` varsa danışman tek sütunları ve (customer, day) adayını değerlendirebilir. Aynı 100 ms üç adayda da görünebilir. Bunları toplamak gerçekte olmayan 300 ms tasarruf yaratır. [Portföy seçimi](portfolio.py) her kümenin kazancını birlikte sorar. Laboratuvarın amacı her sorgu için çağrı sayısı × (başlangıç maliyeti − ortak plan maliyeti) toplamıdır. Maliyet birimi milisaniye değildir.

Bütçeye tek başına sığan en fazla altı adayda tüm alt kümeler denenir. Daha büyük kümelerde ek kazanç / bayt ile ilerlenir. Laboratuvarda en fazla 12 aday ve yaklaşık aramada 96 küme, demoda 48 küme sınırı vardır. Tekli ön ölçümler ve son doğrulama bu sınıra dahil değildir. Yaklaşık yöntem birlikte fayda sağlayan iki zayıf adayı kaçırabilir. Tam arama da yalnızca kendisine verilen adaylar ve maliyet modeli içinde optimumdur.

### Kapsam ve doğruluk

| Yapısal aday ölçüsü | v4.0.9 | v4.1.9 |
|---|---:|---:|
| Doğru / fazla / eksik | 9 / 3 / 19 | 28 / 0 / 0 |
| Kesinlik | 9/12 = %75 | 28/28 = %100 |
| Duyarlılık | 9/28 = %32,14 | 28/28 = %100 |

Etiketler elle hazırlanmış sentetik fiziksel sütun dizileridir. Sorgu başına birden fazla aday olabilir. Bu küçük geliştirme seti gerçek iş yükü için bağımsız doğrulama sağlamaz. Karma OR, özyinelemeli CTE ve hesaplanmış projeksiyonlar sınırlıdır. `partial` durumunda güvenilir parçalar aday üretebilir, satır tam çözüm oranına katılmaz.

`TUNER_SOURCE_PATHS` isteğe bağlıdır. Örneğin `{"sales":["sales","public"]}` yalnızca tüm kaynak oturumlarında bu etkin sıra ve aynı nesne görünürlüğü garanti ediliyorsa kullanılmalıdır. Geçici tablo, görünüm, rol farkı veya eksik katalog gölgeleme yaratabilir. Böyle bir ortamda boş bırakın. İzleme bağlantısının şema sırası asıl oturumun sırasını kanıtlamaz. İlk 100 seçimi ve 500 tablo sınırı sürüyor. [Kurulum ve delta semantiği](ROADMAP-v4.1.md).

## Pilot öncesi kontroller ve v4.2 önerisi

1. İzleme için ayrı, salt okunur profil ve en az yetkili bir rol kullanın. Birden fazla hedef varsa token erişimini profille sınırlayın. Her worker kendi havuzunu açar. İki süreç ve ikişer bağlantı testinde dört farklı aktif PostgreSQL oturumu görüldü. Bu deney uzun süreli bağlantı fırtınasını kapsamıyor.
2. Ayrı bir kopyaya geçişte sistem kimliği ve veritabanı OID değeri korunmuşsa TUNER_LINEAGE ayarını profile göre değiştirin. Kullanılan şemalar ve sütun adları geçmişte tutulur. Geçmiş deposuna erişimi buna göre yönetin.
3. 4.2 için önce daha uzun izleme ve gerçek yazma yüküyle ayrı bir performans bütçesi tanımlayın. Değer değiştiren işlemler ve karma trafik altında önce/sonra P95, TPS, WAL ve indeks boyutunu ölçün. Bu ölçümler elde edilene kadar öneriler gözden geçirme aşamasında kalsın.
4. ML tarafında şema, sorgu ailesi ve zaman bazında ayrılmış yeni bir değerlendirme seti kurun. Eğitim medyanı ve plan maliyetine göre sıralamayı referans alın. MAE, R² ve en pahalı sorguları bulma başarısını ayrı izleyin. Tarihsel dış R² −0,042 idi. Yeni testler modelin bu skoru iyileştirdiğini göstermiyor.
5. Ajanı daha fazla bağımsız karar üzerinde sabit politika ve eylemsizlikle karşılaştırın. Kazanç, yazma maliyeti ve pişmanlığı birlikte raporlayın. Otomatik DDL öncesinde gölge mod, insan onayı ve geri alma testi öneriliyor. Bunlar v4.2 plan önerileri. Bu pakette v4.2 başlatılmadı.

### Kod okuma ve öz denetim

[monitor_delta.compare](monitor_delta.py) → [live_advisor.advise](live_advisor.py) → [query_scope.analyze](query_scope.py) → [portfolio.choose](portfolio.py) → [index_lab.validate](index_lab.py) sırasıyla okunabilir. Bunlar farklı giriş noktalarından çağrılır. Delta raporu otomatik olarak laboratuvara aktarılmaz.

Örnek — İki sorgu bir aralıkta toplam 1.000 ve 100 ms sürsün. A ve B birinci sorguyu sırasıyla %70 ve %60, C ikinci sorguyu %90 hızlandırsın. A+B birlikte ilk sorguya en fazla %70 kazandırıyorsa iki eşit boyutlu indeks için en iyi seçim nedir? [Kontrol testi](tests/test_budget_regression.py) A+C için 700 + 90 = 790 ms bekler. A+B toplamı 700 ms'dir. Bunlar örnek değerlerdir.

## Deneyin tekrar edilmesi

Python 3.11 ve temiz sanal ortam kullanıldı. PostgreSQL 16, HypoPG, ön yüklenmiş pg_stat_statements, sunucu başına 2 CPU, 768 MiB ve 20 bağlantı. Testler için geçici sunucunun yönetim bağlantısını DATABASE_URL ve V34_TEST_DSN ile verin. Chrome için TUNER_BROWSER_CHANNEL değerini chrome yapın. LAB_A ve LAB_B yalnızca geçici iki farklı kümenin yönetim bağlantıları olmalıdır. Test ve deneyler rol ve veritabanı oluşturup kaldırır. Üretim bağlantısı kullanmayın.

~~~powershell
python -m pip install -r requirements-win-py311.lock
python -m pip check
python -m coverage run -m pytest -q -rs --tb=short --durations=5 --junitxml=results.xml
python -m coverage json
python tools/import_graph.py
git archive -o ../baseline409.zip v4.0.9
Expand-Archive ../baseline409.zip ../baseline409
python tools/labels41.py ../baseline409
python tools/labels41.py .
python tools/release41.py ../baseline409
~~~

Eski testleri aynı ortamla çıkarılan dizinde ve yeni bir geçici sunucuda tekrarlayın. ZIP kullananlar eski sürüm ağacını ayrıca sağlamalı. İzleme süresi havuzdan bağlantı edinme, katalog, istatistik ve Python analizini içerir. HTTP, TLS kurulumu ve kullanıcı kuyruğu dahil değildir. İki küme aynı makinede çalışır. Her birinde 60 bin satır, aynı dağılım ve beş sorgu vardır. İlk dört turun ardından her sürüm için 30 tur ölçülür. Her turda iki hedef paraleldir, sürüm sırası AB, BA şeklinde değişir. P95 sıralanmış 30 örneğin 29. değeridir. Başarısız örnekler hata oranına girer, süre dağılımına girmez.

### Fiziksel deneyin sınırları

İzleme servisi yakaladığı metni çalıştırmaz. Ayrı bir deneme için `TUNER_LAB_DSN` ile adı `tuner_lab_` öneki taşıyan atılabilir kopyayı gösterin. Yalnızca güvenilir ve elle incelenmiş sabit değerli SQL içeren bir JSON dizisi verin. Örnek girdi `[{"sql":"SELECT * FROM sales.events WHERE customer=32","calls":3}]`. Komut `python index_lab.py workload.json --budget-bytes 3000000`. Ad denetimi tek başına izolasyon sağlamaz. Dış etkili fonksiyonlar ve tetikleyiciler içeren kopya kullanmayın.

Fiziksel deney ABBA sırasıyla indekssiz, indeksli, indeksli, indekssiz çalışır. Her kol geri alınır. Sorgu başına 20 ölçümün medyanı alınır, iki kolun medyanları çağrı sayısıyla ağırlıklandırılır. Yazma P95 aynı sütunu kendi değerine güncelleyen tek satırlık UPDATE için 40 örneğe dayanır. Ağ dahil, commit hariçtir. Gerçek değer değişimi, çoklu yazıcı, WAL ve kalıcı bakım maliyetini temsil etmez. Fiziksel boyut bütçeyi aşarsa veya yazma gecikmesi uygulama sınırını geçerse seçim yeniden değerlendirilmelidir. Canlı hedefe otomatik uygulama yoktur.
