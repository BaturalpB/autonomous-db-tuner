# v4.3.0 · Geçmiş hedeflerin denetimi

## Hangi planı doğrulayabildik?

Erişilebilen Git geçmişi 408b56c (v1.0), b32a6ee (v2.0), 772c655 (v2.2), b602551 (v3.1), 73227c1 (v3.3), 2be0aa4 (v3.8.7), dd318dc (v3.9.7), b045e2f (v4.0.9), 3c42f02 (v4.1.9) ve 8f17877 (v4.2.9) üzerinden incelendi. İlk konuşmadaki 16 maddenin özgün metni ve katsayıları depoda bulunamadı. Bu nedenle **16 satırın tamamının özgün sıra ve başlık kaynağı eksik**. Aşağıdaki eşleme mevcut kod ve deneylerden yeniden kurulmuştur. Sayılar denetim satırıdır. Buradan ilk plan için bir bitiş yüzdesi çıkarılamaz.

Testler güncel ağaçtadır. Deney sütununda sürümü belirtilen eski deneyler tarihsel kanıttır. Her eski etiketi yeniden çalıştırmadık. “Sınırlı” ifadesi ürünün kapsamadığı bir koşulu, “deneysel” ise varsayılan yola yükseltilmemiş bir yöntemi gösterir.

| No | Hedef | Kaynak | Test | Deney veya kontrol | Açık risk | Durum |
|---:|---|---|---|---|---|---|
|1|Yeniden üretilebilir veri|[demo/seed.py](demo/seed.py)|[v36](tests/test_v36.py)|Tekrar kurulum ve tam veriye yükseltme|Sentetik dağılım|Demo doğrulandı|
|2|İş yükü toplama|[workload_collector.py](workload_collector.py), [monitor_delta.py](monitor_delta.py)|[delta](tests/test_delta.py)|Sayaç sıfırlama ve örneklem değişimi|İlk 100 dışı süreler|Sınırlı|
|3|SQL çözümü ve fiziksel aday|[query_scope.py](query_scope.py), [live_advisor.py](live_advisor.py)|[v410](tests/test_v410.py)|[Önceki etiketler](labels-419.json)|Karma ifadeler ve şema belirsizliği|Sınırlı, 4.4|
|4|Sanal indeks maliyeti|[simulator.py](simulator.py)|[v34](tests/test_v34.py)|[HypoPG karşılaştırması](evidence43/proof.json)|Plan maliyeti ile milisaniye farklı birimler|Laboratuvar|
|5|Gerçek doğrulama ve geri alma|[index_lab.py](index_lab.py), [approval_lab.py](approval_lab.py)|[Lab](tests/test_lab43.py)|Çift teslim, kesinti ve katalog kontrolü|Kalıcı değişiklik sonrası telafi|Prototip, 4.6|
|6|Bütçeli portföy|[budget_optimizer.py](budget_optimizer.py), [portfolio.py](portfolio.py)|[v418](tests/test_v418.py)|[Birleşik maliyet](release-419.json)|Yaklaşık seçim ve indeks etkileşimi|Sınırlı, 4.4|
|7|Yazma, depolama ve WAL|[decision_budget.py](decision_budget.py)|[Sınırlar](tests/test_decisions43.py)|[Karma yük](evidence43/mixed.json)|Küme genelindeki WAL ve dar veri dağılımı|Laboratuvar|
|8|Gecikme modeli|[ml_predictor.py](ml_predictor.py), [planner_eval.py](planner_eval.py)|[Ayrım kontrolü](tests/test_evidence43.py)|[Beş aile](evidence43/families.json)|Aynı şema içinde kalibrasyon|Deneysel, 4.5|
|9|Anomali ve kök neden|[anomaly.py](anomaly.py), [root_cause.py](root_cause.py)|[v22](tests/test_v22.py), [v35](tests/test_v35.py)|Aykırı örnek ve iyileşen olayın raporu|Üretimde yanlış alarm oranı ölçülmedi|Sınırlı|
|10|Sorgu dönüşümü|[rewrite_advisor.py](rewrite_advisor.py)|[v34b](tests/test_v34b.py)|Sıralama, tekrarlar ve NULL|Genel anlamsal eşdeğerlik kanıtı yok|Demo|
|11|Yapılandırma seçimi|[config_tuner.py](config_tuner.py)|[Yapılandırma](tests/test_config_eval.py)|[Ayrı seçim ve doğrulama](config-v384.json)|Çok denemede iyimser minimum|Deneysel|
|12|Geri bildirim ve politika|[bandit_agent.py](bandit_agent.py)|[v35](tests/test_v35.py), [Bağlam](tests/test_decisions43.py)|[Özellik çıkarma](evidence43/mixed.json)|Sınırlı karar ve eylem sayısı|Deneysel, 4.5|
|13|Döngü ve olay teslimi|[orchestrator.py](orchestrator.py), [repositories.py](repositories.py)|[v34](tests/test_v34.py)|SQLite kesintisi ve aynı olayın tekrar teslimi|İki deponun farklı tarihlere geri dönmesi|Demo doğrulandı|
|14|API, CLI, panel ve açıklama|[api.py](api.py), [tuner_cli.py](tuner_cli.py), [dba_assistant.py](dba_assistant.py)|[v37](tests/test_v37.py)|Chrome üzerinden danışman ve yeniden kontrol|İzleyici ve demo yüzeyleri farklı|Kısmi, 4.8|
|15|Hedef yalıtımı ve geçmiş|[monitor_pool.py](monitor_pool.py), [monitor_history.py](monitor_history.py)|[İzleme](tests/test_monitor.py)|Yetkili profil, eşzamanlı kayıt, saklama süresi|Yedekten kopyada soy kimliği yönetimi|PostgreSQL 16|
|16|Performans, dayanıklılık ve teslim|[reliability42](tools/reliability42.py), [endurance43](tools/endurance43.py)|[Denetleyici](tests/test_reliability42.py), [olaylar](tests/test_lab43.py)|[Karşılaştırma](evidence43/comparison.json) ve [uzun yük](evidence43/soak.json)|8 ve 24 saat, yeniden başlatma, pilot|Kademeli, 4.7–5.0|

## Üç farklı veri akışı

1. **Demo**. Orkestratör PostgreSQL olayını önce kalıcılaştırır. SQLite olay kimliğini ve kol ortalamasını aynı yerel işlemde yazar. PostgreSQL onayı en son gelir. Bu sırada çökme olursa bekleyen olay tekrar okunabilir. Benzersiz kimlik ikinci öğrenmeyi engeller. İki bağımsız yedeği uyumsuz tarihlere döndürmek bu varsayımı bozar.
2. **İzleme**. Her profil havuzdan kendi ayarına bağlı oturum alır. Katalog ve sayaç okuması salt okunur işlem içindedir. Ayrı metadata hedefi yalnız açık kayıt talebinde özet, izinli alanlar ve aday bağlantılarını alır. Son iki kayıttan üretilen gölge görünüm aynı hedef, soy, şema, sürüm ve karşılaştırılabilir dönem ister. HTTP veya izleme CLI yolunda laboratuvar yetkisi yoktur.
3. **Araştırma**. Karma yük deneyinin `mixed_events` satırları eski `arms` ve `policy_events` tablolarına eklenmez. Bağlam sürümü, ağırlıklar, bütçeler ve çıkarılan özellik anahtarın parçasıdır. Her deney için geçici SQLite dosyası açılır. Laboratuvar onayı yalnız ayrı kopyadaki `tuner_guard` şemasında yaşar. Deney bittiğinde o veritabanı kaldırılır. Kalıcı operasyon günlüğü v4.6 işidir.

## Mimari kontrol

[Önce](evidence42/architecture.json) ve [sonra](evidence43/architecture.json) için aynı [AST tarayıcısı](tools/import_graph.py) kullanıldı. `python tools/import_graph.py` üst düzey ve işlev içi statik içe aktarımları tarar. Testleri, araçları ve dinamik yüklemeleri kapsamaz. [Mimari testi](tests/test_architecture.py) döngü ve ters giriş noktası bağımlılıklarını denetler. `shadow` ölçüm sözleşmesini paylaşır. Laboratuvarın `index_lab` üzerinden izleyici yardımcılarına erişimi tek yöndedir.

En kritik işletim sınırı, okuma rolüne DDL yetkisi vermeden doğrulama yapabilmektir. Kopya parmak izi yalnız izleyicinin gördüğü tablo, sütun sırası, tür, birincil anahtar, desteklenen B-tree anahtarları ve ilişkileri kapsar. Satır içeriği, tüm özel indeks nitelikleri ve izinler için eşdeğerlik kanıtı sunmaz. Kopya kaynağının güvenilirliğini operatör sağlamalıdır.
