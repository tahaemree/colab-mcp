# Colab MCP 2.2.0 Türkçe rehber

### Tarayıcı olmadan gece işi

Windows’ta [Google Colab CLI](https://github.com/googlecolab/google-colab-cli) WSL Ubuntu-24.04 içinde kurulu olmalı. PowerShell’de aşağıdaki ilk komutla giriş yap. İkinci komutta `gece` yerine mevcut, boş CLI oturumunun adını yaz. Drive zaten bağlıysa ikinci komutu atla.

```powershell
wsl.exe -d Ubuntu-24.04 --exec colab sessions
wsl.exe -d Ubuntu-24.04 --exec colab drivemount -s gece
```

Önce küçük bir deneme yap. MCP’ye `run_overnight(cmd='sleep 60 && echo ok > "$COLAB_JOB_DIR/result.txt"', job_id="deneme-01", cli_session="gece")` çağrısını yaptır. `last_report.status` alanında `running` görmeden bilgisayarı kapatma. Sonra `overnight_status(job_id="deneme-01", cli_session="gece")` ile kontrol et. Oturum kapanmışsa Drive’da `ColabJobs/deneme-01/` klasörüne bak.

Bu seçenek tarayıcıdaki işi taşımaz. Girdiler seçtiğin makinede bulunmalı. Komut geçmişe kaydedilebilir, parola yazma. Google makineyi geri alabilir. Uzun işlerde ara sonuçları Drive’a kaydet. Zaman aşımında tekrar başlatmadan önce çıktıyı kontrol et. Eski bir `running` kaydı işin sürdüğünü kanıtlamaz.

[33 araç ve örnekler](TOOLS.md) · [Sürüm notları](CHANGELOG.md) · [English](README.md)

MCP istemcisi sunucuyu bilgisayarında başlatır. Sunucu her defter için tarayıcıya ayrı bir yerel WebSocket bağlantısı açar. Kabuk komutları Colab makinesinde çalışır. Bağlantıdan önce yedi temel hücre aracı da listelenir.

## Kurulum

Git ve [uv](https://docs.astral.sh/uv/) kurulu olmalı. Kullandığın istemcinin komutunu çalıştırıp istemciyi yeniden başlat.

**Claude Code**

```sh
uvx --from git+https://github.com/tahaemree/colab-mcp.git@v2.2.0 colab-mcp install claude
claude mcp get colab-mcp
```

**Codex**

```sh
uvx --from git+https://github.com/tahaemree/colab-mcp.git@v2.2.0 colab-mcp install codex
codex mcp get colab-mcp
```

**Cursor** için `~/.cursor/mcp.json`, **Gemini CLI** için `~/.gemini/settings.json` dosyasındaki `mcpServers` bölümüne şu kaydı ekle. Var olan Colab kaydını değiştirirken diğer ayarları koru.

```json
{
  "mcpServers": {
    "colab-mcp": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/tahaemree/colab-mcp.git@v2.2.0", "colab-mcp"]
    }
  }
}
```

## İlk bağlantı

1. “Colab’a bağlanmak için `open_colab_browser_connection` aracını çağır” yaz. `notebook` verilmezse geçici defter açılır. Drive dosya kimliği veya Colab üzerinden açılan GitHub ve Drive bağlantıları da kabul edilir.
2. Açılan sekmede bağlantıyı onayla. Chrome için `browser="chrome"` seçebilirsin. Bağlantıyı kendin açmak için `url_only=true` kullan. Adres erişim anahtarı içerdiği için paylaşma.
3. “`colab_status` ile bağlantıyı, ardından `get_cells` ile defteri kontrol et” yaz. `probe_runtime=true` donanımı sorgular ve çalışma ortamını başlatabilir. Uzun işler için scratchpad yerine kayıtlı bir Drive defteri aç: aynı makineye dönmek her zaman mümkün olmayabilir.
4. Yanıtta `result` ve `reason` alanlarını incele. `timeout` bekleme süresinin dolduğunu, `browser_failed` tarayıcının açılamadığını, `another_notebook_connected` farklı bir hedefin bağlı olduğunu gösterir. Süre 0–600 saniye arasında seçilebilir.

Bağlantı kopunca sunucu beş saniye bekler ve aynı adresi yeniden açmayı dener. Tarayıcı başlatılamazsa 10 ve 20 saniye sonra tekrar dener. Geçici defterleri otomatik açmaz. Colab tekrar onay isteyebilir. Elle açılan bağlantılarda otomatik açma kapalıdır. Hücreler ve komutlar yeniden çalıştırılmaz. İsteyerek kapatırken `close_session` kullan. İstenen defter yolu ve ilk üç hücrenin kimlikleri tek başına defteri kesin olarak tanımlamaz. Yeni bir işlemden önce hedefi kontrol et.

## Bilgisayarı kapatmadan önce

1. Drive’a kayıtlı özel bir Python defterine bağlan. Colab’dan Google Drive’ı `/content/drive` konumuna bağla. Hesabında arka planda yürütme desteğini ve kalan işlem birimini kontrol et.
2. Örneğin “`run_overnight` ile `gece-01` kimliğinde şu komutu çalıştır” yaz. Komut örneği: `ffmpeg -nostdin -i /content/input.mp4 "$COLAB_JOB_DIR/output.mp4"`. Komuta `&` ekleme. Deftere kalıcı hücre eklendiği için komuta sır yazma.
3. `pending` yalnızca isteğin gönderildiğini gösterir. Hücrede veya `overnight_status(job_id="gece-01")` yanıtında `running` kaydını görmeden bağlantıyı kesme. Bu hücre çalışırken Python çekirdeği meşguldür. Durdurmak için Colab’da hücreyi kes.
4. Sabah aynı deftere bağlan. `overnight_status` ile son hücre çıktısını oku. Çekirdek boşsa ve Drive bağlıysa `from_drive=true` ile kalıcı kaydı al. Drive’da `ColabJobs/gece-01/` altında `state.json`, `output.log` ve bu dizine yazdığın çıktılar bulunur.

Eski bir `running` kaydı işin hâlâ çalıştığını kanıtlamaz. Aynı klasör varsa araç işi tekrar başlatmaz. Yeni kimlik vermeden önce eski işlemi kontrol et. Çalışma ortamı silinirse otomatik devam yoktur. Uzun işlerde ara sonuçları da Drive’a kaydet. [Google’ın sınırlarına](https://research.google.com/colaboratory/faq.html) göre Pro+ yeterli işlem birimiyle 24 saate kadar kesintisiz kod yürütmeyi destekler. MCP bu süreyi garanti etmez.

## Render ve dosya örnekleri

- “`get_runtime_info` ile GPU, VRAM, RAM ve diski kontrol et. `queue_job` ile render komutumu sıraya al. İş kimliğini sakla.”
- “`job_logs` ile yalnızca son okumadan sonraki satırları getir. `job_status` ile çıkış kodunu doğrula.” FFmpeg için `-progress pipe:1` kullan. Yüzde hesabında video süresini `duration_seconds` ile verebilirsin.
- “`select_session` ile `render` adlı yeni oturum oluştur, sonra deftere bağlan.” Seçim sonraki araç çağrılarını etkiler. Farklı sekmeler aynı çalışma ortamını paylaşabilir.
- Dosyaları bilgisayarda `~/Downloads/ColabUploads` altına koy. `upload_file` ve `upload_folder` varsayılan olarak Colab’daki `/content` dizinine gönderir. Önceden bağlanmış Google Drive için `drive=true` seç. `sync_folder` yalnızca bilgisayardan Colab’a aktarır. Silme yapmaz. Farklı dosyaları değiştirmek için `replace=true` gerekir.
- `download_file` sonucu `~/Downloads/ColabDownloads` altındadır. Yarım kalan dosyada aynı çağrıyı tekrarla. SHA-256 doğrulaması yapılır. Büyük videolarda hücre üzerinden indirme yavaştır. Mümkünse çıktıyı doğrudan bağlı Drive’a yaz. Uzun aktarımlarda istemci zaman aşımını artır.

**Gizlilik ve süreklilik** — Yardımcı araçlar Python defterine geçici hücreler ekler ve kaldırır. Dosyalar, komutlar ve çıktılar geçmişte kalabilir. Özel defter kullan ve gizli bilgi ekleme. Tarayıcı kopsa da aynı Colab makinesindeki işler takip edilebilir. Çalışma ortamı silinirse işler, günlükler ve yerel dosyalar kaybolabilir.

## Tanılama, güncelleme ve geri dönüş

```sh
uvx --from git+https://github.com/tahaemree/colab-mcp.git@v2.2.0 colab-mcp doctor
uvx --from git+https://github.com/tahaemree/colab-mcp.git@v2.2.0 colab-mcp update claude --ref v2.2.0
uvx --from git+https://github.com/tahaemree/colab-mcp.git@v2.2.0 colab-mcp rollback claude --ref v2.0.0
```

Codex için `claude` yerine `codex` yaz. Sürüm etiketi veya tam commit kimliği kullan. Claude Code’un önceki argümanları `~/.claude-colab-previous.json` dosyasına yedeklenir. Güncellemeden sonra istemciyi yeniden başlat. `doctor` Git, uvx, istemci yolları ve yerel dinleme bağlantısını sınar. Bağlantı hâlâ kurulamıyorsa doğru sekmeyi, Colab onay penceresini ve tarayıcının yerel ağ iznini kontrol et.

Kaynak koddan çalıştırmak için depoda `uv sync --locked` ve `uv run colab-mcp` komutlarını kullan. Sunucu standart girdiden MCP isteği bekler.
