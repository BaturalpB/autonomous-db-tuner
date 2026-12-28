# v4.1 | Öneri doğruluğu ve gözlem kapsamı

## 4.1.0 | Sütun nasıl bulunuyor?

[Önceki izleme sistemi](MONITOR-v4.0.md) tablo adını çözüp sorgudaki sütun adını doğrudan katalogda arıyordu. İsimler yer değiştirince geçerli ama yanlış bir sütun bulunabiliyordu.

~~~sql
-- Geçici test veritabanındaki örnek
CREATE TABLE sales.t(id int, flag int);
INSERT INTO sales.t VALUES (2, 7);
SELECT * FROM sales.t AS a(flag,id) WHERE a.id=7;
~~~

| Sıra | Fiziksel ad | Sorguda görünen ad | Değer |
|---|---|---|---|
| 1 | id | a.flag | 2 |
| 2 | flag | a.id | 7 |

PostgreSQL satırı döndürür. Çünkü a.id ikinci sütundur. [bindings](live_advisor.py) katalog sırasındaki sütunları görünen adlarla eşler. Kısmi listede kalan sütunlar adlarını korur. Çakışma varsa tahmin yapmaz. resolve önce tablo örneğini, ardından fiziksel sütunu bulur. Böylece aynı tabloya farklı adlarla yapılan JOIN desteklenir.

predicates yalnızca WHERE ve JOIN ON içindeki doğrudan eşitliklere parantez ve AND üzerinden ulaşır. NOT, OR ve IS FALSE altında bulunan eşitlikleri tek başına kullanmaz. Bir tablo örneğinin iki sütunu arasındaki karşılaştırmayı da eler. Ayrı tablo örneklerinin JOIN eşitlikleri korunur. parse_select SQLGlot ile tek ifade koşulunu denetler. Metin içindeki noktalı virgül ifadeyi bölmez. İzleme sorgusu kullanıcı SQL'ini çalıştırmaz.

## Rapor nasıl okunur?

1. [monitor.sample](monitor.py) içinde geçerli veritabanı, izleme rolü dışındaki kullanıcılar, üst düzey çağrılar, pozitif çağrı sayısı, görünen queryid, en fazla 4096 karakter ve SELECT başlangıcı filtrelenir. Örneğin WITH ile başlayan veya uzun bir ifade bu aşamada elenir. Bu filtrelerden önceki bütün sunucu yükünü ölçmüyoruz.
2. selection.eligible ve eligible_ms bu filtrelerden sonra, LIMIT öncesinde pencere fonksiyonlarıyla hesaplanır. PostgreSQL toplam süreye göre ilk 100 kaydı döndürür. excluded_by_limit bu kesintinin büyüklüğüdür. İstatistik kaynağı yoksa veya erişilemiyorsa selection null döner. limited_statistics uyarısında yalnızca görünür kayıtlar sayılabilir.
3. [advise](live_advisor.py) her giriş kaydını bir kez sayar. coverage.sampled seçilen satır sayısıdır. calls ve parmak iziyle birleştirilmiş workload uzunluğu farklı olabilir. coverage.reasons sayılarının toplamı sampled değerine eşittir. Eski skipped yalnızca rejected ve parse_error toplamıdır.
4. query_pct = 100 × resolved / sampled. workload_pct = 100 × resolved_ms / sampled_ms. Payda sıfırsa sonuç null olur. Sürelerin birimi ms, sayaçlar birikimlidir. Örneğin 10 ms çözülen, 90 ms belirsiz iki kayıt için oranlar %50 ve %10 çıkar. Mevcut uygun indeks de çözülmüş sayılır. Aynı sorgu iki indeks adayı üretse bile süre kapsamına bir kez eklenir.

| Durum | Yorum |
|---|---|
| suggested / indexed | İncelenen eşitlikler çözüldü. En az bir yeni aday var veya tümü mevcut indeks ön ekleriyle karşılandı |
| partial | Desteklenen kısım aday üretebilir. Kayıt tamamen çözülenlere katılmaz |
| unqualified_table / unknown_table | Açık şema yok, kaynak biçimi destek dışı veya tablo katalogda yok |
| ambiguous_alias / unknown_column | İsimler güvenilir biçimde eşleşmedi |
| same_relation | Eşitliğin iki tarafı aynı tablo örneğinden |
| no_predicate / unsupported | İncelenecek WHERE veya ON yok ya da koşul destek dışı |
| rejected / parse_error | İfade kabul edilmedi veya ayrıştırma ve analiz sırasında hata oluştu |
| mixed | Birleştirilen workload satırındaki girişler farklı durumlarda. reasons özgün satırları sayar |

Bu oranlar WHERE ve ON eşitliklerini çözümleme kapsamıdır. JOIN USING, HAVING, sıralama, plan faydası ve seçicilik ölçülmez. Mevcut katalog sonradan değişmişse geçmiş SQL'in fiziksel karşılığı farklı olabilir. Adaylara atanan observed_ms değerleri örtüşebilir. Bunları toplayıp tasarruf hesabı yapmayın. LIMIT öncesi sayımın büyük istatistik kümelerindeki maliyeti henüz ölçülmedi.

## Doğrulama

Yerel tam paket, ayrı kaynak kopyası, geçici PostgreSQL 16 ve Chrome ile 144,33 saniyede 232 test geçti, 0 atlandı. Starlette/httpx uyarısı sürüyor. Satır 2879/3120 (%92,28), dal 883/1026 (%86,06), birleşik %90,74. test_real_alias_and_limit gerçek tabloda (2,7) satırını ve flag adayını doğruladı. 103 uygun kayıttan 100 seçildi, 3 kayıt limit dışında raporlandı. Bu sürüm için uzak CI çalıştırılmadı.

[Çevrimdışı örnekler](tests/test_v410.py) ve [gerçek sunucu testi](tests/test_monitor.py) için ayrı PostgreSQL test ortamı kullanın. Kurulum ve izinler [izleme rehberinde](MONITOR-v4.0.md). Performans iddiası yok. Bu aşamanın kabul ölçütleri fiziksel sütun, ret nedenleri ve paydaların doğruluğudur.

~~~powershell
python -m pytest -q tests/test_v410.py tests/test_monitor.py
python -m coverage run -m pytest -q -rs --tb=short
python -m coverage json
~~~

Kontrol — 103 uygun kayıttan 100 örneklendiğinde 90 kayıt çözülürse query_pct %90 olur. Kesilen üç kayıt selection altında görülür. 90 kaydın süre payını hesaplamak için ayrıca resolved_ms ve sampled_ms gerekir.

## 4.1.8 | Profil izolasyonu ve havuz dayanıklılığı

Bu iş paketi 4.1.0 sonrası öne alındı. Numaralar geliştirme planındaki iş kimlikleridir. 4.1.1–7 sırada bekliyor.

### HTTP servisini yapılandırma

Tek token ile çalışan mevcut kurulumda TUNER_MONITOR_TOKEN tüm hedeflere erişir. Ayrı izinler için bu değişkeni süreç ortamından çıkarın. [Profil ayarlarına](MONITOR-v4.0.md) ek olarak aşağıdaki izin listesini tanımlayın. Gizli değerleri JSON içine yazmayın. TUNER_KEY_SALES ve TUNER_KEY_OPS için farklı, yüksek entropili, 32–512 karakterlik boşluksuz yazdırılabilir ASCII token'ları gizli bilgi yöneticisinden süreç ortamına yükleyin.

~~~powershell
$env:TUNER_MONITOR_ACCESS='{"TUNER_KEY_SALES":["sales"],"TUNER_KEY_OPS":["sales","clinic"]}'
python -m uvicorn monitor_api:app --host 127.0.0.1 --port 8040
~~~

İzin listesi 1–64 anahtar kabul eder. Boş liste, bilinmeyen profil, aynı token'ın tekrarı, yinelenen anahtar veya iki modun birlikte tanımlanması başlangıcı durdurur. Token değişikliğinde bütün worker süreçlerini yeniden başlatın. Eski worker kapanana kadar eski kuralları uygulayabilir. İstemci Authorization başlığına Bearer ve token değerini gönderir. Uzaktan erişim TLS gerektirir.

[access_rules ve authorize](monitor_api.py) her kimlik bilgisine değiştirilemez bir profil kümesi bağlar. GET /profiles sadece bu kümeyi listeler. GET /profiles/{name} izin kontrolünü inspect_target çağrısından önce yapar. Başlık eksik, yinelenmiş veya geçersizse 401 döner. Yetkisiz ve var olmayan profil aynı 404 yanıtını üretir. Böylece izin dışındaki bir profilin varlığı bu yanıtla açıklanmaz. Kural yalnızca izleme HTTP servisine aittir. CLI doğrudan süreçteki DSN'leri kullanan operatör aracıdır. Bu yapı kullanıcı dizini, otomatik süre sonu veya tam RBAC sağlamaz.

### Kesinti davranışı

Yerel tam paket ayrı kaynak kopyası, geçici PostgreSQL 16 ve Chrome ile 141,58 saniyede 246 test geçti, 0 atlandı. Starlette/httpx uyarısı sürüyor. Satır 2910/3152 (%92,32), dal 900/1044 (%86,21), birleşik %90,80. İki süreçte kesinti sonrasında dört farklı PostgreSQL oturumu eşzamanlı kullanılabildi. Uzak CI çalıştırılmadı.

[MonitorPool.session](monitor_pool.py) aktif oturum başarısız olursa işlem hatasını iletir. Sorguyu tekrar yürütmez. İç finally bloğu bağlantı kapatma hatasında da semafor iznini iade eder. Sonraki istek kapasiteyi kullanabilir. Havuz süreç başına sınırlıdır. İki süreç × iki oturum = dört eşzamanlı bağlantı. Profil sayısı bu çarpana girmez.

[test_scope_and_rotation](tests/test_v418.py) yetkisiz isteğin analiz katmanına ulaşmadığını ve yeniden başlatmada token değişimini denetler. [test_two_process_recovery](tests/test_monitor.py) iki ayrı Python sürecinde havuzları eşzamanlı doldurur, üçüncü isteği reddeder, her süreçte yalnızca kendi geçici test rolünün ikinci oturumunu sonlandırır ve dört ayrı aktif bağlantının geri geldiğini doğrular. Bu deney ağ bölünmesi, Uvicorn yük testi veya PostgreSQL küme kesintisini kapsamaz. Amaç kapasite doğruluğudur, hız karşılaştırması yapılmaz.

~~~powershell
python -m pytest -q tests/test_v418.py tests/test_monitor.py
~~~

Kontrol — sales token'ı ile clinic çağrıldığında neden havuz dolu olsa bile 404 bekliyoruz? HTTP erişim kontrolü veritabanı havuzundan bağlantı alınmadan önce tamamlanır. Süreç genelindeki HTTP kabul sınırı ayrıca devreye girebilir.

<a id="metadata"></a>

## 4.1.1 | Merkezi analiz geçmişi

Geçici PostgreSQL 16 sunucusunda iki hedef, ayrı metadata veritabanı ve Chrome ile 249 test geçti, 0 atlandı. 145,58 s, bir Starlette/httpx uyarısı. Satır 2988/3232 (%92,45), dal 908/1054 (%86,15), birleşik %90,90. Eşzamanlı iki teslim tek satır üretti. Profil yönlendirme, farklı lineage, yetkisiz erişim ve devre dışı depo testleri geçti. Gerçek fiziksel taşıma ve farklı kümeler arası failover sınanmadı. 53 modül, 183 bağımlılık, döngü yok.

4.1.8 öne alındığı için geliştirme sürümü 4.1.9-dev olarak gösterilir. Bu aşama 4.1.1 iş paketidir.

### Kurulum ve izinler

1. Hedeflerden ayrı bir PostgreSQL veritabanında sahibi olarak [metadata.sql](metadata.sql) dosyasını çalıştırın. Örneğin psql içinde `\i metadata.sql`. Tabloları izlenen hedefte kurmayın. Ayrı bir çalışma rolüne CONNECT ve aşağıdaki asgari şema izinlerini verin. Örnek rol adı tuner_writer.

~~~sql
GRANT USAGE ON SCHEMA tuner_meta TO tuner_writer;
GRANT SELECT, INSERT ON tuner_meta.instances, tuner_meta.runs TO tuner_writer;
~~~

2. TUNER_METADATA_DSN değerini izleme sürecine gizli bilgi yöneticisinden verin. Bu bağlantı havuzun dışında ve işlem başına açılır. Metadata sunucusuna ayrı bağlantı bütçesi ayırın. CLI ve API aynı depoyu ve profil adlarını kullanmalı. Çalışma rolü tüm kayıtları okuyabildiği için DSN'yi kullanıcılara dağıtmayın.
3. Hedefte izleme rolünün pg_catalog.pg_control_system() işlevini çalıştırabilmesi gerekir. Testte DBA geçici okuyucu rolüne yalnızca bu işlev için EXECUTE verdi. Kurum politikanız izin vermiyorsa geçmişi etkinleştirmeyin. Kimlik okunamazsa işlem durur, profil adına göre tahmin yapılmaz. Normal izleme bu yetkiye ihtiyaç duymaz.
4. Bağımsız fiziksel kopyalar aynı küme kimliğini ve OID'yi taşıyabilir. Aynı profil farklı bir kopyaya yönlendirildiğinde TUNER_LINEAGE_SALES gibi büyük harfli profil son ekine sahip ortam değişkenine yeni ve kalıcı bir UUID atayın. Belirtilmezse sıfır UUID kullanılır. Aynı geçmişin devam etmesi gereken fiziksel taşımada değeri koruyun. Mantıksal geri yüklemede küme veya OID değişirse yeni geçmiş başlar. Otomatik birleştirme yapılmaz.

### Kullanım ve saklama

~~~powershell
$run = [guid]::NewGuid().ToString()
python monitor_cli.py --profile sales --capture --run-id $run
python monitor_cli.py --profile sales --history
~~~

POST /profiles/sales/runs aynı işi yapar. Tekrar denemelerinde Idempotency-Key başlığına aynı UUID'yi verin. Boş gövde yeterlidir. Anahtar verilmezse her çağrı yeni UUID üretir. GET /profiles/sales/runs en yeni 20 özeti getirir. Her iki işlem de mevcut profil iznini kullanır. Bu profili okuyabilen HTTP token'ı metadata kaydı da başlatabilir. Normal GET /profiles/sales ve benchmark geçmiş oluşturmaz. Metadata DSN yoksa sadece geçmiş uçları 503 döndürür.

[monitor_history.py](monitor_history.py) hedefin profil adını, küme sistem kimliğini, veritabanı OID'sini ve lineage UUID'sini birlikte kullanır. İki profil aynı veritabanına bağlansa da erişim sınırı korunur. Geçmiş okuma güncel kimliği tekrar doğruladığından hedef çevrimdışıyken eski kayıtlar API'den okunamaz. Host, port, parola ve DSN kayda girmez.

Kimlik ve analiz aynı salt okunur hedef oturumunda alınır. Oturum iade edildikten sonra ayrıştırma ve merkezi kayıt yapılır. Merkezi transaction içinde instances ve runs birlikte yazılır. Aynı hedef ve run_id tekrarında ilk kayıt kazanır. Yeniden örnekleme yapılabilir ancak ikinci satır oluşmaz. Yeniden teslimde created false ve ilk özet döner. Hedef okuması ile merkezi yazma arasında dağıtık transaction veya çevrimdışı kuyruk yoktur.

Kaydedilen JSONB anlık görüntüsü katalog, ilişkiler, sorgu parmak izleri, birikimli sayaçlar ve öneriler içerir. Ham SQL ve bağlantı ayarları eklenmez. Nesne isimleri hassas olabilir. Saklama süresi, arşivleme ve otomatik silme henüz uygulanmadı. İki kayıt arasındaki süre farkı tek başına güvenilir bir dönemsel ölçüm sağlamaz. Sonraki pakette reset, ilk 100'e giriş/çıkış ve eksik örnekler ayrıca ele alınacak.

Kontrol — aynı profil ve aynı run_id ile iki farklı veritabanına kayıt atıldığında iki ayrı satır oluşur. PRIMARY KEY (instance_id, run_id) hedef içinde tekrarı engeller.

~~~powershell
python -m pytest -q tests/test_monitor.py -k metadata
~~~

<a id="delta"></a>

## 4.1.2 | Dönemsel iş yükü

Yerel doğrulama — geçici PostgreSQL 16 ve Chrome ile 257 test geçti, 0 atlandı, 146,96 saniye. Starlette/httpx uyarısı sürüyor. Satır 3072/3322 (%92,47), dal 947/1096 (%86,41), birleşik %90,97. monitor_delta.py 45/45 satır ve 24/24 dal. test_workload_delta üç çağrıyı, ardından sıfır çağrıyı ve eski kayıt durumunu doğruladı. Sıfırlama ve yeniden başlatma durumları birim testinde sentetik sayaçlarla sınandı. 54 modül, 184 bağımlılık, döngü yok.

Ön koşul [merkezi geçmiş](#metadata). İki farklı run_id ile iki yeni kayıt oluşturun. Arada hedefte normal uygulama trafiği olmalı. Aynı run_id tekrar kullanılırsa yeni ölçüm yazılmaz.

~~~powershell
python monitor_cli.py --profile sales --capture
# Ölçmek istediğiniz dönem geçtikten sonra
python monitor_cli.py --profile sales --capture
python monitor_cli.py --profile sales --delta
~~~

HTTP karşılığı GET /profiles/sales/delta. Mevcut profil yetkisi gerekir. İstek hedef kimliğini yeniden doğrular. Yeni kayıt yazmadan, aynı instance için son iki JSONB kaydının yalnızca counters bölümünü okur. Mevcut metadata.sql değişmez. Önceki sürümden kalan verilerde rol düzeyi sayaçları olmadığı için eski özetlerden geriye dönük fark üretilmez.

[monitor.sample](monitor.py) seçilen ilk 100 üst düzey SELECT kaydının sayaçlarını rol birleşiminden önce tutar. Sunucu başlangıcı, pg_stat_statements_info sıfırlama zamanı, kayıt tahliye sayısı ve izleme rolü ölçümün iki yanında okunur. Hedef saati ölçüm sonunda alınır. [monitor_history.delta](monitor_history.py) zaman aralığını saniye cinsinden hesaplar. [monitor_delta.compare](monitor_delta.py) kayıtları (userid, queryid) ile eşler. Bunlar aynı hedefteki PostgreSQL rol OID'si ve sorgu kimliğidir. SQL metni eklenmez.

| Ölçü | Hesap |
|---|---|
| calls | Son çağrı sayısı − önceki çağrı sayısı |
| total_ms | Son toplam yürütme süresi − önceki toplam süre |
| mean_ms | total_ms / calls. Yeni çağrı yoksa null |
| calls_per_second | calls / interval_seconds. Gerçek geçen süre kullanılır |

Örnek — 10.000 çağrı ve 200.000 ms'den 12.000 çağrı ve 250.000 ms'ye çıkışta 2.000 yeni çağrı için ortalama 25 ms. Sonraki sayaç 300 ve 9.000 ms ise geçiş ölçülemez. 800 ve 24.000 ms'ye çıkışta yeni dönem 30 ms. observed ortalaması tüm karşılaştırılabilir süre farkları toplamının çağrı farkları toplamına bölünmesidir. Rol ortalamalarının basit ortalaması kullanılmaz.

| Durum | Yorum |
|---|---|
| no_history / baseline / missing_counters | Kayıt yok, tek kayıt var veya eski biçim |
| invalid_interval / empty_sample | Geçerli süre ya da gözlenebilir kayıt yok |
| reset_changed / restart_changed / dealloc_changed / observer_changed | Ölçüm bağlamı değişti. Tüm farklar belirsiz |
| epoch_unavailable / unstable_sample | Kaynak bilgisi okunamadı veya okuma sırasında değişti |
| limited_statistics / not_installed / unavailable | Yetki ya da eklenti sorunu |
| entered_sample / left_sample | Kayıt yalnızca bir tarafta göründü. Çağrı sayısı bilinmiyor |
| counter_decreased / inconsistent | Sayaç azaldı veya çağrı artmadan süre değişti |
| measured / idle | Ölçülen yeni çağrılar veya değişmediği gözlenen sayaçlar |
| complete / partial / no_overlap | Gözlenen anahtarların tamamı, bir kısmı veya hiçbiri karşılaştırılabildi |

Belirsiz satırlarda delta null olur. Hiç güvenilir satır yoksa observed null olur. complete yalnızca gözlenen örneğe ilişkindir. İlk 100 dışındaki trafik hakkında çıkarım yapılamaz. dealloc küme genelinde değişirse korumacı biçimde tüm aralık atlanır. Tek bir sorgunun sayacı kısmen sıfırlanıp eski değeri geçerse PostgreSQL 16 üzerinde bu iki örnekten kesin tespit edilemeyebilir. Bu yöntem sabit bir zamanlayıcı varsaymaz. Eksik bir planlı kayıt varsa son iki mevcut ölçüm arasındaki süre uzar, aradaki alt dönemler tahmin edilmez.

~~~powershell
python -m pytest -q tests/test_delta.py tests/test_monitor.py -k delta
~~~

Kontrol — aynı queryid için bir rolde 2 çağrı 40 ms, diğerinde 1 çağrı 10 ms ise ortalama 50/3 ms. Bu örneği test_top_and_roles içinde izleyin.

## 4.1.3–7 ve 4.1.9 sonuçları

[Kabul tablosu, sürüm karşılaştırması ve kalan riskler](RELEASE-v4.1.md). 4.1.0 bölümündeki eşitlik sınırlaması ilk uygulamayı anlatır. Son sürümde ad çözümleme ve koşul inceleme [query_scope.py](query_scope.py) içindedir.
