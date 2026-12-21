# SI 台灣國語配音製作

SI 的繁中字幕和音檔查找鍵以 `Ultima_7_SI/patch/usecode.zh` 為準。合成時才把朗讀稿轉成簡體，遊戲腳本和字幕繼續使用繁體。實際試聽時，簡體輸入比繁體輸入更穩定地產生國語。台灣口音由 VoiceDesign 的聲線指示和 Base 的參考音控制，仍須逐個聲線試聽確認。

## 1. 準備聲線和台詞

從 SI 的 `usecode.zh` 擷取台詞，為每段保留函式 ID、字串偏移、段落編號和說話者。多名 NPC 共用函式時，先核對實際的說話者。用 [SI 聲線草稿](npc_voice_designs.json) 選角色和試讀句。主要角色使用不同聲線，其他 NPC 可以按類型共用。

準備兩欄文字，一欄保留繁中原文，另一欄給 TTS。用專案已有的 `zhconv` 將朗讀稿轉簡體。轉換前先處理動態標記，並保留台灣用詞及確認人名、地名的發音。

## 2. 用 VoiceDesign 生成參考音

SI 的主要 VoiceDesign 聲線在 `voice/si/reference_candidates/`，含 135 位 NPC 的 WAV 和 `transcripts.json`，全 NPC 批次會直接沿用。原有 135 份參考音及 Iolo、Dupre、Gwenno 的舊版別名已備份在 `voice/si/reference_candidates_old/`。NVIDIA CUDA 環境需有 `qwen-tts`、CUDA 版 PyTorch、`soundfile` 和 `zhconv`；先確認 `torch.cuda.is_available()` 為 True。第一次使用 Base 模型會下載權重，快取齊全後可加 `HF_HUB_OFFLINE=1` 離線執行。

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

原有 VoiceDesign 參考音可直接作為 Base 的聲線提示，先用單段試跑確認 CUDA 環境和輸出：

```bash
source .venv/bin/activate
python -m pip install qwen-tts soundfile zhconv

si_usecode="$HOME/games/U7-dual/Ultima_7_SI/patch/usecode.zh"
python tools/voice_acting/si/generate_all_npc_voices.py \
  --usecode "$si_usecode" --backend cuda --device cuda:0 \
  --refs voice/si/reference_candidates --limit 1
```

腳本會依 NPC slug 讀取同名 `<npc>_ref.wav` 和 `transcripts.json` 的逐字稿。`--limit 1` 只生成整體待處理清單中的一段，不代表每位 NPC 各一段；移除限制即可續跑完整批次。改用其他 NVIDIA GPU 時將 `--device` 設為 `cuda:1` 等裝置。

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

預設使用 `voice/si/reference_candidates` 的候選聲線。可用 `--refs` 指定其他參考音目錄；每位角色都需要同名的 `<角色小寫名稱>_ref.wav` 和 `transcripts.json` 內的對應逐字稿，例如 `{"iolo": {"ref_text": "实际念出的简体台词"}}`。參考音使用 24 kHz 單聲道 PCM WAV。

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

先聽一段測試。全量生成時移除 `--limit 1`。夥伴子集預設輸出到 `voice/si/party_subset/`。產物在輸出目錄的 `zh/`，另有 `manifest.json` 記錄原文、簡體朗讀稿、音檔名、來源腳本和參考音識別資料。重跑同一命令會略過已寫完且可讀取的 WAV。來源腳本、參考音或語言設定有變動時，使用新的輸出目錄。遊戲內驗收可將這批 WAV 部署到 SI 的 `patch/voice_acting/zh/`。

### 部署試作 WAV

[部署腳本](deploy_companion_voices.py) 從生成目錄讀取 `manifest.json` 和 `zh/`，核對目標 SI 的 `patch/usecode.zh` 雜湊，再安裝已完成的 WAV。只生成一段也可以部署。目標如已有會優先播放的同名 Ogg 或語音包項目，腳本會指出衝突。重跑時會略過內容相同的 WAV，並替換有更新的同名 WAV。

```bash
python tools/voice_acting/si/deploy_companion_voices.py \
  --source voice/si/party_subset --dry-run

python tools/voice_acting/si/deploy_companion_voices.py \
  --source voice/si/party_subset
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

[全 NPC 腳本](generate_all_npc_voices.py) 讀取 SI 的 NPC、頭像編號及 usecode 呼叫關係，擷取各 NPC 的主對話、可由頭像辨識的共用函式台詞，以及可由固定字串候選完全展開的有限變體。不同變體使用文字雜湊後綴，遊戲可按實際句子查找。含價格、商品名等無法靜態列舉的值仍會略過；預覽會統計有限變體、共用函式、未能歸屬及其他排除項目。

```bash
si_usecode="$HOME/games/U7-dual/Ultima_7_SI/patch/usecode.zh"
python tools/voice_acting/si/generate_all_npc_voices.py \
  --usecode "$si_usecode" --dry-run
```

使用 `--merge-existing --targeted-fixes-only` 可增量補齊詢價、告別及稱謂台詞。產生器會讀取 SI 函式 `0x0954` 的兩個字串回傳值（大人、女士），同一句重複使用同一變數時會沿用相同稱謂。每個版本各需一個完整的 WAV，已完成的檔案會跳過。模型、語言和 backend 必須與既有 manifest 相同，既有 casting 會沿用。沒有參考音的 NPC 預設會停止，可加 `--skip-unassigned` 跳過。

```bash
python tools/voice_acting/si/generate_all_npc_voices.py \
  --usecode "$si_usecode" --backend cuda \
  --merge-existing --targeted-fixes-only --skip-unassigned
```

預設從 `voice/si/reference_candidates/` 按 NPC slug 尋找同名參考音，例如 `iolo` 讀 `iolo_ref.wav` 和 `transcripts.json` 的 `iolo.ref_text`。要改用較早的三位聲線，將 `--refs` 指向 `voice/si/reference_candidates_old/`，再以 `--casting` 將 NPC 指派至 `iolo_legacy`、`dupre_legacy`、`gwenno_legacy`。要共用主要候選聲線，可用 `--casting` 指定 JSON 物件，例如 `{"marsten": "dupre"}`。以預覽列出的 slug 為準。要快速試作，也可明確加 `--fallback-ref dupre`，讓沒有指定聲線的 NPC 暫用 Dupre 的參考；工程驗收後再按類型分配聲線。

```bash
python tools/voice_acting/si/generate_all_npc_voices.py \
  --usecode "$si_usecode" --backend mlx --fallback-ref dupre --limit 1

python tools/voice_acting/si/generate_all_npc_voices.py \
  --usecode "$si_usecode" --backend cuda --device cuda:0 --limit 1
```

全 NPC 預設使用 `voice/si/reference_candidates/` 的 135 份參考音。`--limit 1` 或 `--limit 10` 是整體待處理台詞數量上限，不是每位 NPC 的上限。完整批次移除 `--limit`；腳本會顯示已完成與待生成數量，並略過有效 WAV。預設輸出為 `voice/si/all_npcs/`（MLX）或 `voice/si/all_npcs_cuda/`（CUDA）。`all_npcs_cuda/zh/` 已匯入 `companions_full/zh/` 中相同的 523 個 job；這些 WAV 是 MLX 產物，其餘仍由 CUDA 生成，來源記在 `supplemental_sources.json`。要獲得全部由 CUDA 生成的同質輸出，請改用新的 `--output` 目錄。聲線配置或參考音改變時亦需指定新的輸出目錄，因為 manifest 會核對生成輸入。部署腳本亦可安裝全 NPC 輸出，例如 `python tools/voice_acting/si/deploy_companion_voices.py --source voice/si/all_npcs_cuda --dry-run`。

### 每位 NPC 生成一個參考音候選

[候選音腳本](generate_npc_voice_candidates.py) 可用 MLX 或 CUDA 的 VoiceDesign 1.7B，為每位有可辨識固定對白的 NPC 選一段 SI 試讀稿。`npc_voice_casting.json` 是目前的 135 人聲線表：男女聲以 SI `npc.dat` 的 `tf_sex` 旗標為依據，動物、哥布林和自動人偶另加角色音色指示。17 位顯示名稱和 `npc.dat` 名稱不一致的角色使用明確人工指派，並在逐字稿及聲線表標記來源；這些角色應在聽音時優先複核。舊 `npc_voice_designs.json` 保留為早期草稿，不再提供生成預設聲線。

```bash
si_usecode="$HOME/games/U7-dual/Ultima_7_SI/patch/usecode.zh"
HF_HUB_OFFLINE=1 python tools/voice_acting/si/generate_npc_voice_candidates.py \
  --usecode "$si_usecode" --backend cuda --device cuda:0 \
  --cast-json tools/voice_acting/si/npc_voice_casting.json
```

只有要新增或重做聲線時才執行候選音腳本。主要參考音在 `voice/si/reference_candidates/`，舊版備份在 `voice/si/reference_candidates_old/`。要只重做一位 NPC，可加 `--npc lord_british`；腳本會只替換該 WAV，成功後更新該筆逐字稿。要保留目前主目錄並另外試做時，可用 `--output` 指定新目錄。全 NPC 生成前可加 `--dry-run` 檢查 135 位角色都有明確男女聲和聲線描述。

### `voice/si/` 目錄用途

| 目錄 | 內容 | 狀態 |
|---|---|---|
| `reference_candidates/` | 新聲線分配下的 135 位 VoiceDesign WAV 與逐字稿 | 全 NPC 批次使用的主要參考聲線 |
| `reference_candidates_old/` | 舊版 135 位 VoiceDesign，加上 3 份 legacy 別名 WAV 和逐字稿 | 保留比較與回復 |
| `all_npcs_cuda/zh/` | 全 NPC 台詞主輸出；包含 `companions_full` 的 523 段和目前 CUDA 試作 | 可續跑；混合後端來源見 `supplemental_sources.json` |
| `all_npcs_cuda/alternates/companions/zh/` | 舊 `companions/` 的 137 段台詞 | 保留不同舊參考音生成的替代版本 |
| `party_subset/` | 重新單獨生成夥伴台詞時的輸出目錄 | 獨立於全 NPC 批次 |

### SI 全 NPC 補錄與檢查

`auto_messenger`、`butler`、`jail_02`、`jail_03`、`prison2` 預設共用中年男性聲線 `group_middle_male_serious`。腳本以 ffprobe 讀取 `voice/refs/group_middle_male_serious_zh_ref.ogg` 的逐字稿，再以 ffmpeg 暫時轉成 24 kHz 單聲道 WAV。既有 manifest 的配音指派優先於預設值。

在專案根目錄執行預覽，再啟動 CUDA 補錄。若先前的生成程序仍在寫入同一目錄，等它結束再啟動，避免兩個程序同時更新 manifest。

```bash
bash tools/voice_acting/si/run_final_batch.sh --dry-run
bash tools/voice_acting/si/run_final_batch.sh
```

腳本使用專案的 `.venv/bin/python`、`$HOME/games/U7-dual/Ultima_7_SI/patch/usecode.zh` 與 `voice/si/all_npcs_cuda`。可透過 `SI_PYTHON`、`SI_USECODE`、`SI_OUTPUT` 覆寫。使用 `--casting 檔名.json` 指定缺少的聲線，或用 `--limit 10` 限制本輪生成量。

`--final-batch` 同時處理普通台詞、可解析的有限變體、獨立段落及共用函式。對經過 `0x0992` 選人的插話，會為可能的隊友預先生成多個版本，實際遊戲未必會用到每個版本。無法解析的動態參數仍可能缺音。重跑會跳過有效的 WAV 並續補清單中未完成的工作。

生成後自動寫入輸出目錄上一層的 `coverage.csv`。先檢查 `wav` 與 `log,uncovered`，再確認 `review` 的未歸屬候選。完整批次會先驗證並更新 ZIP，再稽核。指定 `--limit` 只補錄和稽核。兩種模式都不會直接安裝到遊戲。

### 發行與驗證

完整批次會以同一份 `usecode.zh` 驗證 manifest，逐一檢查 24 kHz 單聲道 16-bit PCM 音檔，產生只含 `zh/*.wav` 的暫存 ZIP，檢查檔案清單和 CRC 後才替換 `zh.zip`。舊 ZIP 若有清單以外的項目會停止，請先備份確認。Linux 有 `flock` 時，同一輸出目錄只允許一個批次執行。

若只需重建壓縮檔，在專案根目錄執行下列指令。補錄期間可加 `--partial` 產生階段性快照，正式發行時請省略該參數。

```bash
.venv/bin/python tools/voice_acting/si/package_voices.py --usecode "$HOME/games/U7-dual/Ultima_7_SI/patch/usecode.zh"
python3 -m pytest -q tools/voice_acting/si/test_voice_release.py tools/voice_acting/test_gen_dual_usecode.py
```

測試需要 C++17 編譯器。發行前核對 `coverage.csv` 的 `wav`、`zip` 與 `log` 列。清單完整度與實際遊戲的動態對白覆蓋率應分開檢查。玩家姓名保留於字幕，歡迎詞配音省略姓名。已核對的商店報價採用完整台詞比對，金額改變時不會沿用舊報價。

Windows 主程式發行可執行 `./deploy.ps1 -Dist 'D:\Game\Ultima7_VO_1.1'` 或設定 `EXULT_DIST`。只打包已備妥的目錄時加 `-ArchiveOnly`。腳本會排除 STATIC、gamedat、存檔、記錄、環境設定與備份檔，7-Zip 測試通過後才會發布新檔。SI 的 `zh.zip` 獨立發行，解壓至 `Ultima_7_SI/patch/voice_acting/`。本機安裝前可先以 `deploy_companion_voices.py --dry-run` 檢查既有 PAK 與 Ogg 優先權。
