"""
Headless smoke-test for the kitchen simulation environment.

Run with:
  ../venv/Scripts/python.exe test_env.py
"""

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from simulation.env import KitchenEnv
import numpy as np

def fmt(arr):
    return "[" + ", ".join(f"{v:.3f}" for v in arr) + "]"

def main():
    print("=" * 55)
    print("Kitchen Simulation — Headless Test")
    print("=" * 55)

    print("\n[1] Loading scene...")
    env = KitchenEnv()
    print("    OK — model loaded")
    print(f"    Bodies : {env.model.nbody}")
    print(f"    DoF    : {env.model.nv}")
    print(f"    qpos   : {env.model.nq}")

    print("\n[2] Initial state:")
    state = env.get_state()
    for k, v in state.items():
        if isinstance(v, np.ndarray):
            print(f"    {k:20s}: {fmt(v)}")
        else:
            print(f"    {k:20s}: {v:.4f}")

    print("\n[3] Stepping physics (200 steps = 1 second)...")
    env.step(200)
    print(f"    Sim time: {env.data.time:.3f} s")

    print("\n[4] Moving human to counter (near flame)...")
    env.move_human(x=0.12, y=-0.80)
    state = env.get_state()
    print(f"    Human pos  : {fmt(state['human_pos'])}")
    print(f"    Human hand : {fmt(state['human_hand'])}")
    print(f"    Flame pos  : {fmt(state['flame_pos'])}")
    print(f"    Near hazard: {env.is_human_near_hazard()}")
    near_need, need_obj = env.is_human_near_need()
    print(f"    Near need  : {near_need}  ({need_obj or 'none'})")

    print("\n[5] Moving human away from counter...")
    env.move_human(x=0.0, y=0.5)
    print(f"    Near hazard: {env.is_human_near_hazard()}")

    print("\n[6] Moving robot toward human...")
    env.move_robot(x=0.3, y=0.3)
    dist = env.distance_robot_to_human()
    print(f"    Robot->Human distance: {dist:.3f} m")

    print("\n[7] Off-screen render (640x480)...")
    img = env.render_offscreen(width=640, height=480)
    print(f"    Image shape: {img.shape}  dtype: {img.dtype}")
    print(f"    Mean pixel : {img.mean():.1f}")

    print("\n" + "=" * 55)
    print("All checks passed.")
    print("=" * 55)

if __name__ == "__main__":
    main()
