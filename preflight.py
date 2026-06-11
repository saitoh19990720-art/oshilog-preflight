#!/usr/bin/env python3
# POD preflight — 印刷入稿用アセットの検証（完全ローカル・依存ゼロ）
# 検査: sha256 / 実寸 / ★geometry(塗り足し込みの正解px) / bleed / color_profile / format×profile整合
import json, hashlib, os, sys, struct, re

MM_PER_INCH = 25.4

def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()

def png_size(path):
    with open(path, "rb") as f:
        if f.read(8) != b"\x89PNG\r\n\x1a\n":
            return None
        f.read(4)  # IHDR length
        if f.read(4) != b"IHDR":
            return None
        w, h = struct.unpack(">II", f.read(8))
        return (w, h)

def jpeg_size(path):
    with open(path, "rb") as f:
        data = f.read()
    if data[:2] != b"\xff\xd8":
        return None
    i, n = 2, len(data)
    SOF = (0xC0,0xC1,0xC2,0xC3,0xC5,0xC6,0xC7,0xC9,0xCA,0xCB,0xCD,0xCE,0xCF)
    while i < n - 9:
        if data[i] != 0xFF:
            i += 1; continue
        m = data[i+1]
        if m in SOF:
            h = (data[i+5] << 8) + data[i+6]
            w = (data[i+7] << 8) + data[i+8]
            return (w, h)
        if m == 0xD8 or m == 0xD9 or 0xD0 <= m <= 0xD7 or m == 0x01:
            i += 2; continue
        length = (data[i+2] << 8) + data[i+3]
        i += 2 + length
    return None

def pdf_size_mm(path):
    # 簡易: 先頭から MediaBox(pt) を読む（1pt = 1/72 inch）
    with open(path, "rb") as f:
        data = f.read(200000)
    mt = re.search(rb"/MediaBox\s*\[\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s*\]", data)
    if not mt:
        return None
    x0, y0, x1, y1 = [float(v) for v in mt.groups()]
    return (abs(x1-x0)/72*MM_PER_INCH, abs(y1-y0)/72*MM_PER_INCH)

def expected_px(size_mm, bleed_mm, dpi):
    return round((size_mm + 2*bleed_mm) / MM_PER_INCH * dpi)

FORMAT_PROFILE = {"png": {"srgb","rgb"}, "jpg": {"srgb","rgb"}, "jpeg": {"srgb","rgb"}, "pdf": {"cmyk","srgb","rgb"}}
ALLOWED_PROFILE = {"srgb","cmyk","rgb"}

def main():
    mp = "assets/manifest.json"
    if not os.path.isfile(mp):
        print(f"ERROR: manifest not found: {mp}"); sys.exit(1)
    with open(mp, encoding="utf-8-sig") as f:  # BOM付き保存にも耐える
        m = json.load(f)
    vmin = m.get("vendor_min_bleed_mm", 3)
    errors = []
    assets = m.get("assets", [])

    for a in assets:
        fn = a.get("filename")
        if not fn or not os.path.isfile(fn):
            errors.append(f"missing file: {fn}"); continue
        ext = os.path.splitext(fn)[1].lower().lstrip(".")
        dpi = a.get("dpi", 300)
        bleed = a.get("bleed_mm", 0)
        sm = a.get("size_mm", {})
        pd = a.get("pixel_dims", {})

        # sha256（生バイト・文字列比較）
        comp = sha256_of(fn)
        dec = a.get("sha256")
        if not dec or str(dec).startswith("<"):
            errors.append(f"sha256 placeholder/missing: {fn} (computed {comp})")
        elif comp.lower() != str(dec).lower():
            errors.append(f"sha256 mismatch: {fn}: manifest {dec} != computed {comp}")

        # 実ファイル寸 vs 宣言pixel_dims
        dims = png_size(fn) if ext == "png" else (jpeg_size(fn) if ext in ("jpg","jpeg") else None)
        if dims and pd.get("width") and pd.get("height"):
            if abs(dims[0]-pd["width"]) > 1 or abs(dims[1]-pd["height"]) > 1:
                errors.append(f"file dims != manifest: {fn}: file {dims[0]}x{dims[1]} vs manifest {pd['width']}x{pd['height']}")

        # ★ geometry: 宣言pixel_dims が「仕上がり+塗り足し」の正解pxと一致するか（塗り足し抜けを検出）
        if sm.get("w") and sm.get("h") and pd.get("width") and pd.get("height"):
            ew, eh = expected_px(sm["w"], bleed, dpi), expected_px(sm["h"], bleed, dpi)
            if abs(pd["width"]-ew) > 1 or abs(pd["height"]-eh) > 1:
                errors.append(f"GEOMETRY mismatch: {fn}: pixel_dims {pd['width']}x{pd['height']} but {sm['w']}x{sm['h']}mm + {bleed}mm bleed @{dpi}dpi = {ew}x{eh}px (塗り足し抜け?)")

        # PDF は mm で照合
        if ext == "pdf" and sm.get("w") and sm.get("h"):
            pm = pdf_size_mm(fn)
            if pm:
                fw, fh = sm["w"]+2*bleed, sm["h"]+2*bleed
                if abs(pm[0]-fw) > 1 or abs(pm[1]-fh) > 1:
                    errors.append(f"PDF size mismatch: {fn}: {pm[0]:.1f}x{pm[1]:.1f}mm vs expected {fw}x{fh}mm")
            else:
                errors.append(f"PDF MediaBox not found (寸法未検証): {fn}")

        # bleed 最小
        if bleed < vmin:
            errors.append(f"bleed too small: {fn}: {bleed}mm < vendor min {vmin}mm")

        # color profile
        cp = str(a.get("color_profile", "")).lower()
        if cp and cp not in ALLOWED_PROFILE:
            errors.append(f"color profile not allowed: {fn}: {cp}")
        # format × profile 整合（PNGはCMYK不可 等）
        if cp and ext in FORMAT_PROFILE and cp not in FORMAT_PROFILE[ext]:
            errors.append(f"format/profile mismatch: {fn}: {ext} は {cp} 不可")

    if errors:
        print("POD PREFLIGHT FAILED:")
        for e in errors:
            print("  -", e)
        sys.exit(1)
    print(f"POD PREFLIGHT OK - {len(assets)} asset(s) validated (sha256 / dims / geometry+bleed / color / format).")

if __name__ == "__main__":
    main()
