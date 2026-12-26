# Autonomous DB Tuner 3.8.7 teknik özeti

## Çalışma sınırı

PostgreSQL 16 üzerinde tek çağrıyla çalışan bir danışman ve deney ortamı. Kullanıcı doğrulamayı açtığında gerçek sorgu ve indeks maliyeti doğar. Deneme DDL işlemleri geri alınır. Geçmiş ve öğrenme kayıtları kalır. Sürekli çalışan, üretim değişikliklerini kendi başına dağıtan bir servis yoktur.

## Mimari ve veri akışı

~~~mermaid
flowchart TD
  UI[Panel / API / CLI] --> O[orchestrator.run_cycle]
  PG[pg_stat_statements] --> W[workload_collector]
  W --> O
  O --> A[SQLGlot ve EXPLAIN]
  A --> H[HypoPG ve bütçe seçimi]
  H --> B[Bandit önerisi]
  B --> D{Doğrula}
  D -->|Hayır| R[Rapor]
  D -->|Evet| V[verify_action ve rollback]
  V --> P[PostgreSQL pending]
  P --> S[SQLite geri bildirim]
  S --> K[PostgreSQL applied]
  K --> R
  S --> B
~~~

1. [Toplayıcı](workload_collector.py) iki sayaç örneği arasındaki süre farkını kullanır. İlk okuma başlangıç noktasıdır. [Orchestrator](orchestrator.py) uygun sorgu bulamazsa demo yüküne döner. Sonuçları yorumlarken source alanını kontrol edin.
2. [Analizör](analyzer.py) aday üretir. [Simülatör](simulator.py) HypoPG ile maliyeti hesaplar. [Bütçe seçimi](budget_optimizer.py) tekil kazançların toplamını eniyiler. Birleşik plan maliyeti ayrıca ölçülür. Bu adım alternatif kümeleri yeniden sıralamaz.
3. [Bandit](bandit_agent.py) bağlam başına aksiyon seçer. Ödül, iş yükü ağırlığı × (1 − sonra/önce) eksi depolama ve yazma cezalarıdır. Sonuç [−1, 1] aralığıyla sınırlıdır. ML süre tahmini ayrı bir analiz aracıdır.
4. [Geçmiş](history.py) önce pending kaydını yazar. SQLite aynı event_id için güncellemeyi tek kez uygular. PostgreSQL onayı kaybolursa yeniden oynatma güvenlidir. Geçersiz olaylar invalid olarak ayrılır. İki deponun farklı tarihlere döndürülmesi bu güvenceyi bozabilir.

## Deneyler ve kararlar

| Paket | Kanıt | Yorum |
|---|---|---|
| 3.8.0 | [Karmaşık sorgular](audit-v38.json) | Dört bağlantıda tüm temel indekslerle medyan TPS 52,95 → 62,75. Ajan performansı bu deneyden çıkarılamaz. |
| 3.8.1 | [Ajan karşılaştırması](agent-v381.json) | Altı ayrılmış kararda işlem yapmama 0,0050, UCB1 −0,0332 ortalama ödül aldı. |
| 3.8.2 | [Karışık yük](mixed-v382.json) | 6.400 işlemde okuma ağırlıklı medyan TPS 527 → 1.757. Dört turun birinde indeksli koşu daha yavaştı. |
| 3.8.3 | [Dış doğrulama](external-v383.json) | Üniversite şemasında 80 örnekte MAE 6,106 ms, R² −0,042. Yeni model seçiminden sonra bağımsız bir şema daha gerekli. |
| 3.8.4 | [Arama](config-v384.json) ve [ajan tekrarı](agent-v384.json) | Sekiz denemeli TPE medyan 249 ms arama ve 0,248 ms yavaşlama üretti. Üç deneme varsayılan kaldı. Yeni ajan sonuçlarının farklı ölçüm koşulları var. |
| 3.8.5 | [Testler](tests/test_v385.py) | CLI sınırları, hata sonrası geri alma ve iki hedefli mutasyon sınandı. |
| 3.8.6 | [Dayanıklılık](tests/test_v386.py) | Bağlantı kapanması, kilit zaman aşımı, HypoPG temizliği, tekrar teslim ve 50 küçük Knapsack problemi sınandı. |

Deney ayrıntıları ve komutları [geliştirme günlüğünde](ROADMAP-v3.8.md). JSON dosyaları önceki yerel ölçümlerdir. Yeniden ölçüm komutları bu dosyaları değiştirebilir. Ayrı bir kopyada çalışın.

## 3.9 için karar notları

**Depolama.** İlk refactoring adımında SQLite politikasını bir arayüz arkasına alın. Aynı PostgreSQL veritabanına taşımak atomik güncellemeyi kolaylaştırır. Ek WAL, bağlantı ve kilit yükü ile izleme ölçümlerine etkisi henüz ölçülmedi. İki tasarımı aynı yükte karşılaştırırken p95, TPS, WAL baytı ve kurtarma süresini kaydedin.

**İndeks etkileşimi.** Örnek A+B için tekil toplam 75, birleşik 43 puan. A+C için 65 ve 62 puan. A+C ölçülen çiftler arasında en iyi seçimdir. İlk prototipte Knapsack sonucundaki bir indeksi bütçeye uyan alternatiflerle değiştirin. Her kümeyi aynı yükte birleşik HypoPG maliyetiyle puanlayın. Küçük problemlerde tam aramayla karşılaştırın. Tek değişim küresel optimum garantilemez.

**Açık riskler.** Ağ bölünmesi, gerçek deadlock, uzun süreli bellek davranışı, ayrı yetkili roller ve bağımsız yedeklerden dönüş ayrıca sınanmalı.
