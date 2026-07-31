"""线性混合模型遗传分析：y ~ (1|Clone) + Numb（对齐 VariationAnalysis.R）。"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

TRAIT_FIELD_MAP: dict[str, str] = {
    "树高": "height_m",
    "冠幅": "crown_major_m",
    "树冠面积": "canopy_area_m2",
    "体积": "volume_m3",
    "height_m": "height_m",
    "crown_major_m": "crown_major_m",
    "canopy_area_m2": "canopy_area_m2",
    "volume_m3": "volume_m3",
}

TRAIT_UNIT: dict[str, str] = {
    "height_m": "m",
    "crown_major_m": "m",
    "canopy_area_m2": "m²",
    "volume_m3": "m³",
}


def resolve_trait_field(trait: str) -> str:
    key = (trait or "").strip()
    field = TRAIT_FIELD_MAP.get(key)
    if not field:
        raise ValueError(f"不支持的性状: {trait}（可选: 树高/冠幅/树冠面积/体积）")
    return field


def _to_float(v: Any) -> float | None:
    if v is None:
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(x):
        return None
    return x


def build_analysis_frame(rows: list[dict], trait_field: str) -> pd.DataFrame:
    """筛选 matched + Clone/Numb/性状齐全的行。"""
    records: list[dict] = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        # 仅使用已点落框匹配的行；clone_trees 行若无该字段则看 Clone 是否存在
        if "matched_csv" in r and not r.get("matched_csv"):
            continue
        clone = r.get("Clone")
        numb = r.get("Numb")
        y = _to_float(r.get(trait_field))
        if clone is None or numb is None or y is None:
            continue
        if isinstance(numb, (int, float)) and not isinstance(numb, bool):
            numb_s = str(int(numb))
        else:
            numb_s = str(numb)
        records.append({"Clone": str(clone), "Numb": numb_s, "y": y})
    if not records:
        return pd.DataFrame(columns=["Clone", "Numb", "y"])
    return pd.DataFrame(records)


def _heritability_desc(h2: float) -> str:
    if h2 < 0.2:
        return "该性状受较弱遗传控制"
    if h2 < 0.5:
        return "该性状受中等强度遗传控制"
    return "该性状受较强遗传控制"


def _gain_desc(gain_pct: float) -> str:
    a = abs(gain_pct)
    if a < 3:
        return "选择效果: 遗传增益较小"
    if a < 10:
        return "选择效果: 中等遗传增益"
    return "选择效果: 较高遗传增益"


def fit_lmm_clone_numb(
    df: pd.DataFrame,
    *,
    selection_intensity: float = 10.0,
    trait_field: str = "height_m",
) -> dict[str, Any]:
    """
    拟合 MixedLM: y ~ C(Numb) + 随机截距 Clone。
    返回遗传力、BLUP、增益等。
    """
    from statsmodels.regression.mixed_linear_model import MixedLM

    log: list[str] = [
        "正在加载表型数据...",
        f"有效观测 {len(df)} 条，无性系数 {df['Clone'].nunique()}，重复水平数 {df['Numb'].nunique()}",
        "正在构建混合线性模型: y ~ (1|Clone) + Numb ...",
    ]

    if len(df) < 4:
        raise ValueError("有效观测过少（至少需要 4 条），无法拟合混合模型")
    if df["Clone"].nunique() < 2:
        raise ValueError("无性系数不足 2，无法估计遗传方差")

    y_mean = float(df["y"].mean())
    # 固定效应 Numb；随机效应 Clone（随机截距）
    # 若 Numb 仅 1 水平，退化为仅随机截距
    n_numb = int(df["Numb"].nunique())
    try:
        if n_numb >= 2:
            model = MixedLM.from_formula("y ~ C(Numb)", groups="Clone", data=df)
        else:
            log.append("警告: Numb 仅 1 个水平，固定效应退化为截距")
            model = MixedLM.from_formula("y ~ 1", groups="Clone", data=df)
        result = model.fit(reml=True, method="lbfgs")
    except Exception as e:
        raise RuntimeError(f"混合模型拟合失败: {e}") from e

    log.append("正在估计方差组分...")
    # statsmodels: cov_re 为随机效应协方差；scale 为残差方差
    try:
        sigma_g = float(np.asarray(result.cov_re).reshape(-1)[0])
    except Exception:
        sigma_g = float(getattr(result, "cov_re", 0.0) or 0.0)
    sigma_e = float(result.scale)
    if sigma_g < 0:
        sigma_g = 0.0
    if sigma_e < 0:
        sigma_e = 0.0
    denom = sigma_g + sigma_e
    h2 = float(sigma_g / denom) if denom > 1e-12 else 0.0

    log.append("正在计算遗传力...")
    log.append(f"H² = {h2:.4f}（σg²={sigma_g:.6g}, σe²={sigma_e:.6g}）")

    # BLUP = 随机效应（Clone）
    log.append("正在估计无性系育种值 (BLUP)...")
    re = result.random_effects
    blup_rows: list[dict[str, Any]] = []
    for clone_id, eff in re.items():
        try:
            bv = float(np.asarray(eff).reshape(-1)[0])
        except Exception:
            bv = float(eff) if isinstance(eff, (int, float)) else 0.0
        n_obs = int((df["Clone"] == str(clone_id)).sum())
        blup_rows.append(
            {
                "clone": str(clone_id),
                "blup": bv,
                "n_obs": n_obs,
            }
        )
    blup_rows.sort(key=lambda r: r["blup"], reverse=True)
    for i, row in enumerate(blup_rows, start=1):
        row["rank"] = i

    blup_vals = np.array([r["blup"] for r in blup_rows], dtype=float)
    mean_bv = float(blup_vals.mean()) if len(blup_vals) else 0.0
    std_bv = float(blup_vals.std(ddof=1)) if len(blup_vals) > 1 else 0.0
    max_bv = float(blup_vals.max()) if len(blup_vals) else 0.0
    min_bv = float(blup_vals.min()) if len(blup_vals) else 0.0

    # 遗传变异系数
    cv_g = float(math.sqrt(sigma_g) / y_mean) if abs(y_mean) > 1e-12 and sigma_g > 0 else 0.0

    # 遗传增益：按 BLUP 取 top intensity% 无性系对应观测均值 vs 全体均值
    intensity = max(1.0, min(100.0, float(selection_intensity)))
    n_sel = max(1, int(math.ceil(len(blup_rows) * intensity / 100.0)))
    selected_clones = {r["clone"] for r in blup_rows[:n_sel]}
    sel_mask = df["Clone"].isin(selected_clones)
    sel_mean = float(df.loc[sel_mask, "y"].mean()) if sel_mask.any() else y_mean
    response_abs = sel_mean - y_mean
    gain_pct = float(response_abs / y_mean * 100.0) if abs(y_mean) > 1e-12 else 0.0

    total_var = sigma_g + sigma_e
    genetic_var_pct = float(sigma_g / total_var * 100.0) if total_var > 1e-12 else 0.0
    residual_var_pct = float(sigma_e / total_var * 100.0) if total_var > 1e-12 else 0.0
    # 模型无独立环境方差项；用 0 占位以兼容前端三块展示，或把固定效应解释方差近似为环境
    env_var_pct = 0.0

    unit = TRAIT_UNIT.get(trait_field, "")
    log.append("分析完成！")

    return {
        "ok": True,
        "model": "线性混合模型",
        "formula": "y ~ (1|Clone) + Numb",
        "trait_field": trait_field,
        "n_obs": int(len(df)),
        "n_clones": int(df["Clone"].nunique()),
        "n_numb_levels": n_numb,
        "y_mean": y_mean,
        "sigma_g": sigma_g,
        "sigma_e": sigma_e,
        "heritability": h2,
        "heritability_display": f"{h2:.3f}",
        "heritability_desc": _heritability_desc(h2),
        "cv_g": cv_g,
        "genetic_var_pct": genetic_var_pct,
        "env_var_pct": env_var_pct,
        "residual_var_pct": residual_var_pct,
        "selection_intensity": intensity,
        "n_selected_clones": n_sel,
        "selected_mean": sel_mean,
        "genetic_gain_pct": gain_pct,
        "genetic_gain_display": f"{gain_pct:.2f}%",
        "genetic_gain_desc": _gain_desc(gain_pct),
        "response": response_abs,
        "response_display": f"{response_abs:.3f} {unit}".strip(),
        "response_desc": f"育种进展: 入选无性系均值相对群体提升 {response_abs:.3f} {unit}".strip(),
        "bv_stats": {
            "mean": mean_bv,
            "std": std_bv,
            "max": max_bv,
            "min": min_bv,
        },
        "blup_table": blup_rows,
        "log": log,
    }


def run_genetic_analysis(
    rows: list[dict],
    *,
    trait: str,
    selection_intensity: float = 10.0,
) -> dict[str, Any]:
    field = resolve_trait_field(trait)
    df = build_analysis_frame(rows, field)
    if df.empty:
        raise ValueError("没有可用于遗传分析的数据（需已完成 CSV 点落框合并且性状非空）")
    return fit_lmm_clone_numb(df, selection_intensity=selection_intensity, trait_field=field)
