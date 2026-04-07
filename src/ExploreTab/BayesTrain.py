import json
import numpy as np
import itertools
from sklearn.gaussian_process import GaussianProcessRegressor
from sklearn.gaussian_process.kernels import RBF, ConstantKernel as C, WhiteKernel
import importlib
import sys
import os
import traceback
import math
from typing import Optional

# ---------------------------
# 1) PARAMETER RANGES (from geometry.<object_type>.config)
# ---------------------------
# These will be loaded dynamically based on the first object's object_type
# found in the dataset within load_data().



import matplotlib.pyplot as plt
import numpy as np
import matplotlib.pyplot as plt
import numpy as np


import time

def log_training_run(
    log_path: str,
    num_samples: int,
    kernel_str: str,
    grid_std: np.ndarray,
    r2_train: float,
    coverage_cells: int,
    coverage_pct: int,
):
    mean_std = float(np.mean(grid_std))
    median_std = float(np.median(grid_std))
    min_std = float(np.min(grid_std))
    max_std = float(np.max(grid_std))

    timestamp = time.strftime("%Y-%m-%d %H:%M:%S")

    with open(log_path, "a", encoding="utf-8") as f:
        f.write("\n" + "=" * 60 + "\n")
        f.write(f"Training Run @ {timestamp}\n")
        f.write(f"Training samples: {num_samples}\n")
        f.write(f"Kernel: {kernel_str}\n")
        f.write(f"R² (training): {r2_train:.6f}\n")
        f.write(f"Coverage: {coverage_cells}/64 cells = {coverage_pct}%\n")
        f.write("Grid Predictive Std Summary:\n")
        f.write(f"  Mean   std: {mean_std:.6f}\n")
        f.write(f"  Median std: {median_std:.6f}\n")
        f.write(f"  Min    std: {min_std:.6f}\n")
        f.write(f"  Max    std: {max_std:.6f}\n")


def plot_uncertainty_and_occupancy(grid_norm, grid_std, X_train_norm):
    """
    grid_norm: shape (64,6), values 0.25/0.75
    grid_std:  shape (64,), predictive std for each grid point
    X_train_norm: shape (n,6), training points normalized to [0,1]
    """

    # ------------------------------
    # Uncertainty heatmap (8x8)
    # ------------------------------
    bits_g = (grid_norm > 0.5).astype(int)
    r_g = bits_g[:, 0] * 4 + bits_g[:, 1] * 2 + bits_g[:, 2]
    c_g = bits_g[:, 3] * 4 + bits_g[:, 4] * 2 + bits_g[:, 5]

    M_unc = np.full((8, 8), np.nan)
    for i, (r, c) in enumerate(zip(r_g, c_g)):
        M_unc[r, c] = grid_std[i]

    # ------------------------------
    # Training occupancy heatmap (8x8)
    # ------------------------------
    bits_t = (X_train_norm > 0.5).astype(int)
    r_t = bits_t[:, 0] * 4 + bits_t[:, 1] * 2 + bits_t[:, 2]
    c_t = bits_t[:, 3] * 4 + bits_t[:, 4] * 2 + bits_t[:, 5]

    M_occ = np.zeros((8, 8), dtype=int)
    for r, c in zip(r_t, c_t):
        M_occ[r, c] += 1

    # ------------------------------
    # Plot: two subplots
    # ------------------------------
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 7))

    # ---- Left: uncertainty ----
    im1 = ax1.imshow(M_unc, cmap="viridis", origin="lower")
    plt.colorbar(im1, ax=ax1, fraction=0.046, pad=0.04, label="Predictive Std (Uncertainty)")
    ax1.set_xticks([])
    ax1.set_yticks([])
    ax1.set_title("Uncertainty over 64 Grid Centers")

    # Annotate uncertainty values
    for r in range(8):
        for c in range(8):
            val = M_unc[r, c]
            if not np.isnan(val):
                ax1.text(c, r, f"{val:.2f}", ha="center", va="center", color="white", fontsize=9)

    # ---- Right: occupancy ----
    im2 = ax2.imshow(M_occ, cmap="Reds", origin="lower")
    plt.colorbar(im2, ax=ax2, fraction=0.046, pad=0.04, label="# Training Points")
    ax2.set_xticks([])
    ax2.set_yticks([])
    ax2.set_title("Training Point Occupancy")

    # Annotate occupancy counts
    for r in range(8):
        for c in range(8):
            count = M_occ[r, c]
            if count > 0:
                ax2.text(c, r, str(count), ha="center", va="center", color="black", fontsize=10)

    # Coverage stats
    coverage_cells = int(np.count_nonzero(M_occ > 0))
    coverage_pct = int(round(100.0 * coverage_cells / 64.0))

    ax2.text(
        0.5,
        -0.08,
        f"Coverage: {coverage_cells}/64 cells = {coverage_pct}%",
        transform=ax2.transAxes,
        ha="center",
        va="top",
        fontsize=12
    )

    plt.tight_layout()
    # Save into ExploreTab/Images
    try:
        images_dir = os.path.join("src", "ExploreTab", "Images")
        os.makedirs(images_dir, exist_ok=True)
        out_path = os.path.join(images_dir, "uncertainty_and_occupancy.png")
    except Exception:
        # Fallback to CWD if path creation fails
        out_path = "uncertainty_and_occupancy.png"
    fig.savefig(out_path, dpi=200, bbox_inches="tight")
    try:
        print(f"[BayesTrain] saved figure to {os.path.abspath(out_path)}")
    except Exception:
        pass
    plt.close(fig)
    return coverage_cells, coverage_pct


# ---------------------------
# 2) LOAD + NORMALIZE DATA
# ---------------------------
def load_data(filepath):
    print(f"[BayesTrain] load_data: filepath={os.path.abspath(filepath)}")
    with open(filepath, "r", encoding="utf-8") as f:
        data = json.load(f)

    X, y = [], []

    # Detect object type from first valid item
    ot = None
    for obj in data:
        t = obj.get("object_type")
        if t:
            ot = t
            break
    ot_lower = (ot or "Vase").lower()
    print(f"[BayesTrain] detected object_type={ot_lower}")

    # Load slider config for this object type
    try:
        mod = importlib.import_module(f"geometry.{ot_lower}.config")
        print("[BayesTrain] using import path: geometry")
    except ModuleNotFoundError:
        mod = importlib.import_module(f"src.geometry.{ot_lower}.config")
        print("[BayesTrain] using import path: src.geometry")
    slider = getattr(mod, f"{ot_lower}SliderConfig")()
    ordered_keys = [name for name, _rng, _default in slider]
    bounds = {name: rng for name, rng, _default in slider}
    print(f"[BayesTrain] slider keys: {ordered_keys}")

    for obj in data:
        if obj.get("object_type", "").lower() != ot_lower:
            continue

        rating = obj.get("Rating")
        if rating is None:
            continue

        params = obj["parameters"]
        row = []
        for key in ordered_keys:
            mn, mx = bounds[key]
            v = params[key]
            row.append((v - mn) / (mx - mn))  # normalize to [0, 1]

        X.append(row)
        y.append(rating)

    X_arr = np.array(X, dtype=float)
    y_arr = np.array(y, dtype=float)
    print(f"[BayesTrain] dataset sizes: X={X_arr.shape}, y={y_arr.shape}")
    if y_arr.size > 0:
        print(f"[BayesTrain] y stats: min={float(np.min(y_arr)):.4f}, max={float(np.max(y_arr)):.4f}, mean={float(np.mean(y_arr)):.4f}")
    else:
        print("[BayesTrain] WARNING: no training samples found")
    return X_arr, y_arr


# ---------------------------
# Helper: slider config (names + bounds) from data file
# ---------------------------
def get_slider_config_for_file(filepath: str):
    with open(filepath, "r", encoding="utf-8") as f:
        data = json.load(f)
    ot = None
    for obj in data:
        t = obj.get("object_type")
        if t:
            ot = t
            break
    ot_lower = (ot or "Vase").lower()
    try:
        mod = importlib.import_module(f"geometry.{ot_lower}.config")
    except ModuleNotFoundError:
        mod = importlib.import_module(f"src.geometry.{ot_lower}.config")
    slider = getattr(mod, f"{ot_lower}SliderConfig")()
    ordered_keys = [name for name, _rng, _default in slider]
    bounds = {name: rng for name, rng, _default in slider}
    return ordered_keys, bounds


# ---------------------------
# 3) TRAIN BAYESIAN MODEL
# ---------------------------
def train_bayesian_gp(X, y):
    kernel = (
        C(1.0, (1e-3, 1e3)) *
        RBF(length_scale=np.ones(6), length_scale_bounds=(1e-2, 2)) +
        WhiteKernel(noise_level=1e-2, noise_level_bounds=(1e-6, 1e0))
    )

    model = GaussianProcessRegressor(
        kernel=kernel,
        normalize_y=True,
        n_restarts_optimizer=5,
        random_state=0
    )

    model.fit(X, y)
    print("Trained kernel:", model.kernel_)
    return model


def run_bayes_train(data_path: str):
    print(f"[BayesTrain] run_bayes_train: start, cwd={os.getcwd()}")
    print(f"[BayesTrain] data_path={os.path.abspath(data_path)}")
    # Load and normalize data
    X, y = load_data(data_path)
    if len(y) == 0:
        print("[BayesTrain] ERROR: zero samples; aborting training")
        raise ValueError("No samples available for training")
    # Train model
    model = train_bayesian_gp(X, y)
    # Training metrics
    y_pred, y_std = model.predict(X, return_std=True)
    r2_train = model.score(X, y)
    print("R² (training):", r2_train)
    # 64-point grid in normalized space
    grid_norm = np.asarray(list(itertools.product([0.25, 0.75], repeat=6)), dtype=float)
    grid_mu, grid_std = model.predict(grid_norm, return_std=True)

    # Report most uncertain grid cells (highest predictive std)
    try:
        top_k = 3
        top_indices = np.argsort(-grid_std)[:top_k]
        bits_sel = (grid_norm[top_indices] > 0.5).astype(int)
        rows_sel = bits_sel[:, 0] * 4 + bits_sel[:, 1] * 2 + bits_sel[:, 2]
        cols_sel = bits_sel[:, 3] * 4 + bits_sel[:, 4] * 2 + bits_sel[:, 5]
        print("\nTop-uncertainty grid cells:")
        for rank, idx in enumerate(top_indices, start=1):
            b = bits_sel[rank - 1].tolist()
            r = int(rows_sel[rank - 1])
            c = int(cols_sel[rank - 1])
            std_val = float(grid_std[idx])
            print(f"#{rank:02d} idx={int(idx):02d}  cell=({r},{c})  std={std_val:.6f}  bits={b}  norm={grid_norm[idx].tolist()}")
        # Also print per-parameter real ranges for these cells
        try:
            ordered_keys, bounds = get_slider_config_for_file(data_path)
            print("\nParameter ranges for top-uncertainty cells (real units):")
            for rank, idx in enumerate(top_indices, start=1):
                print(f"  Cell #{rank:02d}:")
                for dim, key in enumerate(ordered_keys):
                    bit = int(bits_sel[rank - 1][dim])
                    lo_n, hi_n = (0.0, 0.5) if bit == 0 else (0.5, 1.0)
                    mn, mx = bounds[key]
                    real_lo = float(mn + lo_n * (mx - mn))
                    real_hi = float(mn + hi_n * (mx - mn))
                    print(f"    - {key}: [{real_lo:.6f}, {real_hi:.6f}]")
        except Exception:
            pass
    except Exception:
        pass
    # Plot/save and compute coverage
    coverage_cells, coverage_pct = plot_uncertainty_and_occupancy(grid_norm, grid_std, X)
    # Log
    try:
        log_dir = os.path.join("src", "ExploreTab")
        os.makedirs(log_dir, exist_ok=True)
        log_path = os.path.join(log_dir, "logger.txt")
    except Exception:
        log_path = "logger.txt"
    abs_log_path = os.path.abspath(log_path)
    print(f"[BayesTrain] writing log to {abs_log_path}")
    log_training_run(
        log_path=log_path,
        num_samples=len(y),
        kernel_str=str(model.kernel_),
        grid_std=grid_std,
        r2_train=r2_train,
        coverage_cells=coverage_cells,
        coverage_pct=coverage_pct,
    )
    print(f"\nLogged training run to {abs_log_path} ✅")
    # Summary
    print("\nGrid uncertainty summary:")
    print("Mean std:", np.mean(grid_std))
    print("Median std:", np.median(grid_std))
    print("Min std:", np.min(grid_std))
    print("Max std:", np.max(grid_std))

    # Append designs at the midpoints of the most-uncertain grid cells
    try:
        # Determine top indices (first is most uncertain)
        all_top_indices = np.argsort(-grid_std)
        idx_top = int(all_top_indices[0])

        ordered_keys, bounds = get_slider_config_for_file(data_path)

        # Read existing designs and determine object_type
        with open(data_path, "r", encoding="utf-8") as f:
            designs = json.load(f)
        object_type = None
        for obj in designs:
            t = obj.get("object_type")
            if t:
                object_type = t
                break
        object_type = object_type or "Vase"

        # Build up to 5 designs total: 1 (already done previously) + 4 more requested now.
        # Here we append 4 more in addition to the first one, for a total of 5 from top-uncertainty cells.
        indices_to_append = [idx_top]
        for i in range(1, min(5, len(all_top_indices))):
            indices_to_append.append(int(all_top_indices[i]))

        appended_names = []
        for idx_sel in indices_to_append:
            bits_sel = (grid_norm[idx_sel] > 0.5).astype(int)
            params = {}
            explore_param_min = {}
            explore_param_max = {}
            for dim, key in enumerate(ordered_keys):
                bit = int(bits_sel[dim])
                center_n = 0.25 if bit == 0 else 0.75
                lo_n, hi_n = (0.0, 0.5) if bit == 0 else (0.5, 1.0)
                mn, mx = bounds[key]
                params[key] = float(mn + center_n * (mx - mn))
                explore_param_min[key] = float(mn + lo_n * (mx - mn))
                explore_param_max[key] = float(mn + hi_n * (mx - mn))

            # Choose a name: next letter if possible, else B2_###
            try:
                next_char = chr(ord('A') + len(designs))
                name = next_char if 'A' <= next_char <= 'Z' else f"B2_{len(designs)+1:03d}"
            except Exception:
                name = f"B2_{len(designs)+1:03d}"

            new_design = {
                "Name": name,
                "object_type": object_type,
                "type": "explore",
                "Rating": None,
                "parameters": params,
                "explore_param_min": explore_param_min,
                "explore_param_max": explore_param_max,
            }
            designs.append(new_design)
            appended_names.append(name)

        with open(data_path, "w", encoding="utf-8") as f:
            json.dump(designs, f, indent=2)
            f.write("\n")
        if appended_names:
            print(f"[BayesTrain] Appended {len(appended_names)} 'explore' design(s) to {os.path.abspath(data_path)}: {', '.join(appended_names)}")
    except Exception as e:
        print(f"[BayesTrain] Failed to append design from uncertainty cell: {e}")

    # Append one POI (Probability of Improvement) design selected from grid centers
    try:
        # Compute PI against best observed training target
        y_star = float(np.max(y))
        xi = 0.0
        z = np.zeros_like(grid_mu, dtype=float)
        mask = grid_std > 1e-12
        z[mask] = (grid_mu[mask] - y_star - xi) / grid_std[mask]
        # Standard normal CDF via erf
        pi = 0.5 * (1.0 + (2.0 / math.sqrt(math.pi)) * 0)  # placeholder to keep shape
        # Compute Phi(z) using erf
        # Phi(z) = 0.5 * (1 + erf(z / sqrt(2)))
        pi = 0.5 * (1.0 + np.vectorize(math.erf)(z / math.sqrt(2.0)))
        # Where std ~ 0, set PI to 0
        pi[~mask] = 0.0
        idx_poi = int(np.argmax(pi))

        ordered_keys, bounds = get_slider_config_for_file(data_path)
        bits_poi = (grid_norm[idx_poi] > 0.5).astype(int)
        params_poi = {}
        for dim, key in enumerate(ordered_keys):
            bit = int(bits_poi[dim])
            center_n = 0.25 if bit == 0 else 0.75
            mn, mx = bounds[key]
            params_poi[key] = float(mn + center_n * (mx - mn))

        # Load designs to get object_type and assign a name
        with open(data_path, "r", encoding="utf-8") as f:
            designs = json.load(f)
        object_type = None
        for obj in designs:
            t = obj.get("object_type")
            if t:
                object_type = t
                break
        object_type = object_type or "Vase"
        try:
            next_char = chr(ord('A') + len(designs))
            name_poi = next_char if 'A' <= next_char <= 'Z' else f"B2_{len(designs)+1:03d}"
        except Exception:
            name_poi = f"B2_{len(designs)+1:03d}"

        poi_design = {
            "Name": name_poi,
            "object_type": object_type,
            "type": "poi",
            "Rating": None,
            "parameters": params_poi,
        }
        designs.append(poi_design)
        with open(data_path, "w", encoding="utf-8") as f:
            json.dump(designs, f, indent=2)
            f.write("\n")
        print(f"[BayesTrain] Appended 1 'poi' design to {os.path.abspath(data_path)} as '{name_poi}'.")
    except Exception as e:
        print(f"[BayesTrain] Failed to append POI design: {e}")

    # Append a second POI design with a distance-diversity penalty
    try:
        # Load current designs and bounds to compute normalized existing points
        ordered_keys, bounds = get_slider_config_for_file(data_path)
        with open(data_path, "r", encoding="utf-8") as f:
            designs = json.load(f)
        X_exist_norm = []
        for d in designs:
            params = d.get("parameters", {})
            row = []
            ok = True
            for key in ordered_keys:
                if key not in params:
                    ok = False
                    break
                mn, mx = bounds[key]
                v = params[key]
                row.append((v - mn) / (mx - mn))
            if ok:
                X_exist_norm.append(row)
        X_exist_norm = np.array(X_exist_norm, dtype=float) if X_exist_norm else np.zeros((0, len(ordered_keys)))

        # Recompute PI if needed
        y_star = float(np.max(y))
        xi = 0.0
        z = np.zeros_like(grid_mu, dtype=float)
        mask = grid_std > 1e-12
        z[mask] = (grid_mu[mask] - y_star - xi) / grid_std[mask]
        pi = 0.5 * (1.0 + np.vectorize(math.erf)(z / math.sqrt(2.0)))
        pi[~mask] = 0.0

        # Diversity score: favor candidates far from existing normalized points
        # Load distance weight from config (fallback to 0.2)
        try:
            conf_path = os.path.join("src", "ExploreTab", "Configuration.JSON")
            with open(conf_path, "r", encoding="utf-8") as cf:
                conf = json.load(cf)
            lambda_div = float(conf.get("Bayesian", {}).get("poi_distance_weight", 0.2))
        except Exception:
            lambda_div = 0.2
        scores = pi.copy()
        if X_exist_norm.shape[0] > 0:
            for i in range(grid_norm.shape[0]):
                cand = grid_norm[i]
                dists = np.linalg.norm(X_exist_norm - cand, axis=1)
                min_dist = float(np.min(dists)) if dists.size > 0 else 0.0
                d_norm = min_dist / math.sqrt(len(ordered_keys))  # normalize to [0,1]
                scores[i] = pi[i] + lambda_div * d_norm
        else:
            # No existing points, use PI only
            scores = pi

        # Avoid picking an identical candidate as the previous POI (if known)
        try:
            prev_idx = int(idx_poi)
            scores[prev_idx] = -1e9
        except Exception:
            pass

        idx_poi2 = int(np.argmax(scores))

        bits_poi2 = (grid_norm[idx_poi2] > 0.5).astype(int)
        params_poi2 = {}
        for dim, key in enumerate(ordered_keys):
            bit = int(bits_poi2[dim])
            center_n = 0.25 if bit == 0 else 0.75
            mn, mx = bounds[key]
            params_poi2[key] = float(mn + center_n * (mx - mn))

        object_type = None
        for obj in designs:
            t = obj.get("object_type")
            if t:
                object_type = t
                break
        object_type = object_type or "Vase"
        try:
            next_char = chr(ord('A') + len(designs))
            name_poi2 = next_char if 'A' <= next_char <= 'Z' else f"B2_{len(designs)+1:03d}"
        except Exception:
            name_poi2 = f"B2_{len(designs)+1:03d}"

        poi_design2 = {
            "Name": name_poi2,
            "object_type": object_type,
            "type": "poi",
            "Rating": None,
            "parameters": params_poi2,
        }
        designs.append(poi_design2)
        with open(data_path, "w", encoding="utf-8") as f:
            json.dump(designs, f, indent=2)
            f.write("\n")
        print(f"[BayesTrain] Appended 1 additional 'poi' (diverse) design to {os.path.abspath(data_path)} as '{name_poi2}'.")
    except Exception as e:
        print(f"[BayesTrain] Failed to append diverse POI design: {e}")

    # Build 5 Round 2 comparisons:
    # 1) explore vs first POI
    # 2) explore vs second (diverse) POI
    # 3-5) remaining explore vs top-3 rated incumbents
    try:
        with open(data_path, "r", encoding="utf-8") as f:
            designs = json.load(f)
        explore_idxs = [i for i, d in enumerate(designs) if d.get("type") == "explore"]
        poi_idxs = [i for i, d in enumerate(designs) if d.get("type") == "poi"]
        # Most recent 5 explore
        explore_idxs = explore_idxs[-5:] if len(explore_idxs) >= 5 else explore_idxs
        # Ensure we have at least one or two POIs
        poi_first = poi_idxs[0] if len(poi_idxs) >= 1 else None
        poi_second = poi_idxs[-1] if len(poi_idxs) >= 2 else None

        # Top-3 incumbents by Rating (exclude type explore/poi)
        incumbents = []
        for i, d in enumerate(designs):
            if d.get("type") in ("explore", "poi"):
                continue
            rating = d.get("Rating")
            if isinstance(rating, (int, float)):
                incumbents.append((i, float(rating)))
        incumbents.sort(key=lambda t: t[1], reverse=True)
        top_incumbent_idxs = [i for i, _r in incumbents[:3]]

        pairs = []
        match_id = 1
        # 1) explore[0] vs first POI (if available)
        if len(explore_idxs) >= 1 and poi_first is not None:
            pairs.append({"match_id": match_id, "a_index": int(explore_idxs[0]), "b_index": int(poi_first), "round": 2})
            match_id += 1
        # 2) explore[1] vs second POI (if available)
        if len(explore_idxs) >= 2 and poi_second is not None:
            pairs.append({"match_id": match_id, "a_index": int(explore_idxs[1]), "b_index": int(poi_second), "round": 2})
            match_id += 1
        # 3-5) remaining explore vs top 3 incumbents
        rem_explore = explore_idxs[2:5]
        for k, e_idx in enumerate(rem_explore):
            if k < len(top_incumbent_idxs):
                pairs.append({"match_id": match_id, "a_index": int(e_idx), "b_index": int(top_incumbent_idxs[k]), "round": 2})
                match_id += 1
        # Truncate to exactly 5
        pairs = pairs[:5]

        out_path = os.path.join("src", "ExploreTab", "tmp", "Batch2Pairs.txt")
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(pairs, f, indent=2)
            f.write("\n")
        print(f"[BayesTrain] Wrote {len(pairs)} Round 2 pairs to {os.path.abspath(out_path)}")
    except Exception as e:
        print(f"[BayesTrain] Failed to generate Round 2 pairs: {e}")

    # Run ExploreErrorCheck on the updated designs file
    try:
        print(f"[BayesTrain] Running ExploreErrorCheck on {os.path.abspath(data_path)} ...")
        from ExploreTab.ExpErrorCheck.ExploreErrorCheck import main as explore_error_check_main
        explore_error_check_main(data_path)
        print("[BayesTrain] ExploreErrorCheck completed.")
    except Exception as e:
        print(f"[BayesTrain] ExploreErrorCheck failed: {e}")
    return {
        "r2_train": float(r2_train),
        "coverage_cells": int(coverage_cells),
        "coverage_pct": int(coverage_pct),
        "kernel": str(model.kernel_),
        "grid_std_mean": float(np.mean(grid_std)),
        "grid_std_median": float(np.median(grid_std)),
        "grid_std_min": float(np.min(grid_std)),
        "grid_std_max": float(np.max(grid_std)),
    }


def run_bayes_fit_only(data_path: str):
    """
    Train GP on existing designs with Ratings only (no generation/appends).
    Saves plots and logs; prints debug information.
    """
    print(f"[BayesTrain:fit_only] start, cwd={os.getcwd()}")
    print(f"[BayesTrain:fit_only] data_path={os.path.abspath(data_path)}")
    # Load and normalize data
    X, y = load_data(data_path)
    if len(y) == 0:
        print("[BayesTrain:fit_only] ERROR: zero samples; aborting training")
        raise ValueError("No samples available for training")
    # Train model
    model = train_bayesian_gp(X, y)
    # Training metrics
    y_pred, y_std = model.predict(X, return_std=True)
    r2_train = model.score(X, y)
    print("[BayesTrain:fit_only] R² (training):", r2_train)
    # 64-point grid in normalized space
    grid_norm = np.asarray(list(itertools.product([0.25, 0.75], repeat=6)), dtype=float)
    _, grid_std = model.predict(grid_norm, return_std=True)
    # Plot/save and compute coverage
    coverage_cells, coverage_pct = plot_uncertainty_and_occupancy(grid_norm, grid_std, X)
    # Log
    try:
        log_dir = os.path.join("src", "ExploreTab")
        os.makedirs(log_dir, exist_ok=True)
        log_path = os.path.join(log_dir, "logger.txt")
    except Exception:
        log_path = "logger.txt"
    abs_log_path = os.path.abspath(log_path)
    print(f"[BayesTrain:fit_only] writing log to {abs_log_path}")
    log_training_run(
        log_path=log_path,
        num_samples=len(y),
        kernel_str=str(model.kernel_),
        grid_std=grid_std,
        r2_train=r2_train,
        coverage_cells=coverage_cells,
        coverage_pct=coverage_pct,
    )
    print(f"[BayesTrain:fit_only] Logged training run to {abs_log_path} ✅")
    return {
        "r2_train": float(r2_train),
        "coverage_cells": int(coverage_cells),
        "coverage_pct": int(coverage_pct),
        "kernel": str(model.kernel_),
        "grid_std_mean": float(np.mean(grid_std)),
        "grid_std_median": float(np.median(grid_std)),
        "grid_std_min": float(np.min(grid_std)),
        "grid_std_max": float(np.max(grid_std)),
    }


def append_new_designs_after_training(data_path: str, explore_count: int = 4, poi_count: int = 2):
    """
    Train GP and append new designs:
    - explore_count designs at midpoints of top-uncertainty grid cells (with bounds metadata)
    - poi_count designs using Probability of Improvement (first pure PI, second diversity-penalized)
    """
    print(f"[BayesTrain:append] start, data_path={os.path.abspath(data_path)}")
    # Load and train
    X, y = load_data(data_path)
    if len(y) == 0:
        print("[BayesTrain:append] ERROR: zero samples; aborting appends")
        return
    model = train_bayesian_gp(X, y)
    grid_norm = np.asarray(list(itertools.product([0.25, 0.75], repeat=6)), dtype=float)
    grid_mu, grid_std = model.predict(grid_norm, return_std=True)

    # Helper: get config
    ordered_keys, bounds = get_slider_config_for_file(data_path)

    # Read existing designs & determine object_type
    with open(data_path, "r", encoding="utf-8") as f:
        designs = json.load(f)
    object_type = None
    for obj in designs:
        t = obj.get("object_type")
        if t:
            object_type = t
            break
    object_type = object_type or "Vase"

    # 1) Append explore_count designs using uncertainty + diversity
    try:
        # Build normalized existing points (for diversity calc)
        X_exist_norm = []
        for d in designs:
            p = d.get("parameters", {})
            row = []
            ok = True
            for key in ordered_keys:
                if key not in p:
                    ok = False
                    break
                mn, mx = bounds[key]
                row.append((p[key] - mn) / (mx - mn))
            if ok:
                X_exist_norm.append(row)
        X_exist_norm = np.array(X_exist_norm, dtype=float) if X_exist_norm else np.zeros((0, len(ordered_keys)))
        # Load diversity weight for explore
        try:
            conf_path = os.path.join("src", "ExploreTab", "Configuration.JSON")
            with open(conf_path, "r", encoding="utf-8") as cf:
                conf = json.load(cf)
            lambda_div_exp = float(conf.get("Bayesian", {}).get("explore_diversity_weight", 0.2))
        except Exception:
            lambda_div_exp = 0.2

        appended_explore_names = []
        selected_idxs = []
        used = np.zeros(grid_norm.shape[0], dtype=bool)
        picks = min(explore_count, grid_norm.shape[0])
        for k in range(picks):
            scores = np.full(grid_norm.shape[0], -1e12, dtype=float)
            for i in range(grid_norm.shape[0]):
                if used[i]:
                    continue
                base = float(grid_std[i])
                # diversity term: min distance to existing designs and already-picked explore cells
                try:
                    min_exist = 0.0
                    if X_exist_norm.shape[0] > 0:
                        dists_exist = np.linalg.norm(X_exist_norm - grid_norm[i], axis=1)
                        if dists_exist.size > 0:
                            min_exist = float(np.min(dists_exist))
                    min_sel = 0.0
                    if len(selected_idxs) > 0:
                        arr_sel = grid_norm[selected_idxs]
                        dists_sel = np.linalg.norm(arr_sel - grid_norm[i], axis=1)
                        if dists_sel.size > 0:
                            min_sel = float(np.min(dists_sel))
                    min_dist = min_exist if min_sel == 0.0 else (min(min_exist, min_sel) if min_exist > 0.0 else min_sel)
                    d_norm = min_dist / math.sqrt(len(ordered_keys))
                except Exception:
                    d_norm = 0.0
                scores[i] = base + lambda_div_exp * d_norm
            idx_sel = int(np.argmax(scores))
            used[idx_sel] = True
            selected_idxs.append(idx_sel)
            # Debug print for each pick
            try:
                print(f"[BayesTrain:append] explore pick {k+1}: idx={idx_sel}, std={grid_std[idx_sel]:.5f}, score={scores[idx_sel]:.5f}")
            except Exception:
                pass
            # Materialize params and bounds metadata
            bits_sel = (grid_norm[idx_sel] > 0.5).astype(int)
            params = {}
            explore_param_min = {}
            explore_param_max = {}
            for dim, key in enumerate(ordered_keys):
                bit = int(bits_sel[dim])
                center_n = 0.25 if bit == 0 else 0.75
                lo_n, hi_n = (0.0, 0.5) if bit == 0 else (0.5, 1.0)
                mn, mx = bounds[key]
                params[key] = float(mn + center_n * (mx - mn))
                explore_param_min[key] = float(mn + lo_n * (mx - mn))
                explore_param_max[key] = float(mn + hi_n * (mx - mn))
            # Name
            try:
                next_char = chr(ord('A') + len(designs))
                name = next_char if 'A' <= next_char <= 'Z' else f"B2_{len(designs)+1:03d}"
            except Exception:
                name = f"B2_{len(designs)+1:03d}"
            new_design = {
                "Name": name,
                "object_type": object_type,
                "type": "explore",
                "Rating": None,
                "parameters": params,
                "explore_param_min": explore_param_min,
                "explore_param_max": explore_param_max,
            }
            designs.append(new_design)
            appended_explore_names.append(name)
        if appended_explore_names:
            print(f"[BayesTrain:append] Appended explore designs: {', '.join(appended_explore_names)} (diversity-weighted)")
    except Exception as e:
        print(f"[BayesTrain:append] Failed appending explore designs: {e}")

    # 2) Append poi_count designs
    try:
        # Compute PI against best observed
        y_star = float(np.max(y))
        mask = grid_std > 1e-12
        z = np.zeros_like(grid_mu, dtype=float)
        z[mask] = (grid_mu[mask] - y_star) / grid_std[mask]
        pi = 0.5 * (1.0 + np.vectorize(math.erf)(z / math.sqrt(2.0)))
        pi[~mask] = 0.0
        appended_poi_names = []

        # First POI: max PI
        if poi_count >= 1:
            idx_poi1 = int(np.argmax(pi))
            bits_poi1 = (grid_norm[idx_poi1] > 0.5).astype(int)
            params_poi1 = {}
            for dim, key in enumerate(ordered_keys):
                bit = int(bits_poi1[dim])
                center_n = 0.25 if bit == 0 else 0.75
                mn, mx = bounds[key]
                params_poi1[key] = float(mn + center_n * (mx - mn))
            try:
                next_char = chr(ord('A') + len(designs))
                name_poi1 = next_char if 'A' <= next_char <= 'Z' else f"B2_{len(designs)+1:03d}"
            except Exception:
                name_poi1 = f"B2_{len(designs)+1:03d}"
            designs.append({
                "Name": name_poi1,
                "object_type": object_type,
                "type": "poi",
                "Rating": None,
                "parameters": params_poi1,
            })
            appended_poi_names.append(name_poi1)

        # Second POI: diversity-penalized
        if poi_count >= 2:
            # Build normalized existing points
            X_exist_norm = []
            for d in designs:
                p = d.get("parameters", {})
                row = []
                ok = True
                for key in ordered_keys:
                    if key not in p:
                        ok = False
                        break
                    mn, mx = bounds[key]
                    row.append((p[key] - mn) / (mx - mn))
                if ok:
                    X_exist_norm.append(row)
            X_exist_norm = np.array(X_exist_norm, dtype=float) if X_exist_norm else np.zeros((0, len(ordered_keys)))
            # Load diversity weight
            try:
                conf_path = os.path.join("src", "ExploreTab", "Configuration.JSON")
                with open(conf_path, "r", encoding="utf-8") as cf:
                    conf = json.load(cf)
                lambda_div = float(conf.get("Bayesian", {}).get("poi_distance_weight", 0.2))
            except Exception:
                lambda_div = 0.2
            # Score = PI + lambda*min_dist
            scores = pi.copy()
            # Exclude the first poi index if set
            try:
                scores[idx_poi1] = -1e9
            except Exception:
                pass
            if X_exist_norm.shape[0] > 0:
                for i in range(grid_norm.shape[0]):
                    cand = grid_norm[i]
                    dists = np.linalg.norm(X_exist_norm - cand, axis=1)
                    min_dist = float(np.min(dists)) if dists.size > 0 else 0.0
                    d_norm = min_dist / math.sqrt(len(ordered_keys))
                    scores[i] = pi[i] + lambda_div * d_norm
            idx_poi2 = int(np.argmax(scores))
            bits_poi2 = (grid_norm[idx_poi2] > 0.5).astype(int)
            params_poi2 = {}
            for dim, key in enumerate(ordered_keys):
                bit = int(bits_poi2[dim])
                center_n = 0.25 if bit == 0 else 0.75
                mn, mx = bounds[key]
                params_poi2[key] = float(mn + center_n * (mx - mn))
            try:
                next_char = chr(ord('A') + len(designs))
                name_poi2 = next_char if 'A' <= next_char <= 'Z' else f"B2_{len(designs)+1:03d}"
            except Exception:
                name_poi2 = f"B2_{len(designs)+1:03d}"
            designs.append({
                "Name": name_poi2,
                "object_type": object_type,
                "type": "poi",
                "Rating": None,
                "parameters": params_poi2,
            })
            appended_poi_names.append(name_poi2)

        if appended_poi_names:
            print(f"[BayesTrain:append] Appended POI designs: {', '.join(appended_poi_names)}")
    except Exception as e:
        print(f"[BayesTrain:append] Failed appending POI designs: {e}")

    # Write back updated designs
    try:
        with open(data_path, "w", encoding="utf-8") as f:
            json.dump(designs, f, indent=2)
            f.write("\n")
        print(f"[BayesTrain:append] Wrote updated designs to {os.path.abspath(data_path)}")
    except Exception as e:
        print(f"[BayesTrain:append] Failed writing designs: {e}")

    # Run global error check on all designs before building Batch3 pairs
    try:
        print(f"[BayesTrain:append] Running ExploreErrorCheck on {os.path.abspath(data_path)} ...")
        from ExploreTab.ExpErrorCheck.ExploreErrorCheck import main as explore_error_check_main
        explore_error_check_main(data_path)
        print("[BayesTrain:append] ExploreErrorCheck completed.")
        # Reload designs after adjustments
        with open(data_path, "r", encoding="utf-8") as f:
            designs = json.load(f)
    except Exception as e:
        print(f"[BayesTrain:append] ExploreErrorCheck failed (continuing): {e}")

    # Build 5 Round 3 (Batch3) comparisons using newly appended designs
    try:
        # recent explores and pois
        explore_idxs = [i for i, d in enumerate(designs) if d.get("type") == "explore"]
        poi_idxs = [i for i, d in enumerate(designs) if d.get("type") == "poi"]
        recent_explores = explore_idxs[-4:] if len(explore_idxs) >= 4 else explore_idxs
        recent_pois = poi_idxs[-2:] if len(poi_idxs) >= 2 else poi_idxs
        # top 3 incumbents by rating
        incumbents = []
        for i, d in enumerate(designs):
            if d.get("type") in ("explore", "poi"):
                continue
            r = d.get("Rating")
            if isinstance(r, (int, float)):
                incumbents.append((i, float(r)))
        incumbents.sort(key=lambda t: t[1], reverse=True)
        top_inc = [i for i, _r in incumbents[:3]]
        pairs = []
        match_id = 1
        # explore vs first poi
        if len(recent_explores) >= 1 and len(recent_pois) >= 1:
            pairs.append({"match_id": match_id, "a_index": int(recent_explores[0]), "b_index": int(recent_pois[1-1]), "round": 3})
            match_id += 1
        # explore vs second poi
        if len(recent_explores) >= 2 and len(recent_pois) >= 2:
            pairs.append({"match_id": match_id, "a_index": int(recent_explores[1]), "b_index": int(recent_pois[1]), "round": 3})
            match_id += 1
        # remaining three vs top 3 incumbents (reuse first explore if fewer than 3 left)
        remaining = list(recent_explores[2:6])
        while len(remaining) < 3 and recent_explores:
            remaining.append(recent_explores[0])
        for k in range(min(3, len(top_inc))):
            if k < len(remaining):
                pairs.append({"match_id": match_id, "a_index": int(remaining[k]), "b_index": int(top_inc[k]), "round": 3})
                match_id += 1
        pairs = pairs[:5]
        outp = os.path.join("src", "ExploreTab", "tmp", "Batch3Pairs.txt")
        with open(outp, "w", encoding="utf-8") as f:
            json.dump(pairs, f, indent=2)
            f.write("\n")
        print(f"[BayesTrain] Wrote {len(pairs)} Round 3 pairs to {outp}")
    except Exception as e:
        print(f"[BayesTrain] Failed to generate Batch3 pairs: {e}")

if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else "designsPairwise2.txt"
    run_bayes_train(path)

def generate_three_final_designs(data_path: str, out_path: Optional[str] = None) -> None:
    """
    Fit GP on current designs and generate 3 final designs (not displayed):
      1) Best predicted mean
      2) Max Probability of Improvement (PI)
      3) PI + distance diversity (using poi_distance_weight)

    Writes list of 3 designs to out_path (default: src/ExploreTab/tmp/FinalDesigns.txt)
    and runs ExploreErrorCheck on that file.
    """
    try:
        print(f"[FinalDesigns] start, data_path={os.path.abspath(data_path)}")
        if out_path is None:
            out_path = os.path.join("src", "ExploreTab", "tmp", "FinalDesigns.txt")
        print(f"[FinalDesigns] out_path={os.path.abspath(out_path)}")

        # Train
        X, y = load_data(data_path)
        if len(y) == 0:
            print("[FinalDesigns] ERROR: zero samples; aborting final design generation.")
            return
        model = train_bayesian_gp(X, y)
        grid_norm = np.asarray(list(itertools.product([0.25, 0.75], repeat=6)), dtype=float)
        grid_mu, grid_std = model.predict(grid_norm, return_std=True)

        ordered_keys, bounds = get_slider_config_for_file(data_path)

        # Detect object type from existing designs
        try:
            with open(data_path, "r", encoding="utf-8") as f:
                all_designs = json.load(f)
            object_type = None
            for obj in all_designs:
                t = obj.get("object_type")
                if t:
                    object_type = t
                    break
            object_type = object_type or "Vase"
        except Exception:
            object_type = "Vase"

        # Build normalized existing points
        X_exist_norm = []
        for d in all_designs:
            p = d.get("parameters", {})
            row = []
            ok = True
            for key in ordered_keys:
                if key not in p:
                    ok = False
                    break
                mn, mx = bounds[key]
                row.append((p[key] - mn) / (mx - mn))
            if ok:
                X_exist_norm.append(row)
        X_exist_norm = np.array(X_exist_norm, dtype=float) if X_exist_norm else np.zeros((0, len(ordered_keys)))

        # 1) Best predicted mean
        idx_mu = int(np.argmax(grid_mu))

        # 2) Max PI (excluding the best-mean index to ensure diversity)
        y_star = float(np.max(y))
        mask = grid_std > 1e-12
        z = np.zeros_like(grid_mu, dtype=float)
        z[mask] = (grid_mu[mask] - y_star) / grid_std[mask]
        pi = 0.5 * (1.0 + np.vectorize(math.erf)(z / math.sqrt(2.0)))
        pi[~mask] = 0.0
        pi_excl = pi.copy()
        try:
            pi_excl[idx_mu] = -1e9
        except Exception:
            pass
        idx_poi = int(np.argmax(pi_excl))

        # 3) PI + diversity
        try:
            conf_path = os.path.join("src", "ExploreTab", "Configuration.JSON")
            with open(conf_path, "r", encoding="utf-8") as cf:
                conf = json.load(cf)
            lambda_div = float(conf.get("Bayesian", {}).get("poi_distance_weight", 0.2))
        except Exception:
            lambda_div = 0.2
        scores = pi.copy()
        # Exclude indices we already chose
        try:
            scores[idx_mu] = -1e9
            scores[idx_poi] = -1e9
        except Exception:
            pass
        if X_exist_norm.shape[0] > 0:
            for i in range(grid_norm.shape[0]):
                cand = grid_norm[i]
                dists = np.linalg.norm(X_exist_norm - cand, axis=1)
                min_dist = float(np.min(dists)) if dists.size > 0 else 0.0
                d_norm = min_dist / math.sqrt(len(ordered_keys))
                scores[i] = pi[i] + lambda_div * d_norm
        idx_poi_div = int(np.argmax(scores))

        picks = [("final_best_mean", idx_mu), ("final_poi", idx_poi), ("final_poi_diverse", idx_poi_div)]
        out_designs = []
        for label, idx in picks:
            bits = (grid_norm[idx] > 0.5).astype(int)
            params = {}
            for dim, key in enumerate(ordered_keys):
                bit = int(bits[dim])
                center_n = 0.25 if bit == 0 else 0.75
                mn, mx = bounds[key]
                params[key] = float(mn + center_n * (mx - mn))
            out_designs.append({
                "Name": label,
                "object_type": object_type,
                "type": "final",
                "Rating": None,
                "parameters": params,
            })
        try:
            with open(out_path, "w", encoding="utf-8") as wf:
                json.dump(out_designs, wf, indent=2)
                wf.write("\n")
            print(f"[FinalDesigns] Wrote 3 final designs to {os.path.abspath(out_path)}")
        except Exception as e:
            print(f"[FinalDesigns] Failed to write final designs: {e}")

        # Global error check on final designs file
        try:
            print(f"[FinalDesigns] Running ExploreErrorCheck on {os.path.abspath(out_path)} ...")
            from ExploreTab.ExpErrorCheck.ExploreErrorCheck import main as explore_error_check_main
            explore_error_check_main(out_path)
            print("[FinalDesigns] ExploreErrorCheck completed.")
        except Exception as e:
            print(f"[FinalDesigns] ExploreErrorCheck failed (continuing): {e}")
    except Exception as e:
        print(f"[FinalDesigns] Error: {e}")
