# SDK-SQL-Sample

這是一個 **NeoEdgeX App SDK + PostgreSQL** 的範例：接收來自 NeoFlow 的訊息，依 `db_schema.json` 取得「要寫入的資料表與欄位」，並以 **逐筆 INSERT** 寫入資料庫。

![alt text](README-image/image.png)

## 功能與設計

- **訊息處理**：從 NeoEdgeX SDK（或 mock）接收資料，以 `msg.to_dict()` 解碼後逐筆處理 `ctx.messages()`。
- **Schema 讀取**：啟動時讀取 db_schema.json 定義，無需修改程式碼即可切換寫入的 Table 與欄位；可用 `DB_SCHEMA_PATH` 覆寫路徑（預設 `/db_schema.json`）。
- **資料庫連線**：依 `db_schema.json` 的連線資訊建立 PostgreSQL 連線池；可用 `MINCONN` / `MAXCONN` 調整連線池大小。
- **寫入策略**：依 Schema 定義組出 `INSERT`，採 **逐筆寫入（single insert）**。
- **錯誤回報**：`INSERT` 失敗會 `rollback`，並透過 `ctx.report_error` 回報錯誤給 SDK。
- **JSONB 支援**：可將特定欄位自動彙整為 raw_data (JSONB) 存入資料庫。

## 專案結構

```text
SDK-SQL-Sample/
├─ general/
│  └─ main.py                # 正式入口：啟動 NeoEdgeX SDK
├─ mock/
│  ├─ main.py                # 本機 mock：模擬 NeoEdgeX 環境進行開發測試
│  └─ mock-config.json       # mock 設定（input schema 與注入訊息）
├─ src/
│  ├─ app.py                 # 核心邏輯：接收訊息、依 Schema 組 SQL 並寫入 PostgreSQL
│  └─ logHelper.py           # 簡易 log helper
├─ db_schema.json            # 範例設定檔（Table 結構與 PostgreSQL 連線資訊）
├─ Dockerfile                # 建置 docker image
├─ pyproject.toml            # Python 相依套件設定
└─ README.md
```

## 先決條件

- **Python**: 3.11 或以上版本
- **資料庫**: PostgreSQL 18.3（若要使用 `raw_data` 功能，需 **PostgreSQL 9.4+**）
- **工具**: Git, Docker

## 最小設定範例 : `db_schema.json`

以下提供一份**可運作的最小 `db_schema.json`** 範例，定義了「資料要寫去哪裡」以及「怎麼寫」。可以直接複製貼上，確認本機 mock 可以寫入 PostgreSQL。

```json
{
  "host": "127.0.0.1",
  "port": 5432,
  "name": "postgres",
  "user": "postgres",
  "password": "your_password",
  "minconn": 1,
  "maxconn": 5,
  "table": {
    "name": "measurements",
    "fields": [
      {
        "payload_field": "file_name"
      },
      {
        "payload_field": "row_index",
        "store_in_raw_data": true
      }
    ]
  }
}
```

#### `store_in_raw_data` 是什麼？
  - 當某欄位設定 `"store_in_raw_data": true`：代表 **不將它寫入「同名的資料表欄位」**，而是把該欄位的值 **彙整到 `raw_data`** 裡一起存起來。
  - 用途：當來源 payload 欄位很多、或欄位常變動、不想每次都改資料表 schema 時，可以把這些欄位收進 `raw_data`，保留原始資料且降低 schema 變更成本。
  - 在 `table.fields` 內，`store_in_raw_data`預設為 `false`。

## 1. 快速入門（本機 Mock 測試）

此段會從 **git clone** 開始，讓你在本機以 mock 模式跑起來，並確認可以寫入 PostgreSQL。

### 1-1. 取得專案

```bash
git clone https://github.com/emily-jian-ece/SDK-SQL-Sample.git
cd SDK-SQL-Sample
```

### 1-2. 準備 PostgreSQL 與 Table

- 先確保你有 PostgreSQL 可連線。
- 在 PostgreSQL 內建立 Table（可先用下方範例）。

#### 在 PostgreSQL 中建立 Table(範例)

```sql
CREATE TABLE public.measurements (
	id bigserial PRIMARY KEY,
	file_name text NOT NULL,
	row_index int4 NULL,
	captured_at text NULL,
	raw_data jsonb NULL,
	created_at timestamp DEFAULT CURRENT_TIMESTAMP NULL
);
```

### 1-3. 修改資料庫連線設定

在執行 mock 測試前，請開啟專案根目錄下的 `db_schema.json`，並將連線資訊（例如 `host`、`password` 等）修改為你自己的 PostgreSQL 伺服器設定，否則將無法連線至你的資料庫。

### 1-4. 安裝與執行 mock

下面提供 Ubuntu、Windows cmd 範例。

- **Ubuntu**

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -U pip pytest
python3 -m pip install "neoedgex-v4-app-sdk-python @ git+https://github.com/eCloudEdge-Digital/neoedgex-v4-app-sdk-python.git@v2.1.0" psycopg2-binary
export DB_SCHEMA_PATH="$PWD/db_schema.json"

# 執行 mock 測試
python3 mock/main.py
```

- **Windows cmd**

```bat
python -m venv .venv
.venv\Scripts\activate.bat
python -m pip install -U pip pytest
python -m pip install "neoedgex-v4-app-sdk-python @ git+https://github.com/eCloudEdge-Digital/neoedgex-v4-app-sdk-python.git@v2.1.0" psycopg2-binary

# 執行 mock 測試
python .\mock\main.py
```

### 1-5. 驗證

- 若 mock 有成功送資料進來，可在 PostgreSQL 查到新增資料列。
- 若 `INSERT` 失敗，程式會 rollback 並回報錯誤（同時可從 log 看到 PostgreSQL 回傳訊息）。

### 1-6. 故障排除：Windows 停止程式

- **Windows：停止程式（當 Ctrl+C 未生效）**：
  若在 Windows 終端機按 Ctrl+C 無法停止，請開啟新的視窗強制終止行程：
  - **cmd**: 
    先查出 PID
    ```cmd
    tasklist /FI "IMAGENAME eq python.exe" /V
    ```
    再停止指定 PID：
    ```cmd
    taskkill /f /pid <PID>
    ```
  - **PowerShell**: 
    查出 PID
    ```powershell
    Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like "*main.py*" } | Select-Object ProcessId, CommandLine
    ```
    停止指定 PID：
    ```powershell
    Stop-Process -Id <PID>
    ```
    
## 2. 開發指南與自定義修改

本專案作為開發範例，旨在讓開發者能快速基於現有架構進行修改與擴充。以下是開發過程中需要了解的關鍵資訊。

### 2-1. 核心程式碼結構

若需要**修改邏輯**或**擴充功能**，請主要參閱以下檔案：
- **`src/app.py`**：核心業務邏輯。包含接收訊息、解析 `db_schema.json`、組裝 SQL `INSERT` 語句以及執行資料庫寫入的操作。
- **`db_schema.json`**：定義 Table 結構與欄位對應關係。新增或修改接收的資料欄位時，只需調整此設定檔，一般情況下無須修改程式碼。
- **`mock/main.py` 與 `mock/mock-config.json`**：本機測試用的進入點與假資料設定檔，方便在不依賴完整 NeoEdgeX 環境下進行開發驗證。

### 2-2. Python 環境與依賴

- **Python 版本**：建議使用 Python 3.11+。
- **主要套件**：
  - `neoedgex-v4-app-sdk-python`：與 NeoEdgeX 平台溝通的 App SDK。
  - `psycopg2-binary`：PostgreSQL 資料庫驅動程式。

### 2-3. 開發流程建議

1. **設計 Schema**：根據你的需求，修改 `db_schema.json` 中的 `table.name` 與 `table.fields` 定義。
2. **準備資料庫**：在你的 PostgreSQL 建立對應的 Table（欄位需與 Schema 定義一致）。
3. **修改本機設定**：調整 `mock/mock-config.json`，讓 mock 產生符合你新 Schema 的測試資料。
4. **本機驗證 (Mock 模式)**：執行 `python mock/main.py`。確保資料解析、SQL 組裝、PostgreSQL 連線與寫入流程皆運作正常。
5. **進階邏輯修改**：若需要更複雜的資料處理邏輯（例如：資料清洗、轉換或多表寫入），請修改 `src/app.py`，完成後重複步驟 4 進行本機測試。
6. **建置與整合**：本機跑通後，再建置 Docker Image，並於 NeoEdge Central 進行整合部署。

### 2-4. 常用環境變數參考

- **Schema 設定**
  - `DB_SCHEMA_PATH`：指定 `db_schema.json` 檔案路徑（預設為 `/db_schema.json`，本機開發時建議設為本機絕對路徑）。
- **資料庫連線覆寫（可選，優先於 Schema 檔案）**
  - `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`
- **連線池設定（可選）**
  - 可透過環境變數 `MINCONN`（預設 `1`）與 `MAXCONN`（預設 `5`）覆寫 `db_schema.json` 內的連線池設定。

## 3. 部署（NeoEdge Central）

當在本機開發與 mock 測試完成後，接著要正式部署到 **NeoEdge Central**。

你需要先準備一台 **Linux 環境的主機/VM** 進行 `docker build`（建議 Ubuntu），並確保已安裝 Docker。

建議把開發完成的程式打包成 Docker image，推送到 Docker Hub（public/private 皆可），之後在 NeoEdge Central UI 輸入該 image 進行部署。

#### 3-1. 將程式推送成 Docker Hub image

在專案根目錄建置並標記（請替換 `<dockerhub_user>` 與 `<tag>`）：

```bash
docker build -t <dockerhub_user>/sdk-sql-sample:<tag> .
docker login
docker push <dockerhub_user>/sdk-sql-sample:<tag>
```
> 注意：請確保你的建置環境符合目標IPC架構 (amd64 / arm64)。

#### 3-2. 在 NeoEdge Central 建立/更新 customer App

1. 新增 `customer App`
2. 填入 Image：`<dockerhub_user>/sdk-sql-sample:<tag>`
  ![alt text](README-image/image-1.png)
3. 檔案（Files）上傳 `db_schema.json` 到容器內（建議路徑固定）：
   - Path：`/db_schema.json`
   - Content：上傳你的 `db_schema.json`

    ![alt text](README-image/image-2.png)
4. 設定 Volumes（目錄掛載）：
   - `日誌 (Log)` `Host Path`: `/home/data/log` ↔ `Container Path`: `/data/log`
   
    ![alt text](README-image/image-3.png)
5. 依 `db_schema.json` 中的 `table.fields` 定義，設定對應的 Input
   - 例：`key`: `file_name`、`Type`: `string`

    ![alt text](README-image/image-4.png)

#### 3-3. 上線前檢查清單

- NeoEdge Central 端 `db_schema.json` 是否與你開發用一致。
- PostgreSQL 連線資訊是否正確（若改用環境變數覆寫，請確認平台端已設定）。
- PostgreSQL 端 Table 是否已建立完成。

---