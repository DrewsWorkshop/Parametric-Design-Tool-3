from geometry.vase.geometry import overhangVaseCheck
from geometry.vase.config import vaseSliderConfig
from geometry.table.geometry import overhangTableCheck
from geometry.table.config import tableSliderConfig
from geometry.stool.geometry import overhangStoolCheck
from geometry.stool.config import stoolSliderConfig
import json
import os


def main(input_filename='Designs.txt'):
    # Object type configurations
    object_configs = {
        "Vase": (overhangVaseCheck, vaseSliderConfig),
        "Table": (overhangTableCheck, tableSliderConfig),
        "Stool": (overhangStoolCheck, stoolSliderConfig),
    }
    
    # Handle different file locations
    script_dir = os.path.dirname(os.path.abspath(__file__))
    
    # Check if it's a full path or just a filename
    if os.path.isabs(input_filename) or '/' in input_filename or '\\' in input_filename:
        # It's a full path, use it directly
        input_path = input_filename
    else:
        # It's just a filename, check if it exists in main directory first, then tmp_explore
        main_path = os.path.join(script_dir, input_filename)
        tmp_explore_path = os.path.join(script_dir, 'tmp_explore', input_filename)
        
        if os.path.exists(main_path):
            input_path = main_path
        elif os.path.exists(tmp_explore_path):
            input_path = tmp_explore_path
        else:
            # Default to main directory
            input_path = main_path
    
    # Create directory if it doesn't exist
    os.makedirs(os.path.dirname(input_path), exist_ok=True)
    
    # Read designs from the determined path
    with open(input_path, 'r', encoding='utf-8') as f:
        designs = json.load(f)
    
    print(f"Processing {len(designs)} designs from GeneratedDesigns.txt\n")

    # Process each design
    for i, design in enumerate(designs, 1):
        print(f"Design {i}:")
        
        # Get object type and corresponding functions
        object_type = design["object_type"]
        if object_type not in object_configs:
            print(f"  ERROR: Unknown object type '{object_type}'")
            continue
            
        check_func, config_func = object_configs[object_type]
        print(f"  Object type: {object_type}")
        
        # Convert design parameters to our format
        design_params = design["parameters"]
        params = {
            "segment_count": design_params["Segment Count"],
            "object_width": design_params["Object Width"],
            "twist_angle": design_params["Twist Angle"],
            "twist_groove_depth": design_params["Twist Groove Depth"],
            "vertical_wave_freq": design_params["Vertical Wave Frequency"],
            "vertical_wave_depth": design_params["Vertical Wave Depth"],
        }

        def check(p):
            return check_func(
                segment_count=int(round(p["segment_count"])),
                object_width=p["object_width"],
                twist_angle=p["twist_angle"],
                twist_groove_depth=p["twist_groove_depth"],
                vertical_wave_freq=int(round(p["vertical_wave_freq"])),
                vertical_wave_depth=p["vertical_wave_depth"],
            )

        # Config map and sweep helpers
        cfg = {label: bounds for (label, bounds, _d) in config_func()}
        order = [
            ("Segment Count", "segment_count", "int"),
            ("Object Width", "object_width", "float"),
            ("Twist Angle", "twist_angle", "float"),
            ("Twist Groove Depth", "twist_groove_depth", "float"),
            ("Vertical Wave Frequency", "vertical_wave_freq", "int"),
            ("Vertical Wave Depth", "vertical_wave_depth", "float"),
        ]

        def sweep_integer(key_label, key_name, p_orig):
            (min_v, max_v) = cfg[key_label]
            start = int(round(p_orig[key_name]))
            start_norm = (start - min_v) / (max_v - min_v)
            
            for v in range(start - 1, int(min_v) - 1, -1):
                p = dict(p_orig)
                p[key_name] = v
                if not check(p):
                    v_norm = (v - min_v) / (max_v - min_v)
                    delta_norm = start_norm - v_norm
                    return v, delta_norm
            return None, None

        def sweep_continuous(key_label, key_name, p_orig, step_fraction=0.05):
            (min_v, max_v) = cfg[key_label]
            start = float(p_orig[key_name])
            if start <= min_v:
                return None, None
            
            # Normalize to 0-1 range
            start_norm = (start - min_v) / (max_v - min_v)
            step_norm = step_fraction
            
            v_norm = start_norm
            while v_norm - step_norm >= 0:
                v_norm = max(0, v_norm - step_norm)
                # Convert back to original units
                v = min_v + v_norm * (max_v - min_v)
                p = dict(p_orig)
                p[key_name] = v
                if not check(p):
                    delta_norm = start_norm - v_norm
                    return v, delta_norm
            return None, None
        
        # Check initial overhang
        initial_overhang = check(params)
        
        if not initial_overhang:
            print("  PASS")
        else:
            print("  FAIL")
            print("  Sweeping parameters...")
            
            best_label = None
            best_value = None
            best_delta = float('inf')
            
            for label, key, kind in order:
                if kind == "int":
                    res, delta_norm = sweep_integer(label, key, params)
                    if res is None:
                        print(f"    [{label}] FAIL - no passing value within bounds")
                    else:
                        print(f"    [{label}] PASS at {res} (Δu={delta_norm:.3f})")
                        if delta_norm < best_delta:
                            best_delta = delta_norm
                            best_label = label
                            best_value = res
                else:
                    res, delta_norm = sweep_continuous(label, key, params)
                    if res is None:
                        print(f"    [{label}] FAIL - no passing value within bounds")
                    else:
                        print(f"    [{label}] PASS at {res:.6f} (Δu={delta_norm:.3f})")
                        if delta_norm < best_delta:
                            best_delta = delta_norm
                            best_label = label
                            best_value = res
            
            # Print best slider and refined parameters
            if best_label is not None:
                print(f"  Best slider: {best_label} (Δu={best_delta:.3f})")
                refined_params = dict(params)
                # Find the key name for the best label
                for label, key, kind in order:
                    if label == best_label:
                        refined_params[key] = best_value
                        break
                
                print("  Refined parameters:")
                for key, value in refined_params.items():
                    if isinstance(value, float):
                        print(f"    {key}: {value:.6f}")
                    else:
                        print(f"    {key}: {value}")
                
                # Update the design in the designs list
                design["parameters"]["Segment Count"] = refined_params["segment_count"]
                design["parameters"]["Object Width"] = refined_params["object_width"]
                design["parameters"]["Twist Angle"] = refined_params["twist_angle"]
                design["parameters"]["Twist Groove Depth"] = refined_params["twist_groove_depth"]
                design["parameters"]["Vertical Wave Frequency"] = refined_params["vertical_wave_freq"]
                design["parameters"]["Vertical Wave Depth"] = refined_params["vertical_wave_depth"]
                
                print("  Updated GeneratedDesigns.txt with refined parameters")
            else:
                # 2D diagonal sweep: lower Twist Groove Depth and Vertical Wave Depth together by the same normalized step t
                try:
                    (tgd_min, tgd_max) = cfg["Twist Groove Depth"]
                    (vwd_min, vwd_max) = cfg["Vertical Wave Depth"]
                    tgd0 = float(params["twist_groove_depth"])
                    vwd0 = float(params["vertical_wave_depth"])
                    t_vals = [0.05, 0.10, 0.15, 0.20, 0.25]
                    def clamp(v, lo, hi):
                        return lo if v < lo else (hi if v > hi else v)
                    found2d = False
                    for t in t_vals:
                        tgd = clamp(tgd0 - t * (tgd_max - tgd_min), tgd_min, tgd_max)
                        vwd = clamp(vwd0 - t * (vwd_max - vwd_min), vwd_min, vwd_max)
                        p2 = dict(params)
                        p2["twist_groove_depth"] = float(tgd)
                        p2["vertical_wave_depth"] = float(vwd)
                        if not check(p2):
                            design["parameters"]["Twist Groove Depth"] = float(tgd)
                            design["parameters"]["Vertical Wave Depth"] = float(vwd)
                            print(f"  2D PASS (diagonal) at TGD={tgd:.6f}, VWD={vwd:.6f} (t={t:.2f})")
                            found2d = True
                            break
                    # If still not found, try stronger diagonal steps
                    if not found2d:
                        for t in [0.30, 0.40, 0.50]:
                            tgd = clamp(tgd0 - t * (tgd_max - tgd_min), tgd_min, tgd_max)
                            vwd = clamp(vwd0 - t * (vwd_max - vwd_min), vwd_min, vwd_max)
                            p2 = dict(params)
                            p2["twist_groove_depth"] = float(tgd)
                            p2["vertical_wave_depth"] = float(vwd)
                            if not check(p2):
                                design["parameters"]["Twist Groove Depth"] = float(tgd)
                                design["parameters"]["Vertical Wave Depth"] = float(vwd)
                                print(f"  2D PASS (diagonal-extended) at TGD={tgd:.6f}, VWD={vwd:.6f} (t={t:.2f})")
                                found2d = True
                                break
                    # If still not found, try one tiny 3x3 grid around t=0.30 (down-left neighborhood)
                    if not found2d:
                        base_t = 0.30
                        for da in (-0.05, 0.0, 0.05):
                            for db in (-0.05, 0.0, 0.05):
                                ta = max(0.0, base_t + da)
                                tb = max(0.0, base_t + db)
                                tgd = clamp(tgd0 - ta * (tgd_max - tgd_min), tgd_min, tgd_max)
                                vwd = clamp(vwd0 - tb * (vwd_max - vwd_min), vwd_min, vwd_max)
                                p2 = dict(params)
                                p2["twist_groove_depth"] = float(tgd)
                                p2["vertical_wave_depth"] = float(vwd)
                                if not check(p2):
                                    design["parameters"]["Twist Groove Depth"] = float(tgd)
                                    design["parameters"]["Vertical Wave Depth"] = float(vwd)
                                    print(f"  2D PASS (3x3 near t=0.30) at TGD={tgd:.6f}, VWD={vwd:.6f} (ta={ta:.2f}, tb={tb:.2f})")
                                    found2d = True
                                    break
                            if found2d:
                                break
                    # Optional second diagonal for Table/Stool on (Twist Angle, Vertical Wave Depth)
                    if not found2d and object_type in ("Table", "Stool"):
                        try:
                            (ta_min, ta_max) = cfg["Twist Angle"]
                            ta0 = float(params["twist_angle"])
                            for t in t_vals + [0.30, 0.40, 0.50]:
                                ta_val = clamp(ta0 - t * (ta_max - ta_min), ta_min, ta_max)
                                vwd = clamp(vwd0 - t * (vwd_max - vwd_min), vwd_min, vwd_max)
                                p2 = dict(params)
                                p2["twist_angle"] = float(ta_val)
                                p2["vertical_wave_depth"] = float(vwd)
                                if not check(p2):
                                    design["parameters"]["Twist Angle"] = float(ta_val)
                                    design["parameters"]["Vertical Wave Depth"] = float(vwd)
                                    print(f"  2D PASS (diagonal TA+VWD) at TA={ta_val:.6f}, VWD={vwd:.6f} (t={t:.2f})")
                                    found2d = True
                                    break
                        except Exception:
                            pass
                    if not found2d:
                        print("  2D diagonal sweep could not eliminate overhang within bounds.")
                except Exception:
                    print("  2D diagonal sweep skipped due to configuration or value error.")
        
        print()  # Empty line between designs

    # Write updated designs back to the same file
    with open(input_path, 'w', encoding='utf-8') as f:
        json.dump(designs, f, indent=2)
    print(f"Saved updated designs to {input_path}")


if __name__ == "__main__":
    main()


