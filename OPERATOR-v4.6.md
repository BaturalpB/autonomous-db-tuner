# v4.6.9 · Operatör kılavuzu

Bu iş akışı PostgreSQL 16 için tasarlandı. Yalnızca atılabilir laboratuvarda doğrulandı. Gerçek bir hedefte çalıştırma ayrıca yetki, bakım penceresi ve bağımsız kapasite ölçümü gerektirir. İzleme API'si bu komutları çağırmaz. Başlangıçta iki anahtar da kapalıdır.

## Güven sınırı

- Yönetici hedefte bir adet kalıcı, bölümlendirilmemiş ve miras ilişkisi bulunmayan tablo belirler. Tabloya sahip olan ayrı NOLOGIN rolüne tablo şemasında USAGE ve CREATE gerekir. Kurulum mevcut tablo sahipliğini değiştirmez. Bu role üyelik verilmemeli. Şema ve nesne yönetimi yalnızca güvenilir yöneticilerde kalmalı.
- Kanıt sorumlusu (witness) sorgunun tam çözümlendiğine, izleyici ve laboratuvar kanıtlarının kaynağına ve güncel ölçümlere kefildir. Operatör (reviewer) inceleme, onay, iptal, durdurma ve telafi talebini yürütür. Uygulayıcı (worker) yalnız izinli komutları çağırır. Her biri ayrı, ek rol üyeliği olmayan LOGIN kullanır. İzleyiciye yeni yetki verilmez.
- Veritabanı güvenlik işlevi çağıranın oturum kimliğini kontrol eder. Tablo sahibi işlevi çalıştırır. Genel EXECUTE erişimi geri alınır, arama yolu pg_catalog ve en sonda pg_temp ile sınırlıdır. [PostgreSQL güvenli işlev kurulumu](https://www.postgresql.org/docs/16/sql-createfunction.html#SQL-CREATEFUNCTION-SECURITY). Bu kurgu sunucu yöneticisinin dürüstlüğüne ve güvenilir kanıt sorumlusuna dayanır. İçerik özetleri kaynağın imzası değildir.
- Onay kayıtları ve DDL aynı hedef veritabanındadır. Merkezi metadata kesintisi bu işlemi yarıya bölmez. Fiziksel yedekten çoğaltılan kümelerde sistem ve veri tabanı kimliği kopyalanabilir. Kopyayı uygulama ağına bağlamadan önce izinleri devre dışı bırakıp soy kimliğini yenile ve yeniden kaydet. Doğru sunucuyu ayrı TLS kimliği ve bağlantı profiliyle doğrula.
- Tek kurulum tek hedef ve tek sıralı izinli anahtar listesi içindir. Küçük harfle başlayan ASCII adlar, bir ile dört farklı sütun, sıradan B-tree. Fonksiyon, kısmi koşul, INCLUDE, UNIQUE, serbest SQL ve eşzamanlı indeks oluşturma desteklenmez.

## Deneme ve kurulum

Kolay tekrar yolu [laboratuvar aracı](tools/lab46.py). LAB_A yalnızca geçici PG16 kümesi olmalı. HypoPG ve pg_stat_statements gerekli. Ayrı veritabanları ve roller kurulur, test sonunda kaldırılır. Olay tetikleyicileri yalnız sentetik doğrulamada kullanılır. TUNER46_LAB_FREE_BYTES geçici veri dizinindeki boş alan ölçümünün bayt değeridir. Laboratuvarda 256 MiB üst sınır uygulanır.

```powershell
python -m tools.lab46 ../new-lab46.json
python -m pytest -q tests/test_executor46.py tests/test_recovery46.py
```

Bağımsız kurulumda DBA bağlantı ayarı TUNER46_DBA_DSN yalnız kurulum oturumunda kullanılmalı. [install](tools/install46.py) bir defa çalışır, mevcut tuner46 nesnelerinin üzerine yazmaz. İzin dosyasının örnek biçimi aşağıdadır. Tablo, roller, profil, soy ve bütçeler gerçek kurulumda kontrol edilir. İzinli tablo ve izleyici aynı envanter kapsamına sahip olmalıdır.

```json
{
  "roles": {"owner":"idx_owner","witness":"idx_witness","reviewer":"idx_operator","worker":"idx_worker"},
  "candidate":{"schema":"sales","table":"events","columns":["id"],"method":"btree"},
  "profile":"sales",
  "lineage":"00000000-0000-0000-0000-000000000000",
  "limits":{"wal_per_write":65536.0,"wal_per_second":67108864.0,"write_p95_ms":100.0,
            "index_bytes":5242880,"min_tps":10.0}
}
```

```powershell
python -m tools.install46 permit.json
```

Çıktıdaki spec alanları başvuruda aynen kullanılır. Profil ve lineage izleyicinin değeriyle eşleşmeli. Sıfır UUID yalnız laboratuvar örneğidir. Yönetici izinleri ve beklenen hedefi inceledikten sonra yalnız doğrulanmış ortamda aşağıdaki komutla çalışmaya izin verebilir. Durdurulan ortamın tekrar açılması ayrıca inceleme gerektirir.

```sql
UPDATE tuner46.control SET enabled=true, stopped=false, generation=generation+1;
```

## Başvuru ve durum makinesi

Her komut kendi rolünün TUNER46_DSN ayarıyla ayrı süreçte çalışır. Bağlantı bilgilerini komut satırına, JSON dosyalarına veya loglara yazma. Uygulayıcıda TUNER46_ENABLED ortam değişkenini yalnız izinli işlem boyunca 1 yap. Her komutun döndürdüğü JSON içindeki state değerini kontrol et. Başarılı komut çıkışı bir durum sorgusunun da başarıyla tamamlandığı anlamına gelebilir.

Kanıt sorumlusu request.json için [packet](executor46.py) girdilerini sağlar. spec kurulum çıktısı, record [shadow_record](shadow_record.py) kaydı, proof [approval_lab.measure](approval_lab.py) sonucu, coverage ise kayıtla eşleşen sorgu kimliği → suggested sözlüğüdür. nonce başvuruya özgü, tekrar teslimde aynı kalır. ttl 1–900 saniyedir. Ön ölçümün 60 saniyelik tazelik sınırı daha erken dolabilir. Aynı dosyayı tekrar kullan, yeni nonce üretmek yeni başvuru oluşturur.

sample alanı [Sample](executor46.py) biçimindedir. UTC ölçüm zamanı measured_at, gerçek boş alan free_bytes, errors, waiting_locks ve [Window](decision_budget.py) yapısında window içerir. Ön ölçümde index_bytes sıfırdır. Son ölçümde yeni indeksin bağımsız ölçülen fiziksel boyutudur. Son dosyada doğrudan Sample bulunur. INSERT, UPDATE ve DELETE için counts ve tails dizileri bu sıradadır. Her birinde en az 20 işlem, aynı yük ve sayılar gereklidir. WAL, TPS ve P95 için doğrulanmış harici ölçüm kaynağı zorunludur. Üretime laboratuvar sentetik çalışma aracını bağlama.

| Rol | Komut | Kontrol |
|---|---|---|
| Kanıt | `python -m executor46 request request.json` | pending ve 64 karakterlik işlem kimliği |
| Operatör | `python -m executor46 inspect ID` | Hedef, sütun sırası, ölçüm, özet, bütçe, süre ve yeni indeks adı |
| Operatör | `python -m executor46 approve ID` veya `cancel ID` | Yalnız incelenen kimlik |
| Uygulayıcı | `python -m executor46 apply ID` | Önce uzlaşma, sonra applied veya ret |
| Kanıt | `python -m executor46 observe ID after.json` | verified, review veya manual |
| Operatör | `python -m executor46 undo ID` | undo_requested |
| Uygulayıcı | `python -m executor46 revert ID` | 60 saniye içinde yeniden kimlik kontrolü ve reverted |
| Uygulayıcı | `python -m executor46 reconcile ID` | Kopmadan sonra aynı kayıt ve fiziksel katalog |
| Operatör | `python -m executor46 stop` | Yeni DDL engellenir. Devam eden sorguyu zorla sonlandırma taahhüdü yok |

## Kopma ve telafi

- Onaylı kayıt kalırsa, fiziksel indeks bulunmadığını ve süreyi kontrol ettikten sonra aynı kimlikle tekrar teslim et. applied veya verified ise yeniden oluşturma. Ortak işlem, DDL ile kaydın birlikte kalıcılaşmasını sağlar.
- 60 saniyede gözlem gelmezse reconcile çağrısı review üretir. Bu çağrı dışarıdan tetiklenmelidir. Arka planda zamanlayıcı yok. review durumunda yeni işlem başlatma. Zarar halinde operatör undo talep eder. İşlem açıkça geri alınana kadar indeks kalıcıdır.
- manual durumunda otomatik silme yapılmaz. DBA pg_index, pg_class, pg_get_indexdef, sahip, OID, relfilenode, tablo ve işlem günlüğünü karşılaştırmalıdır. Bilinmeyen, değiştirilen veya geçersiz nesneyi elle sahiplenme. Kilit kalksa dahi belirsiz durumda yönetici incelemesi gerekir.
- Normal [CREATE INDEX](https://www.postgresql.org/docs/16/sql-createindex.html) işlem içinde uygulanır ve yazmayı engelleyebilir. [DROP INDEX](https://www.postgresql.org/docs/16/sql-dropindex.html) tabloya özel erişim gerektirir. NOWAIT mevcut çakışmada vazgeçer. Kilit alındıktan sonra gelen yazmaların beklemeyeceğini garanti etmez.
- Sürümden geri dönüş öncesi stop, olay ve iş envanteri, gerekiyorsa kontrollü telafi ve sahiplik uzlaşması yapılmalı. Salt okunur v4.5.9 koduna dönmek kalıcı indeksleri silmez. Kanıt ve günlükler korunsun. Toplu şema silme ya da CASCADE uygulanmaz.
