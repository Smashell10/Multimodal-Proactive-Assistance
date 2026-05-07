"""
MPA Pipeline -- entry point.

Usage
-----
  # Dummy inputs + simulation:
  python run.py --dummy --sim

  # Real EPIC-Kitchens video frame + simulation:
  python run.py --video path/to/P26_16.MP4 --frame 600 --sim

  # No simulation (perception + fusion only):
  python run.py --dummy

Run with:
  # perception only (RFHOI venv, no mujoco):
  ../RFHOI/venv/Scripts/python.exe run.py --dummy

  # full pipeline with simulation (mpa_pipeline venv):
  ./venv/Scripts/python.exe run.py --dummy --sim
"""

import argparse
import sys
import os

# Allow running from any CWD
sys.path.insert(0, os.path.dirname(__file__))

from perception.visual import load_frame_from_video, detect_objects, _dummy_frame
from perception.rf_sensor import generate_dummy_rf_data, extract_rf_features
from fusion.risk_scorer import compute_flags


EPIC_KITCHENS_ROOT = os.path.join(
    os.path.dirname(__file__),
    "..",
    "EPICS-KITCHENS",
    "3h91syskeag572hl6tvuovwv4d",
    "videos",
    "train",
)

DEFAULT_VIDEO = os.path.join(EPIC_KITCHENS_ROOT, "P01", "P01_01.MP4")


def parse_args():
    p = argparse.ArgumentParser(description="MPA minimal pipeline")
    p.add_argument("--video", default=DEFAULT_VIDEO, help="Path to MP4 video file")
    p.add_argument("--frame", type=int, default=30, help="Frame index to extract")
    p.add_argument("--dummy", action="store_true", help="Use built-in dummy inputs")
    p.add_argument(
        "--activity",
        type=float,
        default=0.7,
        help="RF activity level for dummy data [0-1]",
    )
    p.add_argument("--sensor-only", action="store_true", help="Skip visual; use RF only")
    p.add_argument("--sim", action="store_true", help="Run MuJoCo kitchen simulation alongside perception")
    return p.parse_args()


def run(args):
    print("=" * 60)
    print("Multimodal Proactive Assistance — Minimal Pipeline")
    print("=" * 60)

    # ------------------------------------------------------------------ #
    # 1. Visual perception
    # ------------------------------------------------------------------ #
    if args.sensor_only:
        print("\n[Visual] SKIPPED (sensor-only mode)")
        scene = {"all_detected": [], "risk_objects": [], "need_objects": [], "human_pose": "unknown"}
    else:
        if args.dummy:
            print("\n[Visual] Using built-in dummy frame")
            frame = _dummy_frame()
        else:
            print(f"\n[Visual] Loading frame {args.frame} from: {args.video}")
            frame = load_frame_from_video(args.video, frame_index=args.frame)
            if frame.shape == (512, 512, 3) and not os.path.exists(args.video):
                print("         (video not found — fell back to dummy frame)")

        scene = detect_objects(frame)
        print(f"         Frame shape : {frame.shape}")
        print(f"         All detected: {scene['all_detected']}")
        print(f"         Risk objects: {scene['risk_objects']}")
        print(f"         Need objects: {scene['need_objects']}")
        print(f"         Human pose  : {scene['human_pose']}")

    # ------------------------------------------------------------------ #
    # 2. RF perception
    # ------------------------------------------------------------------ #
    print(f"\n[RF]     Generating dummy RF data (activity_level={args.activity})")
    rf_data = generate_dummy_rf_data(activity_level=args.activity)
    rf_features = extract_rf_features(rf_data)
    print(f"         RF shape        : {rf_features['shape']}")
    print(f"         Mean intensity  : {rf_features['mean_intensity']:.4f}")
    print(f"         Peak intensity  : {rf_features['peak_intensity']:.4f}")
    print(f"         Variance        : {rf_features['variance']:.4f}")
    print(f"         Activity score  : {rf_features['activity_score']:.4f}")

    # ------------------------------------------------------------------ #
    # 3. Fusion -> flags
    # ------------------------------------------------------------------ #
    result = compute_flags(scene, rf_features)

    print("\n" + "=" * 60)
    print("PIPELINE OUTPUT")
    print("=" * 60)
    print(f"  RISK FLAG  : {result.risk_flag}  ({result.risk_label})")
    print(f"  NEED FLAG  : {result.need_flag}")
    print(f"  Reasoning  : {result.reasoning}")
    print("=" * 60)

    # ------------------------------------------------------------------ #
    # 4. Simulation (optional) — spin up kitchen env, verify sim state
    #    matches perception flags, move robot if intervention needed
    # ------------------------------------------------------------------ #
    if args.sim:
        _run_simulation(result)

    return result


def _run_simulation(result) -> None:
    try:
        from simulation.env import KitchenEnv
    except ImportError:
        print("\n[Sim] MuJoCo not available in this environment — skipping.")
        print("      Run with ./venv/Scripts/python.exe for simulation support.")
        return

    print("\n[Sim] Loading kitchen simulation...")
    env = KitchenEnv()

    # Place human near counter (cooking scenario)
    env.move_human(x=0.12, y=-0.80)
    env.step(50)

    state = env.get_state()
    sim_near_hazard = env.is_human_near_hazard()
    sim_near_need, need_obj = env.is_human_near_need()

    print(f"      Human pos   : {_fmt(state['human_pos'])}")
    print(f"      Human hand  : {_fmt(state['human_hand'])}")
    print(f"      Flame pos   : {_fmt(state['flame_pos'])}")
    print(f"      Near hazard : {sim_near_hazard}")
    print(f"      Near need   : {sim_near_need}  ({need_obj or 'none'})")

    # Decide robot action based on fusion output
    if result.risk_flag == 2:
        action = "INTERVENE: move to interpose between human and hazard"
        env.move_robot(x=0.12, y=-0.50)   # robot moves between human and stove
    elif result.need_flag == 1:
        action = "ASSIST: move to deliver need object"
        env.move_robot(x=0.40, y=-0.85)   # robot moves toward spatula
    else:
        action = "MONITOR: stay in place"

    env.step(100)
    print(f"      Robot action: {action}")
    print(f"      Robot pos   : {_fmt(env.get_state()['robot_pos'])}")
    print(f"      Robot->Human: {env.distance_robot_to_human():.2f} m")

    # Render one frame for visual confirmation
    img = env.render_offscreen(width=320, height=240)
    print(f"      Rendered frame: {img.shape}  mean_pixel={img.mean():.1f}")


def _fmt(arr) -> str:
    return "[" + ", ".join(f"{v:.3f}" for v in arr) + "]"


if __name__ == "__main__":
    args = parse_args()
    run(args)
