# SI 台灣國語配音製作

SI 的繁中字幕和音檔查找鍵以 `Ultima_7_SI/patch/usecode.zh` 為準。合成時才把朗讀稿轉成簡體，遊戲腳本和字幕繼續使用繁體。實際試聽時，簡體輸入比繁體輸入更穩定地產生國語。台灣口音由 VoiceDesign 的聲線指示和 Base 的參考音控制，仍須逐個聲線試聽確認。

## 1. 準備聲線和台詞

從 SI 的 `usecode.zh` 擷取台詞，為每段保留函式 ID、字串偏移、段落編號和說話者。多名 NPC 共用函式時，先核對實際的說話者。用 [SI 聲線草稿](npc_voice_designs.json) 選角色和試讀句。主要角色使用不同聲線，其他 NPC 可以按類型共用。

準備兩欄文字，一欄保留繁中原文，另一欄給 TTS。用專案已有的 `zhconv` 將朗讀稿轉簡體。轉換前先處理動態標記，並保留台灣用詞及確認人名、地名的發音。

## 2. 用 VoiceDesign 生成參考音

在 Apple Silicon 的 Python 環境安裝 `mlx-audio`。首次執行需要下載模型，兩個模型快取齊全後可設 `HF_HUB_OFFLINE=1` 離線執行。以下從 repo 根目錄執行，使用自己的虛擬環境。

```bash
source .venv/bin/activate
mkdir -p voice/si/preview

python -m mlx_audio.tts.generate \
  --model mlx-community/Qwen3-TTS-12Hz-1.7B-VoiceDesign-8bit \
  --lang_code chinese \
  --instruct '年長男性，溫暖的男中音，略帶沙啞，語速從容。標準台灣國語口音，不捲舌，字句清晰。' \
  --text '你想让我重唱一首你已经听过的歌吗？还是想听首新歌？' \
  --output_path voice/si/preview \
  --file_prefix iolo_ref \
  --play
```

參考音為 `iolo_ref_000.wav`。試聽口音、角色音色和句子完整度，合格後保留 WAV 及實際朗讀的逐字稿。兩個 MLX 模型都使用語言表中的 `chinese`，並沿用簡體朗讀稿和台灣國語聲線設定。

## 3. 用 Base 驗證聲線延續

用同一段參考音合成另一句。 `--ref_text` 必須與參考音實際念出的內容一致。 `--text` 則是這次要合成的新台詞，兩者都使用簡體朗讀稿。

```bash
python -m mlx_audio.tts.generate \
  --model mlx-community/Qwen3-TTS-12Hz-1.7B-Base-8bit \
  --lang_code chinese \
  --ref_audio voice/si/preview/iolo_ref_000.wav \
  --ref_text '你想让我重唱一首你已经听过的歌吗？还是想听首新歌？' \
  --text '我想你突然离开对他的打击比他愿意表现出来的还要大。' \
  --output_path voice/si/preview \
  --file_prefix iolo_base \
  --play
```

試聽時確認換了台詞後仍是同一個角色，並檢查國語口音、專名、漏字和重複。口音或台詞不合格的參考音先重做，再進入全量生成。 `--play` 只用於本機試聽。

### 已試作的三位角色

| 角色 | 聲線設定 | 參考台詞（合成輸入） | Base 台詞（合成輸入） |
|---|---|---|---|
| Iolo | 年長、溫暖略沙啞的男中音 | 你想让我重唱一首你已经听过的歌吗？还是想听首新歌？ | 我想你突然离开对他的打击比他愿意表现出来的还要大。 |
| Dupre | 成年男性，低音，共鳴飽滿，說話俐落 | 现在不是闲聊的时候。我们正在进行任务！ | 当那场奇怪的风暴袭来时，有一阵闪光，然后我发现自己置身于荒野中。 |
| Gwenno | 成年女性，中音偏低，沉著柔和 | 这里所有人民的祖先都是反对不列颠王统治的异议分子。 | 我不觉得你会需要我，圣者。看看你那些优秀的同伴们！ |

## 4. 生成正式台詞並打包

1. 根據 SI 的對白清單，指定每段台詞的聲線。生成程式一次載入 Base 模型，按聲線重用對應的參考音和逐字稿。先驗收一小批，再生成餘下台詞。保留生成成功的記錄，方便中斷後續跑。
2. 按 Exult 的查找鍵命名成品，例如 `00e4_3c_0.wav`。同一句需要按 NPC 播放不同聲音時，按專案規則加上 `_npc<N>`。試玩時可把散檔放進 SI 的 `patch/voice_acting/zh/`，到遊戲內觸發對話並查看 `voice_acting_log.csv`。
3. 發佈時將確認過的檔案轉為 Ogg Vorbis，保留音檔檔名主體。以 `pack_voice.py` 打包並驗證。

```bash
mkdir -p voice/si/packed
python tools/voice_acting/pack_voice.py pack --lang zh \
  --source-dir voice/si/ogg --output-dir voice/si/packed
python tools/voice_acting/pack_voice.py verify --lang zh \
  --source-dir voice/si/packed
```

將 `zh_voices.idx` 和 `zh_voices.pak` 一起部署至 `Ultima_7_SI/patch/voice_acting/`。繁中字幕配繁中語音可直接按查找鍵播放。跨語言配音才用 `bilingual_map.dat`，雙字幕則使用 `usecode.dual` 和 `dual_map.dat`。聲線 JSON、參考音和逐字稿留在製作目錄。

相關文件：[Exult 音檔命名規則](../../../docs/voice_acting_guide.md) · [專案參考音製作流程](../doc/reference_voice_generation.md)

## 為 SI 全部夥伴生成固定台詞

[批次腳本](generate_companion_voices.py) 依 SI 的 `party_members` 名單擷取 11 位夥伴各自主對話函式中的固定台詞，包含暫時入隊的角色。它會排除動態台詞、書本及擷取器辨識為其他角色的段落。共用函式與需要在遊戲內確認歸屬的台詞，留待後續驗收。

預設使用 `voice/si/reference_candidates` 的候選聲線。可用 `--refs` 指定備妥全部 11 位參考音的目錄，每位角色都需要同名的 `<角色小寫名稱>_ref.wav` 和 `transcripts.json` 內的對應逐字稿，例如 `{"iolo": {"ref_text": "实际念出的简体台词"}}`。參考音使用 24 kHz 單聲道 PCM WAV。

```bash
source .venv/bin/activate
python -m pip install mlx-audio soundfile zhconv

si_usecode="$HOME/games/U7-dual/Ultima_7_SI/patch/usecode.zh"
python tools/voice_acting/si/generate_companion_voices.py \
  --usecode "$si_usecode" --dry-run

HF_HUB_OFFLINE=1 python tools/voice_acting/si/generate_companion_voices.py \
  --usecode "$si_usecode" \
  --limit 1
```

先聽一段測試。全量生成時移除 `--limit 1`。完整批次預設輸出到 `voice/si/companions_full`（MLX）或 `voice/si/companions_full_cuda`（CUDA）。產物在輸出目錄的 `zh/`，另有 `manifest.json` 記錄原文、簡體朗讀稿、音檔名、來源腳本和參考音識別資料。重跑同一命令會略過已寫完且可讀取的 WAV。來源腳本、參考音或語言設定有變動時，使用新的輸出目錄。遊戲內驗收可將這批 WAV 部署到 SI 的 `patch/voice_acting/zh/`。

### 部署試作 WAV

[部署腳本](deploy_companion_voices.py) 從生成目錄讀取 `manifest.json` 和 `zh/`，核對目標 SI 的 `patch/usecode.zh` 雜湊，再安裝已完成的 WAV。只生成一段也可以部署。目標如已有會優先播放的同名 Ogg 或語音包項目，腳本會指出衝突。重跑時會略過內容相同的 WAV，並替換有更新的同名 WAV。

```bash
python tools/voice_acting/si/deploy_companion_voices.py \
  --source voice/si/companions_full --dry-run

python tools/voice_acting/si/deploy_companion_voices.py \
  --source voice/si/companions_full
```

預設遊戲目錄是 `~/games/U7-dual/Ultima_7_SI`，可用 `--game-dir` 指定其他安裝位置。部署後以繁中語音進入 SI，觸發對話並核對 `voice_acting_log.csv`。

## 選擇 MLX 或原生 CUDA

兩支生成腳本都接受 `--backend mlx` 和 `--backend cuda`。兩者沿用相同的參考 WAV、逐字稿、簡體朗讀稿和 Exult 檔名。

| 後端 | 執行環境 | 預設模型 |
|---|---|---|
| `mlx`（預設） | Apple Silicon，安裝 `mlx-audio soundfile zhconv` | `mlx-community/Qwen3-TTS-12Hz-1.7B-Base-8bit` |
| `cuda` | NVIDIA GPU 與 CUDA 版 PyTorch，另安裝 `qwen-tts soundfile zhconv` | `Qwen/Qwen3-TTS-12Hz-1.7B-Base`，BF16、SDPA、預設 `cuda:0` |

CUDA 會為每份參考音建立一次聲線提示，再逐句複用。兩個後端都可以用 `--model` 指定相容的本機 Base 模型路徑。CUDA 可用 `--device cuda:1` 改選 GPU。首次需要模型權重；快取齊全後可用 `HF_HUB_OFFLINE=1`。兩個後端的預設輸出目錄各自獨立，方便試聽比較與續跑。

```bash
si_usecode="$HOME/games/U7-dual/Ultima_7_SI/patch/usecode.zh"
python tools/voice_acting/si/generate_companion_voices.py \
  --usecode "$si_usecode" --backend cuda --limit 1
```

## 為 SI 所有可辨識的 NPC 生成固定台詞

[全 NPC 腳本](generate_all_npc_voices.py) 讀取 SI 的 NPC 與頭像編號，擷取各 NPC 的主對話及可由頭像辨識的共用函式台詞。預覽會列出 NPC slug、段數、檔名和原文，並統計未能歸屬、動態變數或其他被排除的台詞。書本函式、無法確定說話者的台詞和含動態變數的台詞需另外處理。

```bash
si_usecode="$HOME/games/U7-dual/Ultima_7_SI/patch/usecode.zh"
python tools/voice_acting/si/generate_all_npc_voices.py \
  --usecode "$si_usecode" --dry-run
```

預設按 NPC slug 尋找同名參考音，例如 `iolo` 讀 `iolo_ref.wav` 及 `transcripts.json` 的 `iolo.ref_text`。要共用聲線，可用 `--casting` 指定 JSON 物件，例如 `{"marsten": "dupre"}`。以預覽列出的 slug 為準。要快速試作，也可明確加 `--fallback-ref dupre`，讓沒有指定聲線的 NPC 暫用 Dupre 的參考；工程驗收後再按類型分配聲線。

```bash
python tools/voice_acting/si/generate_all_npc_voices.py \
  --usecode "$si_usecode" --backend mlx --fallback-ref dupre --limit 1

python tools/voice_acting/si/generate_all_npc_voices.py \
  --usecode "$si_usecode" --backend cuda --casting voice/si/casting.json --limit 1
```

有獨立或共用聲線設定的正式批次，移除 `--limit 1` 後即可續跑。先完成全部聲線分配再開始長批次，因為改動聲線配置需要新的輸出目錄。全 NPC 的預設輸出是 `voice/si/all_npcs`（MLX）或 `voice/si/all_npcs_cuda`（CUDA）。同一支部署腳本可以安裝兩種輸出，例如 `python tools/voice_acting/si/deploy_companion_voices.py --source voice/si/all_npcs --dry-run`。

### 每位 NPC 生成一個參考音候選

[候選音腳本](generate_npc_voice_candidates.py) 用 MLX 的 VoiceDesign 1.7B 8-bit，為每位有可辨識固定對白的 NPC 選一段 SI 試讀稿。腳本使用簡體朗讀稿和台灣國語聲線指示。角色設計草稿提供預設描述，尚未定型的角色使用通用聲線指示供試聽。

```bash
si_usecode="$HOME/games/U7-dual/Ultima_7_SI/patch/usecode.zh"
HF_HUB_OFFLINE=1 python tools/voice_acting/si/generate_npc_voice_candidates.py \
  --usecode "$si_usecode"
```

輸出在 `voice/si/reference_candidates/`，每位角色一個 `<npc>_ref.wav`。 `transcripts.json` 保存參考音逐字稿、原文及生成設定。用同一條命令可繼續未完成的候選。試聽通過的候選音和逐字稿可交給全 NPC 的 Base 生成腳本，原有的 `voice/si/refs/` 可以繼續單獨使用。
