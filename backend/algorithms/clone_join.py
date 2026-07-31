"""经纬度 CSV 点落入分割框，合并无性系（attri → Clone）并生成 Numb。"""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path
from typing import Any


def _f(v: Any) -> float | None:
    if v is None:
        return None
    s = str(v).strip()
    if not s:
        return None
    try:
        x = float(s)
    except (TypeError, ValueError):
        return None
    if x != x:  # NaN
        return None
    return x


def _col(row: dict[str, str], *names: str) -> str | None:
    lower = {k.strip().lower(): k for k in row}
    for n in names:
        k = lower.get(n.lower())
        if k is not None:
            val = row.get(k)
            if val is not None and str(val).strip() != "":
                return str(val).strip()
    return None


def _point_in_bbox_lonlat(lon: float, lat: float, bbox: list[float]) -> bool:
    if len(bbox) < 4:
        return False
    lon1, lat1, lon2, lat2 = (float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3]))
    lo_min, lo_max = (lon1, lon2) if lon1 <= lon2 else (lon2, lon1)
    la_min, la_max = (lat1, lat2) if lat1 <= lat2 else (lat2, lat1)
    return lo_min <= lon <= lo_max and la_min <= lat <= la_max


def _clear_clone_fields(c: dict) -> None:
    for k in (
        "Clone",
        "Numb",
        "matched_csv",
        "csv_tree_id",
        "csv_height_m",
        "csv_dbh_m",
        "csv_crown_m",
        "csv_area_m2",
        "csv_lon",
        "csv_lat",
    ):
        c.pop(k, None)


def load_latlon_csv(csv_path: Path) -> list[dict[str, Any]]:
    """解析经纬度 CSV，返回点列表。"""
    text = csv_path.read_text(encoding="utf-8-sig")
    reader = csv.DictReader(text.splitlines())
    points: list[dict[str, Any]] = []
    for row in reader:
        if not isinstance(row, dict):
            continue
        lon = _f(_col(row, "Longitude", "lon", "经度"))
        lat = _f(_col(row, "Latitude", "lat", "纬度"))
        if lon is None or lat is None:
            continue
        attri = _col(row, "attri", "Clone", "clone")
        tree_id = _col(row, "TreeID", "tree_id", "FID")
        points.append(
            {
                "lon": lon,
                "lat": lat,
                "attri": attri,
                "tree_id": tree_id,
                "height_m": _f(_col(row, "TreeHeight", "height", "树高")),
                "dbh_m": _f(_col(row, "DBH_metre_", "DBH", "dbh")),
                "crown_m": _f(_col(row, "CrownDiame", "CrownDiameter", "crown")),
                "area_m2": _f(_col(row, "CrownArea_", "CrownArea", "area")),
            }
        )
    return points


def join_csv_to_centers(
    centers: list[dict],
    points: list[dict[str, Any]],
) -> dict[str, Any]:
    """
    将 CSV 点按 bbox_lonlat 落入第一个匹配框；attri → Clone；
    按 Clone 分组、TreeID 排序后组内生成 Numb。
    就地更新 centers，返回统计与 matched 行。
    """
    for c in centers:
        if isinstance(c, dict):
            _clear_clone_fields(c)

    unmatched_csv = 0
    for pt in points:
        lon = float(pt["lon"])
        lat = float(pt["lat"])
        matched_idx: int | None = None
        for i, c in enumerate(centers):
            if not isinstance(c, dict):
                continue
            bbox = c.get("bbox_lonlat")
            if not isinstance(bbox, (list, tuple)) or len(bbox) < 4:
                continue
            try:
                bb = [float(x) for x in bbox[:4]]
            except (TypeError, ValueError):
                continue
            if _point_in_bbox_lonlat(lon, lat, bb):
                matched_idx = i
                break
        if matched_idx is None:
            unmatched_csv += 1
            continue
        c = centers[matched_idx]
        # 已匹配过的框不再覆盖（对齐 R：写入 first match 后该框已有值）
        if c.get("matched_csv"):
            unmatched_csv += 1
            continue
        clone_raw = pt.get("attri")
        if clone_raw is None:
            unmatched_csv += 1
            continue
        try:
            clone_val: Any = int(float(str(clone_raw)))
        except (TypeError, ValueError):
            clone_val = str(clone_raw)

        c["Clone"] = clone_val
        c["matched_csv"] = True
        c["csv_tree_id"] = pt.get("tree_id")
        c["csv_height_m"] = pt.get("height_m")
        c["csv_dbh_m"] = pt.get("dbh_m")
        c["csv_crown_m"] = pt.get("crown_m")
        c["csv_area_m2"] = pt.get("area_m2")
        c["csv_lon"] = lon
        c["csv_lat"] = lat

    # Numb：按 Clone 分组，TreeID 排序，组内 1..n
    by_clone: dict[Any, list[dict]] = defaultdict(list)
    for c in centers:
        if not isinstance(c, dict) or not c.get("matched_csv"):
            continue
        by_clone[c.get("Clone")].append(c)

    def _tree_id_key(c: dict) -> tuple:
        tid = c.get("csv_tree_id")
        if tid is None:
            return (1, 0, "")
        try:
            return (0, int(float(str(tid))), "")
        except (TypeError, ValueError):
            return (1, 0, str(tid))

    for _clone, group in by_clone.items():
        group.sort(key=_tree_id_key)
        for n, c in enumerate(group, start=1):
            c["Numb"] = n

    matched_rows: list[dict] = []
    for c in centers:
        if not isinstance(c, dict) or not c.get("matched_csv"):
            continue
        matched_rows.append(
            {
                "index": c.get("index"),
                "Clone": c.get("Clone"),
                "Numb": c.get("Numb"),
                "csv_tree_id": c.get("csv_tree_id"),
                "csv_height_m": c.get("csv_height_m"),
                "csv_dbh_m": c.get("csv_dbh_m"),
                "csv_crown_m": c.get("csv_crown_m"),
                "csv_area_m2": c.get("csv_area_m2"),
                "csv_lon": c.get("csv_lon"),
                "csv_lat": c.get("csv_lat"),
                "lon": c.get("lon"),
                "lat": c.get("lat"),
                "crown_major_m": c.get("crown_major_m"),
                "crown_minor_m": c.get("crown_minor_m"),
                "mask_area_m2": c.get("mask_area_m2"),
                "bbox_lonlat": c.get("bbox_lonlat"),
            }
        )

    return {
        "matched": len(matched_rows),
        "unmatched_csv": unmatched_csv,
        "total_centers": len([c for c in centers if isinstance(c, dict)]),
        "total_csv_points": len(points),
        "clone_count": len(by_clone),
        "rows": matched_rows,
    }


def run_clone_join(
    *,
    data_dir: Path,
    dom_filename: str,
    csv_filename: str | None = None,
) -> dict[str, Any]:
    """
    读取 whole_centers + CSV，写回 whole_centers，并写出 ``{stem}_clone_trees.json``。

    返回统计字典；失败时抛出异常（调用方可捕获并跳过）。
    """
    from storage.workspace_files import read_upload_manifest, segmentation_result_dir

    use_data_dir = Path(data_dir)
    stem = Path(dom_filename).stem
    seg_dir = segmentation_result_dir(use_data_dir)
    whole_json = seg_dir / f"{stem}_whole_centers.json"
    if not whole_json.is_file():
        raise FileNotFoundError(f"未找到整图 JSON: {whole_json.name}")

    csv_name = (csv_filename or "").strip()
    if not csv_name:
        manifest = read_upload_manifest(use_data_dir)
        csv_name = (manifest.get("csv") or "").strip()
    if not csv_name:
        raise FileNotFoundError("未上传经纬度 CSV（upload_manifest 无 csv）")

    csv_path = use_data_dir / csv_name
    if not csv_path.is_file():
        raise FileNotFoundError(f"CSV 文件不存在: {csv_name}")

    payload = json.loads(whole_json.read_text(encoding="utf-8"))
    centers = payload.get("centers") if isinstance(payload, dict) else None
    if not isinstance(centers, list):
        raise ValueError("整图 JSON 缺少 centers 列表")

    has_bbox = any(
        isinstance(c, dict) and isinstance(c.get("bbox_lonlat"), (list, tuple))
        for c in centers
    )
    if not has_bbox:
        raise ValueError("centers 缺少 bbox_lonlat，无法点落框合并")

    points = load_latlon_csv(csv_path)
    if not points:
        raise ValueError("CSV 中无有效经纬度点")

    stats = join_csv_to_centers(centers, points)
    payload["centers"] = centers
    payload["clone_join"] = {
        "matched": stats["matched"],
        "unmatched_csv": stats["unmatched_csv"],
        "total_centers": stats["total_centers"],
        "total_csv_points": stats["total_csv_points"],
        "clone_count": stats["clone_count"],
        "csv_filename": csv_name,
    }
    whole_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    out_path = seg_dir / f"{stem}_clone_trees.json"
    out_doc = {
        "ok": True,
        "dom_filename": dom_filename,
        "csv_filename": csv_name,
        "matched": stats["matched"],
        "unmatched_csv": stats["unmatched_csv"],
        "total_centers": stats["total_centers"],
        "total_csv_points": stats["total_csv_points"],
        "clone_count": stats["clone_count"],
        "rows": stats["rows"],
    }
    out_path.write_text(json.dumps(out_doc, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "matched": stats["matched"],
        "unmatched_csv": stats["unmatched_csv"],
        "total_centers": stats["total_centers"],
        "total_csv_points": stats["total_csv_points"],
        "clone_count": stats["clone_count"],
        "clone_trees_json": str(out_path),
        "csv_filename": csv_name,
    }


def try_clone_join_after_segment(
    *,
    data_dir: Path,
    dom_filename: str,
) -> dict[str, Any]:
    """供 segment_service 调用：成功返回 clone_join 统计；跳过/失败返回 skipped 原因。"""
    try:
        return {"ok": True, **run_clone_join(data_dir=data_dir, dom_filename=dom_filename)}
    except FileNotFoundError as e:
        return {"ok": False, "skipped": True, "reason": str(e)}
    except Exception as e:
        return {"ok": False, "skipped": True, "reason": str(e)}
