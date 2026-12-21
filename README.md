# DeepDive (masaüstü ajanı)

Claude, ekranı görür ve senin yerine fareyi/klavyeyi kullanır. Beyin: bilgisayardaki **Claude Code** (`claude -p`), senin claude.ai girişinle; API anahtarı gerekmez.

## Başlatma
- `baslat.bat` → pencere açılır. Görevi yaz, Enter.
- `baslat-kuru.bat` → Claude karar verir ama fare/klavye **hareket etmez**, sadece yazılır (deneme için).
- Komut satırı: `.venv\Scripts\python.exe claude_kopru.py --kuru "Not Defteri'ni aç"`

## Sesle kullanım
- **“Claude, …” de**: mikrofon sürekli dinler; cümle “Claude” ile başlıyorsa görev olarak alınır, sustuğunda kendisi gönderir. Çalışırken “Claude, dur” der durdurursun.
- **Ctrl+Shift+Space**: bir kez bas ve konuş; “Claude” demene gerek yok, susunca gider.
- **🎙** (yeşil = otomatik dinleme açık): tıklayınca otomatik dinlemeyi aç/kapat.
- **Konuşurken canlı yazı**: tepedeki hapta söylediklerin ~0,25 sn'de bir yazılır (Vosk, küçük Türkçe model). Bu ara yazıdır; asıl metin konuşma bitince Whisper'dan gelir.
- **Asıl yazıya çevirme ekran kartında** (Whisper `large-v3-turbo`, ONNX + DirectML, RX 5500 XT): bir cümle ≈ 2,2 sn. 0,3 sn susunca çeviri **erken** başlar; konuşmaya devam edersen atılır.
  Ekran kartı modeli yoksa işlemciye döner (≈ 10–12 sn). Zorlamak için: `set SKYDIVE_STT=cpu` / `dml`.
- **Çalışırken de dinler**: “dur”, “durdur”, “yeter”, “iptal” dersen ara yazıdan anında yakalanır ve durur (Claude demene gerek yok).
- **Belirsiz komutta sorar**: Claude emin değilse tepede soru çıkar; sesle (Claude demeden) ya da pencereye yazıp Enter ile cevaplarsın.
- Konuşma bitti saymak için sessizlik: 0,6 sn (`set SKYDIVE_SESSIZLIK=0.8` ile uzatılır).
- **Konuşurken önden gönderim**: konuşma başlar başlamaz ekran alınır; ilk kısa duraklamada (0,3 sn) ara yazı + ekran
  Claude'a gider, Claude Whisper bitmeden düşünüp ilk adımı planlar. Eylemler `kapi.flag` silinene, yani kesin metin
  gelene kadar bekletilir. Kesin metin aynıysa adım hemen yapılır; farklıysa ilk adım yapılmaz, Claude kesin komutla yeniden
  planlar; “Claude” denmemişse önden gönderilen atılır. Kapatmak için: `set SKYDIVE_ONDEN=0`.
- **Sesli onay**: sesli görevde riskli adım geri sayımla değil, açık “evet” ile yapılır (30 sn cevap yoksa iptal).
- **Sesli özet**: sesli görev bitince Claude'un son cümlesi Türkçe (Tolga) okunur. Kapatmak için `set SKYDIVE_SESLI_OZET=0`.

## Görünüm
- **DeepDive**: ekranın tepesinde, ortada küçük komut kutusu. 🎙'a tıkla (ya da Ctrl+Shift+Space): kutu kaybolur, tepede DeepDive logosu ve söylediklerin çıkar. ≡ günlüğü açar.
- Logo ve imleç: Claude turuncusunda, içinde kıvılcım olan ok imleç (`logo.py`, `deepdive.ico`). Animasyon yok; katman boştayken çizim yapmaz.
- Tepede hap: dinlerken canlı ses dalgası, düşünürken noktalar, iş yaparken ne yaptığı.
- Ekranda **Claude imleci**: tıklayacağı yere süzülür, tıklayınca dalga çıkar, yazarken yazdığı metin balonda harf harf görünür.
- Gerçek fare tıklama anında hedefe gidip hemen eski yerine döner. Katman ve pencere Claude'un ekran görüntüsüne girmez.

## Müdahale = durdur
Görev çalışırken **fareyi oynatır, tıklar ya da bir tuşa basarsan** Claude hemen durur ve kontrol sana geçer.
Claude'un kendi tıklamaları/tuşları sayılmaz (Windows "enjekte" bayrağıyla ayrılır). Durunca Claude'un basılı bıraktığı
tuş ve düğmeler (Ctrl, Shift, sol tık…) bırakılır, takılı kalmaz.

## Hız
- **Pikselsiz araçlar**: `uygulama_ac` (Başlat menüsündeki ada göre, Türkçe adlarla), `url_ac` (adres ya da Google araması),
  `ogeleri_listele` / `ogeye_tikla` (Windows UI Automation: düğme/menü/sekmeye adıyla tıklama). Not Defteri'ni açmak 7 tur yerine 2–3 tur.
- **Bağlam**: görev bitince Claude oturumu 90 sn açık kalır; o arada gelen “şimdi onu kaydet” gibi komut öncekini bilir
  (`SKYDIVE_BAGLAM_SN`). Hazırda 2 Claude süreci bekler (`SKYDIVE_HAVUZ`).
- **Makro**: yalnız koordinatsız adımlarla (uygulama_ac, url_ac, ogeye_tikla, yaz, tus) biten görev `makrolar.json`'a kaydedilir;
  aynı komut tekrar gelince Claude beklenmeden ~1–2 sn'de yerelde oynatılır. Bir öğe bulunamazsa makro silinir, görev Claude'a geçer.
  Kapatmak için `set SKYDIVE_MAKRO=0`; unutturmak için `makrolar.json`'dan satırı sil.
- Claude arka planda hazır bekler; görevle birlikte **o anki ekran görüntüsü** gider (konuşma biter bitmez, çeviriyle aynı anda alınır), Claude ayrıca istemek için tur harcamaz.
- **Refleks aracı** (`degisince_tikla`): Claude "şu bölgede bir şey belirince tıkla" diye önceden planlar; ekranı yerel döngü ~20 ms'de bir izler ve değişince model beklenmeden tıklar.
- Her görevden sonra günlükte `⏱ sessizlik · STT · ilk yanıt · ilk eylem · söz sonu→eylem` satırı çıkar; hepsi `kayitlar/olcum-canli.jsonl`'e de yazılır.
- Ölçüm araçları: `olcum.py` (ekran, refleks, model, ekran_eylem, stt, sonlanma, uctan). Kendi sesinle doğruluk testi: `kayit_al.py`, sonra `olcum.py stt kayitlar/test-ses dml cpu`.

## Kısayollar
| Tuş | İş |
|---|---|
| Ctrl+Space | Pencereyi aç/kapa |
| Esc Esc (hızlı) | Çalışan görevi durdur |
| Fareyi oynat / tıkla / tuşa bas | Çalışan görevi durdur (müdahale) |
| Esc (geri sayımda) | Riskli adımı iptal et |
| Fareyi sol üst köşeye at | Acil durdurma |

## Güvenlik
- Gönderme, silme, ödeme, form gönderme, ayar değiştirme öncesi 5 sn geri sayım çıkar; iptal edilmezse yapılır (sesli görevde açık “evet” gerekir).
- **Yerel koruma**: Claude onay istemeyi unutsa bile, tıklanacak öğenin adı “Gönder / Sil / Öde / Satın al / Yayınla…” ise
  (UI Automation ile okunur) son 30 sn'de onay alınmadıysa tıklama yapılmaz.
- Metin panodan değil, Unicode tuş olaylarıyla yazılır: Win+V geçmişine bir şey düşmez.
- Parola/kart/kimlik yazmaz, alım-satım ve para transferi yapmaz (sistem talimatında).
- Her adım `kayitlar/` içinde `.jsonl` olarak saklanır (ekran görüntüsü kaydedilmez).
- Varsayılan olarak ana ekranı (0,0 noktasını içeren monitör) görür; Claude `ekran_sec` ile başka monitöre geçebilir.

## Giriş
Bir kez terminalde: `claude auth login` (claude.ai hesabınla). Kullanım aboneliğinin limitinden düşer.

## Dosyalar
- `arayuz.py` – pencere, Ctrl+Space, çift Esc
- `claude_kopru.py` – görevi `claude -p` ile çalıştırır, adımları günlüğe yazar
- `masaustu_mcp.py` – Claude'a ekran/fare/klavye araçlarını veren MCP sunucusu
- `geri_sayim.py` – riskli adım geri sayımı
- `ses.py` – sürekli dinleme, sessizlik algılama, ara transkript (Vosk), Whisper (işlemci)
- `whisper_onnx.py` – Whisper'ı ekran kartında (DirectML) çalıştırır
- `mudahale.py` – kullanıcı müdahalesini algılar, takılı tuşları bırakır
- `refleks.py` – ekran değişince yerelde anında tıklama
- `uia.py` – uygulama/adres açma, pencere öğelerini adıyla bulma, riskli düğme denetimi
- `makro.py` – başarılı görevleri kaydedip Claude'suz oynatma
- `olcum.py`, `kayit_al.py` – gecikme ve doğruluk ölçümleri
- `katman.py` – tepe hapı ve Claude imleci
- `ajan.py` – ekran görüntüsü + fare/klavye uygulayıcı (ayrıca API ile tek başına da çalışır)
- `.venv` – Python 3.12 ortamı (`requirements.txt`)
