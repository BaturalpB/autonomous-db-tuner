# 3.9.0 | Modül bağımlılıkları ve ilk ayrıştırma

Başlangıç sürümü 2be0aa4 (v3.8.7). [Önce](architecture-before.json) ve [sonra](architecture-after.json) dosyaları bu aşamanın sabit ölçümleridir. Güncel grafiği proje kökünde `python tools/import_graph.py` ile üretin. [Mimari testler](tests/test_architecture.py) için `python -m pytest -q tests/test_architecture.py` çalıştırın.

## 1. Bağımlılığın yönü

Oklar import eden modülden kullanılan modüle gider. Kesikli çizgiler fonksiyon içi importları gösterir. Grafikler ilgili alt kümeyi gösterir.

~~~mermaid
flowchart LR
    api --> tuner_cli
    dataset_builder --> tuner_cli
    tuner_cli -.-> orchestrator
    orchestrator --> budget_optimizer
    budget_optimizer --> tuner_cli
    tuner_cli -.-> dba_assistant
    dba_assistant -.-> tuner_cli
~~~

Yalnızca dosyanın en üst seviyesindeki importlarda döngü yoktu. Fonksiyon içerikleri de tarandığında iki geri dönüş yolu aynı dört modüllü güçlü bağlı bileşeni oluşturuyordu. Bu bulgu doğrudan bir başlangıç hatası anlamına gelmez. CLI katmanındaki bir değişiklik bütçe seçimini ve veri seti üretimini gereksiz yere etkileyebiliyordu.

~~~mermaid
flowchart LR
    api --> analysis_service
    tuner_cli --> analysis_service
    api --> db_settings
    tuner_cli --> db_settings
    budget_optimizer --> db_settings
    dataset_builder --> db_settings
    dba_assistant -.-> db_settings
    tuner_cli -.-> orchestrator
    orchestrator --> budget_optimizer
    tuner_cli -.-> dba_assistant
    analysis_service --> complex_workload
    analysis_service --> history
    analysis_service --> schema_seed
~~~

[db_settings.py](db_settings.py) bağlantı önceliğini korur (DATABASE_URL, TUNER_DSN, yerel varsayılanlar). [analysis_service.py](analysis_service.py) ortak demo analizini yürütür. Eski tuner_cli.analyze ve tuner_cli.DSN adları erişilebilir. Mevcut args nesnesi ve modül yükleme sırasındaki ortam okuması daha sonraki aşamalarda ele alınacak.

## 2. Sonuç ve sınırlar

| Ölçüm | Önce | Sonra |
|---|---:|---:|
| Uygulama ve deney modülü | 33 | 35 |
| Benzersiz yönlü import ilişkisi | 137 | 143 |
| Döngü içeren güçlü bağlı bileşen | 1 | 0 |
| CLI kullanan modül | 4 | 0 |
| API kullanan modül | 0 | 0 |

[Tarayıcı](tools/import_graph.py) Python AST üzerinde proje içi statik importları sayar. Aynı modül çifti bir kez sayılır. Testler, araçlar ve gizli dizinler hariçtir. Koşullu importlar her çalıştırmada yürütülmeyebilir. Dinamik importlar, paket başlatmanın örtük etkileri, SQL ve dosya üzerinden bağımlılıklar dahil değildir. Bu sayılar çalışma süresi veya modül içi sorumluluk uyumu ölçümü değildir.

En çok kullanılan modüller simulator (15), schema_seed (14) ve history (11). En çok doğrudan bağımlılık API (25) ve CLI (18) tarafında. schema_seed hem demo DDL hem sorgu kataloğu sağlıyor. Bu nedenle katalog ayrımı fiziksel paket taşımasından önce değerlendirilecek.

## 3. Sonraki aşamalar

| Paket | Çıktı ve kabul ölçütü |
|---|---|
| 3.9.1 | Demo sorgu kataloğunu veri üretiminden ayır. İlk paketi taşı, eski importları ve CLI girişini koru. Paket başlatıcılarının döngü üretmediğini test et. |
| 3.9.2 | Ortam ayarlarını tek yükleyiciye taşı. Öncelik, eksik değer ve gizli bilgi maskeleme testlerini ekle. |
| 3.9.3 | Analiz seçeneklerini tipli nesneye dönüştür. CLI ve API aynı giriş için aynı seçenekleri üretmeli. |
| 3.9.4 | Geçmiş ve politika depolarını arayüz arkasına al. Aynı olayın tekrarında tek güncelleme garantisini koru. |
| 3.9.5 | İş akışlarını servis katmanına taşı. HTTP ve CLI çıktıları için sözleşme testleri ekle. |
| 3.9.6 | Hata ve günlük politikasını birleştir. Özgün hata nedenini koru, bağlantı bilgilerini gizle. |
| 3.9.7 | Temiz kaynak ve bağımlılıklardan kurulum, tam regresyon, yeni grafik ve sürüm paketi. |

Kod okuma noktası — budget_optimizer içindeki DSN importunu izle. Yalnızca komut satırı girişinde kullanılan bu ayarı fonksiyon içine taşımak hangi yükleme yan etkisini erteler?

Doğrulama — PostgreSQL ve Chrome ile 169 test geçti, 0 atlandı, 129,61 sn. Starlette/httpx uyarısı sürüyor. Ayrı süreçte API yüklenirken CLI yüklenmediği ve iki girişin aynı analiz fonksiyonunu kullandığı kontrol edildi.

## 3.9.1 | Sorgu kataloğu ve demo kurulumu

[Ölçüm](architecture-391.json) 42 modül, 155 statik ilişki, 0 döngü. 3.9.0 sonrasında 35 modül ve 143 ilişki vardı. Paket başlatıcıları da sayılır. İlişki sayısındaki artışın çalışma süresine etkisi ölçülmedi.

| Sorumluluk | Yeni konum | Korunan erişim |
|---|---|---|
| Temel sorgular ve beş tekrarlı oynatma | [workloads/basic.py](workloads/basic.py) | schema_seed.WORKLOAD ve run_workload |
| Karmaşık sorgular | [workloads/complex.py](workloads/complex.py) | complex_workload.WORKLOAD |
| Birleşik katalog | [workloads/catalog.py](workloads/catalog.py) | root_cause.QUERIES |
| Şema ve başlangıç SQL’i | [demo/schema.py](demo/schema.py) | schema_seed.DDL |
| Tekrarlanabilir veri hazırlama | [demo/seed.py](demo/seed.py) | schema_seed.seed |

~~~mermaid
flowchart LR
    bandit_agent --> workloads.catalog
    orchestrator --> workloads.catalog
    workloads.catalog --> workloads.basic
    workloads.catalog --> workloads.complex
    analysis_service --> workloads.basic
    analysis_service --> demo.seed
    demo.seed --> demo.schema
    complex_workload --> workloads.complex
    complex_workload --> demo.seed
~~~

[Uyumluluk modülü](schema_seed.py) korunuyor. Uygulama içindeki doğrudan kullanıcı sayısı 14'ten 0'a indi. demo.seed kullanan 9 modülden biri bu uyumluluk katmanıdır. root_cause kullanıcıları 7'den 4'e, complex_workload kullanıcıları 5'ten 2'ye indi. SQL şablonları hâlâ e-ticaret şemasına özgüdür. Sadece sorgu okumak artık şema kurulum kodunu yüklemiyor.

Başlangıç paketleri boş tutuldu. Katalog etiket çakışmasını başlangıçta reddeder. v3.8.7 ile on sorgu ve DDL sabitleri eşleşti. Ayrı Python sürecinde katalog yüklenirken demo, psycopg, root_cause ve complex_workload yüklenmedi. CLI yardım komutu çalıştı. [Mimari testler](tests/test_architecture.py) eski erişimleri, sorgu sırasını ve paket sınırlarını kontrol eder.

3.9.2 için karar — sunucu başına ayrı, değişmez bir DatabaseSettings nesnesi ve bu nesneyi alan bağlantı fabrikası değerlendirilecek. Süreç ortamını değiştirmeden iki hedefi aynı anda sınamak ve parolayı nesne gösteriminden uzak tutmak kabul ölçütleridir.

3.9.1 tam regresyon sonucu — PostgreSQL ve Chrome ile 172 test geçti, 0 atlandı, 148,26 sn. Starlette/httpx uyarısı devam ediyor.

## 3.9.2 | Bağlantı profilleri

[DatabaseSettings](db_settings.py) değişmez bir profil ve bağlantı fabrikasıdır. DSN tek alan olarak tutulur. Böylece libpq bağlantı dizeleri, URI biçimi ve SSL seçenekleri korunur. CLI, API, asistanlar, bütçe ve veri seti araçları aynı bağlantı seçeneklerini kullanır. Varsayılan zaman aşımı 5 saniye, izin verilen aralık 1–300 saniyedir. Havuz kullanılmaz. Her çağrıda yeni bağlantı açılır.

~~~python
import os
from db_settings import DatabaseSettings

profiles = {name: DatabaseSettings(os.environ[name], timeout=10)
            for name in ("DEV_DSN", "REPORTING_DSN")}
with profiles["REPORTING_DSN"].connect() as db:
    print(db.execute("SELECT current_database()").fetchone()[0])
~~~

Varsayılan profil import sırasında eski DSN adını korumak için oluşturulur. Ortam değişkenleri aynı adlı dosya değerlerini ezer. Birleşik yapılandırmada DATABASE_URL, ardından TUNER_DSN, sonra yerel varsayılanlar seçilir. Parolasız DSN geçerlidir, libpq ayrı kimlik doğrulama kaynakları kullanabilir. from_env(mapping) açıkça env_file verilmedikçe dosya okumaz. dotenv_values süreç ortamını değiştirmez. API içinde connect(profile), CLI içinde main(argv, settings=profile) kullanılabilir. Asistanın iki tanı yolu da seçilen profili kullanır.

DSN nesne gösteriminde yer almaz. Profilin dsn alanı ve dataclasses.asdict çıktısı yine hassastır. Bağlantı hatası sürücü metnini kullanıcıya taşımaz. Geçici veritabanı oluşturan ölçüm betikleri yerel bağlantılarını korur. HTTP üzerinden serbest bağlantı adresi kabul edilmez. Panelde profil seçimi, SQLite politika ve geçmiş örneklerinin hedef başına ayrılması ayrıca ele alınmalı.

[Profil testleri](tests/test_db_settings.py) aynı sunucuda iki farklı veritabanını eşzamanlı sorgular. Hedeflerin birden fazla fiziksel sunucuda çalışması ayrıca doğrulanmalı.

Katalog kararı — sabit deney şablonlarını Git içinde sürümle. Kullanıcı tarafından çalışma sırasında eklenen sorgular için PostgreSQL metadata tablosu, revizyon geçmişi ve yetki denetimini v4 tasarımında değerlendir. Bu adımda katalog depolaması değişmedi.

3.9.2 doğrulama — ilk tam koşuda test_cycle_uses_catalog gerçek kaynak yerine demo gördü. Kod değişmeden hedefli 12 test ve ikinci tam koşuda 183 test geçti (137,35 sn, 1 Starlette uyarısı). Kök neden açık. Mimari grafikte döngü yok. Takip için source ve baseline değerlerini inceleyin.

## 3.9.3 | Veri sözleşmeleri

[domain.py](domain.py) içindeki AnalysisOptions ve CycleOptions yalnızca doğrulanmış değerleri kabul eder. Örneğin Python'da True bir int gibi kullanılabilse de bir bayt bütçesi olarak reddedilir. Bütçe 0–2⁴⁰ bayt, arama 1–15 deneme. Girişler değişmez. CLI bayrakları ve HTTP parametreleri önce kendi adaptörlerinde ayrıştırılır. Servis içinde aynı tipler kullanılır. API'de model varsa tahmin otomatik, CLI'da --predict ile açıktır. CLI doğrulaması varsayılan kapalı, /orchestrate/run doğrulaması varsayılan açıktır.

## 3.9.4 | Geri bildirimin kalıcılığı

[repositories.py](repositories.py) iki sözleşme tanımlar. PostgresEvents geçmişe ekleme, bekleyenleri okuma, onay ve karantina işlemlerini uygular. BanditAgent, PolicyRepository sözleşmesini yapısal olarak karşılar. Yeni bir depolama motoru eklenmedi. Raporlama sorguları hâlâ history modülünü kullanır.

~~~mermaid
sequenceDiagram
    participant O as Orchestrator
    participant H as PostgresEvents
    participant B as BanditAgent / SQLite
    O->>H: append(event_id, pending)
    H-->>O: history_id
    O->>B: feedback(event_id)
    B-->>O: tekil güncelleme veya daha önce işlendi
    O->>H: acknowledge(history_id, event_id)
    Note over O,H: Onay kesilirse sonraki doğrulamada aynı kimlik kullanılır
~~~

Varsayılan bağlantılar autocommit ile açılır. Dışarıdan açık transaction bağlanırsa iç kapsam yalnızca savepoint olabilir. PostgreSQL ve SQLite için dağıtık atomiklik garantisi yoktur. İki dosya deposunun bağımsız geri yüklenmesi olay kimliği korumasını etkileyebilir. Testte ilk onay kasıtlı düşürülür, ikinci teslimden sonra öğrenme sayacı 1 kalır.

## 3.9.5 | Servis ve adaptör sınırı

[services.py](services.py) tek döngü girişini, PostgreSQL danışma kilidini, maliyet tabanlı öneri hazırlığını, geçmişten başlangıcı ve örnek plan karşılaştırmasını toplar. [analysis_service.py](analysis_service.py) demo analizini yürütür. API HTTP kodlarını, CLI çıkış kodlarını ve tablo biçimini yönetir. Model ve veri erişimi için gereken tüm adaptörler tek seferde taşınmadı. API'nin doğrudan bağımlılık sayısı 24, CLI'ın 17. [Son grafik](architecture-397.json) 47 modül ve 169 yönlü ilişki gösteriyor. Statik döngü yok.

## 3.9.6 | Hata yönetimi ve kapasite

[diagnostics.py](diagnostics.py) uygulama hata günlüklerinde yalnızca işlem adı ve sabit kategori kullanır. cycle sonuçlarındaki error ve replay_error alanları artık ham sürücü metni yerine kategori taşır. Örneğin PostgreSQL kilit zaman aşımı lock_timeout, SQLite yazma hatası policy_store_error üretir. API'de saklama hatası 503, ortak analiz kilidi çakışması 409 döndürür. Loglama değişikliği tüm üçüncü taraf loglarını, SQL geçmişini veya başarılı API yanıtlarını maskelemez.

[admission.py](admission.py) süreç başına statik dosyalar dışındaki 8 HTTP isteğine izin verir. Fazla istek 503 ve Retry-After 1 alır. İstemci bekleyip güvenle tekrarlanabilir çağrılar için yeniden deneyebilir. Zaman aşımına uğrayan yazmayı körlemesine yeniden göndermeyin. Bu sayı yük testi sonucu değildir. Tek worker ve tek sekiz bağlantılı benchmark ile diğer yedi tek bağlantılı istek yaklaşık 15 bağlantı kullanabilir. CLI, diğer süreçler ve yönetim oturumları ayrıca sayılır. Havuz devreye alınmadan önce oturum kilitlerinin, HypoPG durumunun ve SET seçeneklerinin temizlenmesi sınanmalı.

## 3.9.7 | Tekrar doğrulama ve kod okuma

README kurulumundan sonra test veritabanı bağlantıları ve tarayıcı hazırken çalıştırın.

~~~sh
python -m pip check
python -m pytest -q tests/test_v39.py tests/test_architecture.py
python -m coverage run -m pytest -q -rs
python -m coverage json -o coverage.json
python tools/import_graph.py
~~~

Önerilen okuma sırası [test_adapter_equivalence](tests/test_v39.py), [run_cycle](orchestrator.py), [PostgresEvents](repositories.py), [BanditAgent.feedback](bandit_agent.py), [test_lost_ack_retry](tests/test_v39.py). Kontrol sorusu — SQLite commit başarılıyken PostgreSQL onayı neden ertelenebilir? Olay kimliği her yeniden teslimde sabit kaldığı ve SQLite tekillik kaydı ödülle aynı transaction içinde yazıldığı için.

Yerel sürüm kanıtı — kilitli Windows Python 3.11 bağımlılıkları, ayrı kaynak kopyası, yerel imajdan yeni PostgreSQL konteyneri (2 CPU, 768 MiB, 20 bağlantı), Chrome. 199 test geçti, 0 atlandı, Starlette/httpx için 1 uyarı. 138,26 saniye. Satır 2518/2741 (%91,86), dal 747/876 (%85,27), birleşik %90,27. Önceki katalog testinin geçici hatası bu ortamda görülmedi. Uzak CI ve üretim yük testi yapılmadı.
