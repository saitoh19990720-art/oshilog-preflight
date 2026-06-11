# oshilog POD preflight

印刷オンデマンド（POD）入稿用アセットを、**入稿前にCIで自動検証**する仕組み。依存ゼロ（Python標準ライブラリのみ）。

## なにを検査するか
`assets/manifest.json` の各アセットに対して：

- **sha256**：生バイトのハッシュが宣言と一致するか（改ざん・取り違え防止）
- **実寸**：PNG/JPEGの実ピクセル寸が宣言と一致するか
- **★ geometry（塗り足し照合）**：宣言pixel_dims が「**仕上がりサイズ + 塗り足し**」の正解pxと一致するか
  → これが本命。`bleed_mm:3` と言っているのに画素が仕上がりサイズ（塗り足し抜け）だと **印刷で端が切れる/白が出る**。それを検出する。
  例：A6(105×148mm) + 3mm塗り足し @300dpi = **1311×1819px**（1240×1748ではない）
- **bleed**：vendor最小塗り足し以上か
- **color_profile**：許可プロファイル（sRGB/CMYK/RGB）か
- **format×profile整合**：PNGをCMYKと宣言していない等
- **PDF**：MediaBox(pt)からmm寸を逆算して照合

## 使い方
1. `assets/` に入稿アセットを置く
2. `assets/manifest.json` に各アセットを記載（`size_mm`・`bleed_mm`・`dpi`・`pixel_dims`・`sha256`）
3. push すると GitHub Actions が自動で検証。NG なら CI が赤で落ちる＝**入稿事故を入口で止める**

ローカル実行：`python3 preflight.py`

## 設計方針
- **検証して落とすだけ**＝ `permissions: contents: read` の最小権限。
- 外部URLを取りに行かない（ローカルファイルのみ）＝SSRFなし。
- 不一致は握りつぶさず、必ず CI を失敗させる。

制作: Shizuku
