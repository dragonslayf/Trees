"""遗传分析 API：线性混合模型 Clone 随机 + Numb 固定。"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Callable

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from algorithms.genetic_lmm import TRAIT_FIELD_MAP, resolve_trait_field, run_genetic_analysis
from storage.workspace_files import read_upload_manifest, segmentation_result_dir


def _f(v: Any) -> float | None:
    if v is None:
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(x):
        return None
    return x


def _load_centers(data_dir: Path, dom_filename: str) -> list[dict]:
    stem = Path(dom_filename).stem
    whole_json = segmentation_result_dir(data_dir) / f"{stem}_whole_centers.json"
    if not whole_json.is_file():
        raise HTTPException(
            status_code=404,
            detail=f"未找到整图 JSON: {whole_json.name}，请先完成树木分割",
        )
    try:
        payload = json.loads(whole_json.read_text(encoding="utf-8"))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"读取整图 JSON 失败: {e}") from e
    centers = payload.get("centers") if isinstance(payload, dict) else None
    if not isinstance(centers, list):
        raise HTTPException(status_code=500, detail="整图 JSON 缺少 centers 列表")
    return [c for c in centers if isinstance(c, dict)]


def build_genetic_rows(centers: list[dict]) -> list[dict]:
    """从表型/合并字段组装遗传分析行。"""
    rows: list[dict] = []
    for i, c in enumerate(centers):
        matched = bool(c.get("matched_csv"))
        clone = c.get("Clone")
        numb = c.get("Numb")
        csv_h = _f(c.get("csv_height_m"))
        crown_major = _f(c.get("crown_major_m"))
        if crown_major is None:
            crown_major = _f(c.get("csv_crown_m"))
        canopy = _f(c.get("mask_area_m2"))
        if canopy is None:
            canopy = _f(c.get("csv_area_m2"))
        height = csv_h  # 遗传分析优先地面实测树高
        volume = (
            float(canopy) * float(height) * 0.6
            if canopy is not None and height is not None
            else None
        )
        rows.append(
            {
                "index": c.get("index", i),
                "matched_csv": matched,
                "Clone": clone,
                "Numb": numb,
                "height_m": height,
                "crown_major_m": crown_major,
                "canopy_area_m2": canopy,
                "volume_m3": volume,
                "csv_tree_id": c.get("csv_tree_id"),
            }
        )
    return rows


def _dataset_summary(rows: list[dict]) -> dict[str, Any]:
    matched = [r for r in rows if r.get("matched_csv") and r.get("Clone") is not None]
    clones = {str(r["Clone"]) for r in matched}
    trait_counts: dict[str, int] = {}
    for label, field in (
        ("树高", "height_m"),
        ("冠幅", "crown_major_m"),
        ("树冠面积", "canopy_area_m2"),
        ("体积", "volume_m3"),
    ):
        trait_counts[label] = sum(
            1
            for r in matched
            if r.get("Numb") is not None and _f(r.get(field)) is not None
        )
    return {
        "total_centers": len(rows),
        "matched": len(matched),
        "clone_count": len(clones),
        "trait_counts": trait_counts,
        "ready": len(matched) > 0,
    }


class GeneticRunBody(BaseModel):
    dom_filename: str = Field(..., min_length=1)
    trait: str = Field(default="树高")
    selection_intensity: float = Field(default=10.0, ge=1.0, le=100.0)
    data_dir: str | None = None


def create_genetic_router(*, resolve_data_dir: Callable[[str | None], Path]) -> APIRouter:
    router = APIRouter()

    @router.get("/api/genetic/dataset")
    def genetic_dataset(
        dom_filename: str | None = None,
        data_dir: str | None = None,
    ):
        use_data_dir = resolve_data_dir(data_dir)
        use_dom = (dom_filename or "").strip()
        if not use_dom:
            manifest = read_upload_manifest(use_data_dir)
            use_dom = (manifest.get("dom") or "").strip()
        if not use_dom:
            raise HTTPException(status_code=400, detail="缺少 dom_filename")
        centers = _load_centers(use_data_dir, use_dom)
        rows = build_genetic_rows(centers)
        summary = _dataset_summary(rows)
        has_csv = bool(read_upload_manifest(use_data_dir).get("csv"))
        return {
            "ok": True,
            "data_dir": str(use_data_dir),
            "dom_filename": use_dom,
            "has_csv": has_csv,
            "supported_traits": ["树高", "冠幅", "树冠面积", "体积"],
            "model": "线性混合模型",
            "fixed_effect": "重复",
            "formula": "y ~ (1|Clone) + Numb",
            **summary,
        }

    @router.post("/api/genetic/run")
    def genetic_run(body: GeneticRunBody):
        use_data_dir = resolve_data_dir(body.data_dir)
        use_dom = body.dom_filename.strip()
        if not use_dom:
            raise HTTPException(status_code=400, detail="缺少 dom_filename")

        try:
            resolve_trait_field(body.trait)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e

        centers = _load_centers(use_data_dir, use_dom)
        rows = build_genetic_rows(centers)
        summary = _dataset_summary(rows)
        if not summary["ready"]:
            raise HTTPException(
                status_code=400,
                detail="请先上传经纬度 CSV 并完成树木分割（自动点落框合并无性系）",
            )

        try:
            result = run_genetic_analysis(
                rows,
                trait=body.trait,
                selection_intensity=body.selection_intensity,
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        except RuntimeError as e:
            raise HTTPException(status_code=500, detail=str(e)) from e

        return {
            **result,
            "data_dir": str(use_data_dir),
            "dom_filename": use_dom,
            "dataset": summary,
            "trait": body.trait,
        }

    return router


# re-export for tests / reuse
__all__ = ["create_genetic_router", "build_genetic_rows", "TRAIT_FIELD_MAP"]
