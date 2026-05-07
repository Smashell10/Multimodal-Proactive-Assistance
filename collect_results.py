"""
Collect results for the MPA project report.
Runs the pipeline across multiple conditions and saves outputs to results.json.
"""
import sys, os, json, time
sys.path.insert(0, os.path.dirname(__file__))

import numpy as np
from perception.rf_sensor import generate_dummy_rf_data, extract_rf_features
from perception.visual import detect_objects, _dummy_frame, load_frame_from_video
from fusion.risk_scorer import compute_flags
from simulation.env import KitchenEnv

EPIC_VIDEO = os.path.join(os.path.dirname(__file__),
    "../EPICS-KITCHENS/3h91syskeag572hl6tvuovwv4d/videos/train/P26/P26_16.MP4")

results = {}

# ── 1. RF Activity Sweep ─────────────────────────────────────────────────────
print("Running RF activity sweep...")
activity_levels = [round(x, 2) for x in np.linspace(0.0, 1.0, 11)]
sweep = []
for act in activity_levels:
    rf = generate_dummy_rf_data(activity_level=act)
    feat = extract_rf_features(rf)
    sweep.append({
        "activity_level": act,
        "activity_score": round(feat["activity_score"], 4),
        "mean_intensity": round(feat["mean_intensity"], 4),
        "variance":       round(feat["variance"], 4),
    })
results["rf_sweep"] = sweep
print(f"  Done — {len(sweep)} points")

# ── 2. Fusion across activity × visual conditions ────────────────────────────
print("Running fusion grid (risk × need)...")
fusion_grid = []
visual_conditions = [
    {"label": "No hazard, no need",   "risk_objects": [],         "need_objects": []},
    {"label": "Hazard only (flame)",   "risk_objects": ["flame"],  "need_objects": []},
    {"label": "Need only (spatula)",   "risk_objects": [],         "need_objects": ["spatula"]},
    {"label": "Hazard + need",         "risk_objects": ["flame"],  "need_objects": ["spatula"]},
]
for vc in visual_conditions:
    for act in [0.0, 0.3, 0.5, 0.7, 0.9, 1.0]:
        rf = generate_dummy_rf_data(activity_level=act)
        feat = extract_rf_features(rf)
        scene = {**vc, "all_detected": vc["risk_objects"] + vc["need_objects"], "human_pose": "standing"}
        r = compute_flags(scene, feat)
        fusion_grid.append({
            "visual_condition": vc["label"],
            "activity_level":   act,
            "activity_score":   round(feat["activity_score"], 3),
            "risk_flag":        r.risk_flag,
            "risk_label":       r.risk_label,
            "need_flag":        r.need_flag,
        })
results["fusion_grid"] = fusion_grid
print(f"  Done — {len(fusion_grid)} combinations")

# ── 3. Simulation scenario results ───────────────────────────────────────────
print("Running simulation scenarios...")
scenario_configs = [
    {"id": 1, "name": "Human near stove (HIGH risk)",
     "human_pos": (0.12, -0.80), "robot_start": (1.20, -0.80), "activity": 0.85},
    {"id": 2, "name": "Human away from counter (LOW risk)",
     "human_pos": (0.00,  0.50), "robot_start": (1.20, -0.80), "activity": 0.05},
    {"id": 3, "name": "Human near spatula (NEED)",
     "human_pos": (0.40, -0.80), "robot_start": (1.20, -0.80), "activity": 0.60},
]

scenario_results = []
for sc in scenario_configs:
    env = KitchenEnv()
    env.move_human(*sc["human_pos"])
    env.move_robot(*sc["robot_start"])
    env.step(200)

    state = env.get_state()
    near_hazard = env.is_human_near_hazard()
    near_need, need_obj = env.is_human_near_need()

    # RF
    rf = generate_dummy_rf_data(activity_level=sc["activity"])
    feat = extract_rf_features(rf)

    # Visual from rendered frame
    frame = env.render_offscreen(320, 240)
    scene = detect_objects(frame)
    # geometry augmentation
    hand = state["human_hand"]
    if np.linalg.norm(hand - state["flame_pos"]) < 0.50:
        if "flame" not in scene["risk_objects"]:
            scene["risk_objects"].append("flame")
    if np.linalg.norm(hand - state["spatula_pos"]) < 0.65:
        if "spatula" not in scene["need_objects"]:
            scene["need_objects"].append("spatula")

    fusion = compute_flags(scene, feat)

    # Robot action
    if fusion.risk_flag == 2:
        action = "INTERVENE"
        env.move_robot(0.12, -0.50)
    elif fusion.need_flag == 1:
        action = "ASSIST"
        env.move_robot(0.40, -0.60)
    else:
        action = "MONITOR"
    env.step(50)
    final_state = env.get_state()

    scenario_results.append({
        "scenario_id":      sc["id"],
        "scenario_name":    sc["name"],
        "human_pos":        [round(v,3) for v in state["human_pos"]],
        "human_hand":       [round(v,3) for v in state["human_hand"]],
        "flame_pos":        [round(v,3) for v in state["flame_pos"]],
        "flame_dist":       round(float(np.linalg.norm(state["human_hand"] - state["flame_pos"])), 3),
        "spatula_dist":     round(float(np.linalg.norm(state["human_hand"] - state["spatula_pos"])), 3),
        "sim_near_hazard":  near_hazard,
        "sim_near_need":    near_need,
        "sim_need_obj":     need_obj,
        "rf_activity_level": sc["activity"],
        "rf_activity_score": round(feat["activity_score"], 3),
        "visual_risk_obj":  scene["risk_objects"],
        "visual_need_obj":  scene["need_objects"],
        "risk_flag":        fusion.risk_flag,
        "risk_label":       fusion.risk_label,
        "need_flag":        fusion.need_flag,
        "robot_action":     action,
        "robot_final_pos":  [round(v,3) for v in final_state["robot_pos"]],
        "robot_human_dist": round(env.distance_robot_to_human(), 3),
        "reasoning":        fusion.reasoning,
    })
    print(f"  Scenario {sc['id']}: risk={fusion.risk_label}, need={fusion.need_flag}, action={action}")

results["scenarios"] = scenario_results

# ── 4. Component timing ───────────────────────────────────────────────────────
print("Measuring component timing...")
timing = {}
N = 50

t0 = time.perf_counter()
for _ in range(N):
    generate_dummy_rf_data(activity_level=0.7)
timing["rf_generation_ms"] = round((time.perf_counter()-t0)/N*1000, 2)

t0 = time.perf_counter()
rf = generate_dummy_rf_data()
for _ in range(N):
    extract_rf_features(rf)
timing["rf_features_ms"] = round((time.perf_counter()-t0)/N*1000, 2)

import cv2
t0 = time.perf_counter()
frame = _dummy_frame()
for _ in range(N):
    detect_objects(frame)
timing["visual_detection_ms"] = round((time.perf_counter()-t0)/N*1000, 2)

env2 = KitchenEnv()
t0 = time.perf_counter()
for _ in range(N):
    env2.render_offscreen(320, 240)
timing["sim_render_ms"] = round((time.perf_counter()-t0)/N*1000, 2)

t0 = time.perf_counter()
for _ in range(N):
    env2.step(1)
timing["sim_step_ms"] = round((time.perf_counter()-t0)/N*1000, 3)

timing["total_perception_ms"] = round(
    timing["rf_generation_ms"] + timing["rf_features_ms"] + timing["visual_detection_ms"], 2)

results["timing"] = timing
print(f"  RF gen: {timing['rf_generation_ms']} ms  |  "
      f"Visual: {timing['visual_detection_ms']} ms  |  "
      f"Render: {timing['sim_render_ms']} ms")

# ── Save ──────────────────────────────────────────────────────────────────────
out = os.path.join(os.path.dirname(__file__), "results.json")
with open(out, "w") as f:
    json.dump(results, f, indent=2)
print(f"\nResults saved to {out}")
