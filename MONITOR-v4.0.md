# v4.0.9 | Gerçek PostgreSQL hedeflerini gözlemleme

## Yerel sürüm kanıtı

Windows Python 3.11, v3.9.7 için kilit dosyasından kurulmuş ayrı ortam, pip check temiz. Git indeksinden ayrı kaynak kopyası, yeni yerel PostgreSQL 16 konteyneri, 2 CPU, 768 MiB, 20 bağlantı, Chrome. 213 test geçti, 0 atlandı, 134,64 saniye. Starlette/httpx kullanımdan kaldırma uyarısı sürüyor. Satır 2827/3064 (%92,27), dal 862/1002 (%86,03), birleşik %90,73. [52 modül, 179 bağımlılık, döngü yok](architecture-409.json).

[Ham ölçüm](monitor-409.json) ayrı bir konteynerde test_live tekrarıyla alındı. 2 profil, aynı sunucuda 2 farklı veritabanı, toplam havuz sınırı 2, kol başına 5 tur. Satışta 2 tablo, 1 sorgu grubu ve 10 çağrı, klinikte 1 tablo ve eklentisiz katalog var. Medyan rapor süresi satışta yeni bağlantıyla 38,664 ms, havuzla 17,014 ms. Klinikte sırasıyla 33,868 ve 13,423 ms. Bu küçük deneyde zaman farkı sorgu hızlanması anlamına gelmez. Uzak CI, uzun süreli yük ve ağ kesintisi sınanmadı.

## 4.0.0 · Hazırlık denetimi

v3.9.7'de `api.database` bağlantıyı istek sonunda kapatıyor. `services.example_plans` Q1'e, `services.recommendations` demo kataloğuna bağlı. `orchestrator` geçmişe yazabilir ve `workload_collector.collect` yerel snapshot saklar. Aynı sürece gerçek hedef DSN'si vermek yanlış hedefte DDL, demo varsayımı ve profillerin birbirinin ölçüm aralığını bozması risklerini getiriyor. Yeni süreç bu yolları çağırmıyor. Eski dashboard ve CLI laboratuvar için korunuyor.

Yeni akış — `monitor_cli.main` veya `monitor_api.report` → `monitor.inspect_target` → `MonitorPool.session` → `inventory` ve `sample` → oturum iadesi → `live_advisor.advise`. Sadece sabit katalog sorguları ve eklenti görünümü kullanılır. Toplanan SQL yürütülmez. İzleme işlemi hedefte geçmiş tablosu, indeks veya eklenti oluşturmaz. Sunucunun kendi istatistik ve günlükleri değişebilir.

## 4.0.1–2 · Oturum ve profil yönetimi

PowerShell örneği. Önceden TUNER_TARGET_SALES ve TUNER_TARGET_CLINIC değişkenlerine farklı izleme DSN'lerini, TUNER_MONITOR_TOKEN'a en az 32 karakterlik rastgele ASCII sırrını güvenilir bir gizli bilgi yöneticisinden yükleyin. Parola ve token'ı Git'e koymayın. Profil yöneticisi süreç ortamını okur. Değişiklikte süreci yeniden başlatın.

~~~powershell
$env:TUNER_PROFILES='{"sales":"TUNER_TARGET_SALES","clinic":"TUNER_TARGET_CLINIC"}'
$env:TUNER_POOL_SIZE='3'
python monitor_cli.py --profile sales
python monitor_cli.py --benchmark --rounds 5
python -m uvicorn monitor_api:app --host 127.0.0.1 --port 8040
~~~

Ayrı terminalde aynı token ile istek gönderin.

~~~powershell
$headers = @{Authorization="Bearer $env:TUNER_MONITOR_TOKEN"}
Invoke-RestMethod http://127.0.0.1:8040/profiles -Headers $headers
Invoke-RestMethod http://127.0.0.1:8040/profiles/sales -Headers $headers
~~~

1–64 profil tanımlanabilir. İsim küçük harfle başlar ve 40 karakteri geçmez. HTTP istemcisi DSN sağlayamaz. Tek token bütün profilleri okuyabilir. Farklı yetki gruplarını ayrı süreçlerde çalıştırın. Ağ üzerinden erişimde TLS ve erişim kontrolü kullanın. Çıktıdaki tablo, sütun ve tip adları hassas olabilir.

Örnek kapasite hesabı — 4 süreç × 8 HTTP isteği = 32. Havuz süreç başına tüm profillere toplam 3 bağlantı ayırır. Aynı sunucuya en fazla 4 × 3 = 12 oturum gider. max_connections=20 iken kalan 8'e ayrılmış PostgreSQL yuvaları, diğer uygulamalar ve yönetim sığmalıdır. Ek CLI ve replikalar ayrıca sayılır. Havuz doluysa 503 ve Retry-After döner. Kuyruk yoktur. Gerçek bütçeyi sunucudaki diğer istemciler üzerinden hesaplayın.

Boş oturumlar ayarlara göre eşleşir. Kapasite doluysa en eski boş oturum kapatılır. Kullanım öncesi canlılık sorgusu, sonrasında DISCARD ALL uygulanır. Hata alan oturum atılır. Sorgu başına 4 s, kilit için 500 ms sınır var. Bunlar uçtan uca ağ süresi garantisi vermez. HypoPG ve laboratuvar kilitleri bu havuza girmez. Dış transaction pooling katmanı kullanılıyorsa oturum temizliği ayrıca doğrulanmalıdır.

## 4.0.3–4 · Katalog ve ilişkiler

USAGE görülen kullanıcı şemalarındaki sıradan ve bölümlenmiş tablolar okunur. 500 üstünde eksik rapor üretmek yerine işlem durur. Tahmini satır sayısında −1 bilinmeyen değerdir. Sütun ve tip dizileri aynı sıradadır. B-tree indekslerinde geçerli, hazır ve koşulsuz anahtarlar sayılır. INCLUDE sütunları dışarıda kalır. İfade anahtarları null görünebilir. PK ve FK sırası korunur. Her iki ucu görünür FK'ler yönlüdür. validated=false geçmiş verinin tümü için garanti vermez. Tanımsız iş ilişkileri tahmin edilmez.

## 4.0.5–7 · İş yükü, parmak izi ve öneri

pg_stat_statements üzerinden geçerli veritabanında izleme rolü dışındaki en yüksek toplam süreli 100 üst düzey SELECT kaydı alınır. Metin sınırı 4096 karakterdir. SQL başında yorum, WITH veya uzun sorgular filtre dışında kalabilir. Sayaçlar birikimlidir. Reset ve kayıt tahliyesi sıralamayı etkiler. Ardışık raporları toplamayın. skipped sadece örnek içine girip ayrıştırılamayan veya reddedilen kayıtları sayar.

SQLGlot ile sabitler ve parametreler yer tutucuya çevrilir. Yorumlar atılır. PostgreSQL isim büyük/küçük harf davranışı dikkate alınır. SHA-256 özeti queryid ile birlikte gruplanır. Bu kimlik farklı sunucularda semantik eşitlik garantisi vermez. Rapor SQL metni içermez.

Basit ve açıkça şema belirtilmiş WHERE ve JOIN eşitlikleri için tek sütunlu adaylar üretilir. Alt sorgular, belirsiz sütunlar ve OR/NOT içindeki eşitlikler atlanır. FK kaynak dizisi bağımsız bir adaydır. Mevcut B-tree'nin sol ön eki eşleşirse aday elenir. Operatör sınıfı, seçicilik, yazma maliyeti ve depolama bu sezgisel elemede modellenmez.

Örnek — sales.child(y,x) → sales.parent(a,b) ilişkisinde (x) INCLUDE(flag) indeksi (y,x) ön ekini ve flag aramasını karşılamaz. WHERE flag=$1 toplam 180 ms ve başka bir sorgu 20 ms tüketirse flag için observed_ms=200 çıkar. Aynı sorgunun birden fazla adaya katkısı olabilir. Aday sürelerini toplayarak toplam tasarruf hesaplamayın. Kararı vermeden önce temsili bir kopyada planı, gerçek süreyi ve yazma etkisini ayrı ölçün.

## 4.0.8 · Yetki ve hata davranışı

Ayrı LOGIN rolüne CONNECT ve gereken şemalarda USAGE sağlayın. Uygulama tablolarına yazma veya okuma izni gerekmez. Başka rollerin sorgu istatistikleri için pg_read_all_stats geniş, küme çapında görünürlük verir. Yalnızca uygun yetkilendirmeyle verin. Eklentinin şemasına USAGE ve görünümüne erişim de gerekir. Kurulum ve yetkilendirme DBA sorumluluğundadır. Rol için default_transaction_read_only=on ek önlem olabilir. Her rapor REPEATABLE READ READ ONLY açar. Canlı istatistikler MVCC katalog anlık görüntüsü ile atomik değildir.

excess_privileges bazı yüksek rol, CREATE ve tablo yazma yetkilerini işaretler. Bu tam yetki denetimi değildir. limited_statistics başka rollerin istatistikleri kısıtlı olabilir demektir. not_installed eklenti yokluğunu, unavailable erişim veya yükleme sorununu belirtir. Boş workload tek başına boş sistem anlamına gelmez. 401 kimlik, 404 profil, 422 katalog sınırı, 503 kapasite veya hedef bağlantısı sorunudur.

## 4.0.9 · Tekrar ve kabul

Sadece geçici PostgreSQL 16 sunucusunda DATABASE_URL ve V34_TEST_DSN ayarlayın. Test yöneticisi rol ve veritabanı oluşturabilmeli, pg_read_all_stats verebilmeli ve eklentileri kurabilmelidir. Bu yetkiler izleme hesabına verilmez.

~~~powershell
python -m pytest tests/test_monitor.py -q -s
python -m coverage run -m pytest -q -rs --tb=short
python -m coverage json
python tools/import_graph.py
~~~

Benchmark sırayla havuzlu ve her istekte yeni bağlantılı bloklar çalıştırır. İki kolda aynı rapor ve aynı temizleme uygulanır. Her tur profil sırası tersine döner. Ölçüm bağlantı ve ayrıştırma dahil görev süresidir, HTTP ve executor kuyruğu hariçtir. İlk soğuk tur dahildir. Blok sırası sabit olduğundan önbellek ve sistem yükü yanlılığı mümkündür. Ayrı sunuculara ağ gecikmesi ve üretim TPS'si sınanmaz.

Kod okuma — test_session, test_live, test_no_stats_privilege. Alıştırma — (y,x) yerine (x,y) indeksi olsaydı hangi FK adayı kalırdı? Mevcut ön ek kuralı (y,x) adayını tutar. İki sütuna eşitlikle erişen gerçek planda (x,y) de işe yarayabileceğinden öneri gereksiz olabilir.
