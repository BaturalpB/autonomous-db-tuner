# v4.2 kabul planı

Karşılaştırma noktası GitHub v4.1.9 (3c42f02). Aşağıdaki yeni sayısal eşikler deneylerden önce seçilmiş yerel mühendislik hedefleridir. Üretim SLA'sı değildir. Bir ölçüm başarısızsa verisini sakla ve otomatik uygulamayı açma.

| Paket | Başarı koşulu |
|---|---|
| 4.2.0 | İki kümede dönüşümlü, hedef ve sürüm başına 600 izleme raporu. Sıfır hata, hedef başına P95 artışı en fazla %10. Eşleştirilmiş bootstrap aralığını da göster |
| 4.2.1 | İki trafik karışımı, dört istemci, en az dört çift tur. INSERT, değer değiştiren UPDATE, DELETE, commit dahil P95, TPS ve WAL farkı. Her yazma tek satıra dokunmalı |
| 4.2.2 | Ayrık tablolarda gerçek B-tree boyutlarıyla doğrula. Medyan mutlak yüzde hata ham HypoPG'den düşük olmalı. Fiziksel bütçe denetimi her durumda kalsın |
| 4.2.3 | Eğitim, seçim ve daha sonra ölçülen dış test şemaları ve SQL aileleri ayrık. En az iki dış şema, toplam en az 80 dış gözlem. Çalışma sayaçları model girdisi olamaz |
| 4.2.4 | En az iki model, seçim yalnız doğrulama MAE ile. Dış toplam R² pozitif ve MAE eğitim medyanından iyi. Şema bazında sonuçları sakla |
| 4.2.5 | Çağrı ağırlıklı ilk %20 sorgunun gerçek süre payını ve plan maliyeti referansını raporla. Canlı sıralamada eksik aralığı sıfıra dönüştürme |
| 4.2.6 | Eğitimden ayrı en az 60 karar, beş politika ve üç tohum. Ödül ve pişmanlık. Tohum tekrarlarını yeni karar sayma. Eylemsizlik ve sabit kuralı geçmeyen politikayı yükseltme |
| 4.2.7 | Salt okunur gölge rapor, profil yetkisi, eksik ölçümde çekimserlik. Yazma P95 artışı %10 üzerinde, bütçe aşımı veya kazanç yoksa onaya uygun sayma. Canlı DDL yok |
| 4.2.8 | En az beş dakika dört istemciyle sürekli yük. Boş bağlantı kesintilerinden sonra sıfır beklenmeyen hata, kapasite ve kapanış kontrolü |
| 4.2.9 | Temiz ortam, 0 başarısız ve atlanan test, satır ≥%93, dal ≥%90, döngü yok. Ham sonuçlar, sürüm notları ve doğrulanmış yerel paket |

## İlk deneye bağlı ek kontrol

İlk 96 test kararında iki bandit de eylemsizlikten kötü kaldı. Bu sonuç korunuyor. Ek deneyde farklı iki şema ve farklı sorgu ailelerinde önce HypoPG maliyet düşüşü en az %50 olan ve 5 MiB bütçeye uyan adaylar ayrılacak. Yalnız eğitimde en az 10 böyle gözlem ve pozitif ortalama ödül varsa indeks denemesi seçilecek. Diğer durumlarda eylemsizlik. Bu kuralın test ödülü hem eylemsizliği hem sabit önceliği geçmedikçe geliştirme adayı olarak önerilmeyecek. Hiçbir sonuç canlı eylem yetkisi sağlamaz.
