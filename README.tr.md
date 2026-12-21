# Colab MCP 2.0.1 Türkçe rehber

[31 araç ve örnekler](TOOLS.md) · [Sürüm notları](CHANGELOG.md) · [English](README.md)

MCP istemcisi sunucuyu bilgisayarında başlatır. Sunucu her defter için tarayıcıya ayrı bir yerel WebSocket bağlantısı açar. Kabuk komutları Colab makinesinde çalışır. Bağlantıdan önce yedi temel hücre aracı da listelenir.

## Kurulum

Git ve [uv](https://docs.astral.sh/uv/) kurulu olmalı. Kullandığın istemcinin komutunu çalıştırıp istemciyi yeniden başlat.

**Claude Code**

```sh
uvx --from git+https://github.com/tahaemree/colab-mcp.git@v2.0.1 colab-mcp install claude
claude mcp get colab-mcp
```

**Codex**

```sh
uvx --from git+https://github.com/tahaemree/colab-mcp.git@v2.0.1 colab-mcp install codex
codex mcp get colab-mcp
```

**Cursor** için `~/.cursor/mcp.json`, **Gemini CLI** için `~/.gemini/settings.json` dosyasındaki `mcpServers` bölümüne şu kaydı ekle. Var olan Colab kaydını değiştirirken diğer ayarları koru.

```json
{
  "mcpServers": {
    "colab-mcp": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/tahaemree/colab-mcp.git@v2.0.1", "colab-mcp"]
    }
  }
}
```

## İlk bağlantı

1. “Colab’a bağlanmak için `open_colab_browser_connection` aracını çağır” yaz. `notebook` verilmezse geçici defter açılır. Drive dosya kimliği veya Colab üzerinden açılan GitHub ve Drive bağlantıları da kabul edilir.
2. Açılan sekmede bağlantıyı onayla. Chrome için `browser="chrome"` seçebilirsin. Bağlantıyı kendin açmak için `url_only=true` kullan. Adres erişim anahtarı içerdiği için paylaşma.
3. “`colab_status` ile bağlantıyı, ardından `get_cells` ile defteri kontrol et” yaz. `probe_runtime=true` donanımı sorgular ve çalışma ortamını başlatabilir. Uzun işler için scratchpad yerine kayıtlı bir Drive defteri aç: yalnızca kayıtlı defterler aynı makineye yeniden bağlanır.
4. Yanıtta `result` ve `reason` alanlarını incele. `timeout` bekleme süresinin dolduğunu, `browser_failed` tarayıcının açılamadığını, `another_notebook_connected` farklı bir hedefin bağlı olduğunu gösterir. Süre 0–600 saniye arasında seçilebilir.

Bağlantı kopunca sunucu beş saniye bekler ve aynı adresi bir kez yeniden açmayı dener. Colab tekrar onay isteyebilir. Elle açılan bağlantılarda otomatik açma kapalıdır. Hücreler ve komutlar yeniden çalıştırılmaz. İsteyerek kapatırken `close_session` kullan. İstenen defter yolu ve ilk üç hücrenin kimlikleri tek başına defteri kesin olarak tanımlamaz. Yeni bir işlemden önce hedefi kontrol et.

## Render ve dosya örnekleri

- “`get_runtime_info` ile GPU, VRAM, RAM ve diski kontrol et. `queue_job` ile render komutumu sıraya al. İş kimliğini sakla.”
- “`job_logs` ile yalnızca son okumadan sonraki satırları getir. `job_status` ile çıkış kodunu doğrula.” FFmpeg için `-progress pipe:1` kullan. Yüzde hesabında video süresini `duration_seconds` ile verebilirsin.
- “`select_session` ile `render` adlı yeni oturum oluştur, sonra deftere bağlan.” Seçim sonraki araç çağrılarını etkiler. Farklı sekmeler aynı çalışma ortamını paylaşabilir.
- Dosyaları bilgisayarda `~/Downloads/ColabUploads` altına koy. `upload_file` ve `upload_folder` varsayılan olarak Colab’daki `/content` dizinine gönderir. Önceden bağlanmış Google Drive için `drive=true` seç. `sync_folder` yalnızca bilgisayardan Colab’a aktarır. Silme yapmaz. Farklı dosyaları değiştirmek için `replace=true` gerekir.
- `download_file` sonucu `~/Downloads/ColabDownloads` altındadır. Yarım kalan dosyada aynı çağrıyı tekrarla. SHA-256 doğrulaması yapılır. Büyük videolarda hücre üzerinden indirme yavaştır. Mümkünse çıktıyı doğrudan bağlı Drive’a yaz. Uzun aktarımlarda istemci zaman aşımını artır.

**Gizlilik ve süreklilik** — Yardımcı araçlar Python defterine geçici hücreler ekler ve kaldırır. Dosyalar, komutlar ve çıktılar geçmişte kalabilir. Özel defter kullan ve gizli bilgi ekleme. Tarayıcı kopsa da aynı Colab makinesindeki işler takip edilebilir. Çalışma ortamı silinirse işler, günlükler ve yerel dosyalar kaybolabilir.

## Tanılama, güncelleme ve geri dönüş

```sh
uvx --from git+https://github.com/tahaemree/colab-mcp.git@v2.0.1 colab-mcp doctor
uvx --from git+https://github.com/tahaemree/colab-mcp.git@v2.0.1 colab-mcp update claude --ref v2.0.1
uvx --from git+https://github.com/tahaemree/colab-mcp.git@v2.0.1 colab-mcp rollback claude --ref v2.0.0
```

Codex için `claude` yerine `codex` yaz. Sürüm etiketi veya tam commit kimliği kullan. Claude Code’un önceki argümanları `~/.claude-colab-previous.json` dosyasına yedeklenir. Güncellemeden sonra istemciyi yeniden başlat. `doctor` Git, uvx, istemci yolları ve yerel dinleme bağlantısını sınar. Bağlantı hâlâ kurulamıyorsa doğru sekmeyi, Colab onay penceresini ve tarayıcının yerel ağ iznini kontrol et.

Kaynak koddan çalıştırmak için depoda `uv sync --locked` ve `uv run colab-mcp` komutlarını kullan. Sunucu standart girdiden MCP isteği bekler.
