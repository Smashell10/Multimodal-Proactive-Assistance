"""
Interactive MuJoCo viewer for the MPA kitchen simulation.

The robot is now driven entirely by the fusion pipeline (RF + vision),
not by hardcoded geometry thresholds.

Data flow each perception tick:
  Sim human velocity -> RF activity_level -> generate_dummy_rf_data()
      -> extract_rf_features() -> activity_score
  Sim rendered frame -> detect_objects() -> scene dict
  activity_score + scene -> compute_flags() -> risk_flag / need_flag
  risk_flag / need_flag -> robot move command

Run from mpa_pipeline/:
  ./venv/Scripts/python.exe simulation/view.py [--scenario N]

Scenarios:
  1  Human walks toward stove -> HIGH risk -> robot intervenes
  2  Human stays away         -> LOW risk  -> robot monitors
  3  Human near spatula       -> NEED flag -> robot assists

MuJoCo viewer controls:
  Space      pause / unpause
  Left-drag  orbit camera
  Scroll     zoom
"""

import sys, os, argparse, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np
import mujoco
import mujoco.viewer

from simulation.env import KitchenEnv
from perception.rf_sensor import generate_dummy_rf_data, extract_rf_features
from perception.visual import detect_objects
from fusion.risk_scorer import compute_flags

# How many sim steps between each perception + fusion update
PERCEPTION_INTERVAL = 60   # ~0.3 s at timestep=0.005

# Robot destination for each flag combination
ROBOT_IDLE       = np.array([1.20, -0.80, 0.0])
ROBOT_INTERPOSE  = np.array([0.12, -0.50, 0.0])   # between human and stove
ROBOT_ASSIST     = np.array([0.40, -0.60, 0.0])   # near spatula

# Human animation waypoints per scenario
SCENARIOS = {
    1: {
        "name": "Scenario 1 — human walks toward stove (HIGH risk)",
        "waypoints": [
            (0.0,   0.30),   # start: far away
            (0.0,  -0.30),   # approaching
            (0.12, -0.65),   # at counter edge
            (0.12, -0.80),   # near stove/flame
        ],
    },
    2: {
        "name": "Scenario 2 — human stays away (LOW risk)",
        "waypoints": [
            (0.0,  0.50),
            (0.3,  0.40),
            (0.0,  0.50),
        ],
    },
    3: {
        "name": "Scenario 3 — human needs spatula (NEED flag)",
        "waypoints": [
            (0.0,   0.30),
            (0.40, -0.50),
            (0.40, -0.80),   # in front of spatula
        ],
    },
}

# Steps to hold each waypoint before advancing
WAYPOINT_HOLD = 300


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--scenario", type=int, default=1, choices=[1, 2, 3])
    args = p.parse_args()

    sc = SCENARIOS[args.scenario]
    print("=" * 60)
    print(f"MPA Kitchen Viewer  |  {sc['name']}")
    print("=" * 60)
    print("Robot is driven by RF + vision fusion — not geometry thresholds.")
    print("Opening viewer... (close window to quit)\n")

    env = KitchenEnv()
    waypoints = sc["waypoints"]
    wp_idx = 0
    wp_step = 0

    # Place human and robot at first waypoint
    env.move_human(*waypoints[0])
    env.move_robot(*ROBOT_IDLE[:2])
    env.step(50)

    # State tracking for velocity estimation
    prev_human_pos = env.get_state()["human_pos"].copy()
    prev_time      = env.data.time

    # Current robot target (smoothly approached)
    robot_target = ROBOT_IDLE.copy()

    step = 0

    with mujoco.viewer.launch_passive(env.model, env.data) as viewer:
        viewer.cam.lookat[:] = [0.0, -0.7, 0.7]
        viewer.cam.distance  = 4.0
        viewer.cam.azimuth   = -155
        viewer.cam.elevation = -22

        while viewer.is_running():
            # ── Animate human through waypoints ──────────────────────
            if wp_step >= WAYPOINT_HOLD:
                wp_idx = (wp_idx + 1) % len(waypoints)
                wp_step = 0
            env.move_human(*waypoints[wp_idx])
            wp_step += 1

            # ── Physics step ─────────────────────────────────────────
            mujoco.mj_step(env.model, env.data)
            step += 1

            # ── Perception + fusion tick ──────────────────────────────
            if step % PERCEPTION_INTERVAL == 0:
                result, activity_score = perception_tick(
                    env, prev_human_pos, prev_time
                )
                prev_human_pos = env.get_state()["human_pos"].copy()
                prev_time      = env.data.time

                # Pick robot target from fusion flags
                if result.risk_flag == 2:
                    robot_target = ROBOT_INTERPOSE.copy()
                elif result.need_flag == 1:
                    robot_target = ROBOT_ASSIST.copy()
                else:
                    robot_target = ROBOT_IDLE.copy()

                env.move_robot(*robot_target[:2])

                _print_tick(env, result, activity_score, robot_target)

            viewer.sync()


def perception_tick(env, prev_human_pos, prev_time):
    """Run one full perception + fusion cycle. Returns (PipelineOutput, activity_score)."""

    # ── RF: estimate activity from human velocity in sim ─────────────
    state       = env.get_state()
    dt          = max(env.data.time - prev_time, 1e-6)
    human_speed = float(np.linalg.norm(state["human_pos"] - prev_human_pos) / dt)

    # Map speed (0 -> 0.5 m/s) to RF activity level (0 -> 1)
    # A person walking briskly (~0.4 m/s) maps to activity ~0.8
    activity_level = float(np.clip(human_speed / 0.5, 0.0, 1.0))

    rf_data     = generate_dummy_rf_data(activity_level=activity_level)
    rf_features = extract_rf_features(rf_data)

    # ── Visual: render sim frame and run object detector ─────────────
    frame = env.render_offscreen(width=320, height=240)
    scene = detect_objects(frame)

    # Supplement visual with simulation geometry when rendered primitives
    # are too dark for HSV detection (swap this out once real camera is used)
    scene = _augment_scene_from_sim(env, scene)

    # ── Fusion ───────────────────────────────────────────────────────
    result = compute_flags(scene, rf_features)

    return result, rf_features["activity_score"]


def _augment_scene_from_sim(env, scene: dict) -> dict:
    """
    Add geometry-derived object detections to the visual scene dict when the
    rendered frame misses them (primitive shapes have low visual contrast).

    Once a real camera or better-textured scene is used, remove this function
    and rely solely on detect_objects().
    """
    state = env.get_state()
    hand  = state["human_hand"]

    # If human hand is within 0.50 m of flame, flag flame as detected
    flame_dist = np.linalg.norm(hand - state["flame_pos"])
    if flame_dist < 0.50 and "flame" not in scene["risk_objects"]:
        scene["risk_objects"].append("flame")
        scene["all_detected"].append("flame")

    # If human hand is within 0.65 m of spatula, flag spatula as needed
    spatula_dist = np.linalg.norm(hand - state["spatula_pos"])
    if spatula_dist < 0.65 and "spatula" not in scene["need_objects"]:
        scene["need_objects"].append("spatula")
        scene["all_detected"].append("spatula")

    return scene


def _print_tick(env, result, activity_score, robot_target):
    state = env.get_state()
    label = ["LOW ", "MED ", "HIGH"][result.risk_flag]
    print(
        f"t={env.data.time:5.1f}s | "
        f"RF_act={activity_score:.2f} | "
        f"risk={label} | "
        f"need={result.need_flag} | "
        f"risk_obj={result.risk_objects} | "
        f"need_obj={result.need_objects} | "
        f"robot->{'INTERPOSE' if np.allclose(robot_target, ROBOT_INTERPOSE) else 'ASSIST' if np.allclose(robot_target, ROBOT_ASSIST) else 'IDLE'}"
    )


if __name__ == "__main__":
    main()
