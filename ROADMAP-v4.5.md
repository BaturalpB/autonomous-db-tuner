# v4.5 · Model ve politika seçimi için hazırlık

[Genel kabul ölçütleri](ROADMAP-v5.0.md) · [v4.4 sınırları](RELEASE-v4.4.md) · [v4.3 öğrenme deneyleri](RELEASE-v4.3.md)

## v4.4.19 sonrası veri ayrımı

[Stabilizasyon](RELEASE-v4.4.19.md) sırasında açılan iki SQL manifestosu ve 4407, 4479, 441901, 441902 tohumları sonraki testlerde geliştirme kanıtı sayılır. 300 yeni kararda işlem anındaki arama sürümü ve bütçesi kaydedilmeli. Uygulanabilir önerilerle operatör inceleme ipuçları ayrı kalmalı. Plan sayısı ve seçim maliyeti toplam faydaya dahil edilmeden önce aynı protokol tüm yöntemlere uygulanmalı. Üçlü etkileşimlerin ağır bastığı ayrı bir iş yükü ekle. Eğitim ve testte soğuk ve sıcak analiz sürelerini birbirine karıştırma.

## İlk karar

v4.3'ün 16 ayrılmış kararında yazma oranının marjinal katkısı sıfırdı. v4.4'te ölçülen SQL aday doğruluğu veritabanı performansını tahmin etmiyor. İndeks adaylarını tanıma, aday maliyetini kestirme, bir eylem seçme ve eylemi uygulama dört ayrı karardır. Öğrenen yöntemler varsayılan olarak devre dışı kalır.

## Veriyi dondurma ve iş sırası

| Paket | Uygulama | Kabul |
|---|---|---|
| 4.5.0 | v4.2–4.4 kanıtlarını geliştirme seti olarak ayır. Şema, sorgu ailesi, normalleştirilmiş şablon ve zaman dilimi kimlikleriyle ayırma aracı yaz | Son sınamada geçmiş örnek veya aynı örneğin yalnız literal değişmiş hali bulunmaz |
| 4.5.1–2 | En az dört iş yükü ve üç zaman diliminde toplam en az 300 ayrı karar hazırla. Her hücre için 25 karar dengeli bir başlangıç verir | Eğitim, seçim ve nihai test ayrı. Tohum tekrarları karar sayısına eklenmez |
| 4.5.3–4 | Eğitim medyanı, PostgreSQL plan maliyeti, Ridge ve Random Forest için ortak değerlendirme | Tahmin MAE değeri medyandan en az %20 düşük, toplam R² pozitif. Maliyet puanı doğrudan milisaniye kabul edilmez |
| 4.5.5 | En pahalı ilk %20'yi sıralayarak gerçek toplam süre payını ölç | Plan maliyetine göre en az 2 yüzde puan kazanç ve eşleşmiş %95 aralığının alt ucu pozitif |
| 4.5.6–7 | Eylemsizlik, rastgele, sabit öncelik, seçici kural, UCB1 ve epsilon-greedy karşılaştırması | Aynı dondurulmuş kararlar, aynı adaylar ve bütçeler. Karşı olgusal eylem ölçümü eksikse tam pişmanlık raporlanmaz |
| 4.5.8–9 | Zaman ve şema bloklarına göre eşleştirilmiş belirsizlik hesabı, kayma ve geri çekilme testi | En iyi güvenli referansa karşı ödül farkının %95 alt sınırı pozitif, bütçe ihlali sıfır. Geçemezse politika deneysel kalır |

### Kimlik ve sızıntı kontrolleri

1. Karar kimliğini hedef soy kimliği, şema sürümü, şablon grubu, gözlem zamanı ve fiziksel aday ile bağla. Aynı karar farklı tohumlarda aynı kimliği taşısın.
2. Karar anında yalnız bir önceki pencereden ölçülebilecek bilgileri kullan. Gerçek indeks boyutu, yürütme sayaçları ve gelecek gecikmeler yalnız etiket üretiminde kullanılabilir.
3. Eğitim ve ayarlama verisiyle seçilen modeli, özellik listesini, v4.4 sınıf katsayılarını ve bütçe profilini son testten önce kilitle. Bilinmeyen sınıfta ham tahmine dön ve fiziksel bütçeyi denetle.
4. Uygun sorguların toplam süresini, örneklemdeki süreyi, çözümlenen süreyi ve aday bulunabilen süreyi ayrı raporla. Kapsam düşerek elde edilen görünür performans artışlarını ayır.
5. İlk iki deney dosyası için okuma sırası [planner_eval.py](planner_eval.py) içindeki `check_splits → ranking` ve [bandit_agent.py](bandit_agent.py) içindeki `MixedContext → choose_mixed`. v4.5 deneyine gerçek iş yükü eklenecekse izin ve anonimleştirme kapsamını ayrıca belirle.

## Sonuç · v4.5.9

[Ön kayıt](PROTOCOL-v4.5.md) ve [sonuç raporu](RELEASE-v4.5.md). Modelin dört ailede kabulü ve sıralama doğrulandı. UCB1 en yüksek ortalama ödüle ulaştı ancak aralık sıfırı içerdi. Her iki deney dosyası artık geçmiş veri. [v4.6 hazırlığı](ROADMAP-v4.6.md) onaylı işlem için öğrenmeyen yolu esas alır.
