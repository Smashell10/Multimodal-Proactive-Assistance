"""
MPA Kitchen Simulation Environment (MuJoCo backend).

Wraps the kitchen_scene.xml model and exposes a simple API:
  - step(n)              — advance physics n steps
  - get_state()          — positions + velocities of key bodies
  - move_human(xy)       — teleport human proxy to (x, y)
  - render_offscreen()   — returns an RGB numpy array (no window needed)
  - is_human_near_hazard() — True if human hand is within threshold of flame
  - is_human_near_need()   — True if human hand is within threshold of a need object

All rendering is headless (off-screen) so no display is required.
"""

from __future__ import annotations
import os
import numpy as np
import mujoco

SCENE_XML = os.path.join(os.path.dirname(__file__), "kitchen_scene.xml")

# Distance thresholds (metres)
HAZARD_THRESHOLD = 0.40   # human hand within this distance of flame → near hazard
NEED_THRESHOLD   = 0.55   # human hand within this distance of need object → may need it


class KitchenEnv:
    def __init__(self, scene_xml: str = SCENE_XML):
        self.model = mujoco.MjModel.from_xml_path(scene_xml)
        self.data  = mujoco.MjData(self.model)
        mujoco.mj_resetData(self.model, self.data)
        mujoco.mj_forward(self.model, self.data)

        # Cache body / site IDs for fast lookup
        self._bid = {name: self.model.body(name).id for name in [
            "human", "robot_base", "pan", "knife", "spatula", "cup", "flame"
        ]}

        # Mocap body indices (mocap_pos is indexed separately from xpos)
        self._human_mocap_id = self._mocap_id("human")
        self._robot_mocap_id = self._mocap_id("robot_base")

    # ------------------------------------------------------------------
    # Physics
    # ------------------------------------------------------------------

    def step(self, n_steps: int = 1) -> None:
        for _ in range(n_steps):
            mujoco.mj_step(self.model, self.data)

    def reset(self) -> None:
        mujoco.mj_resetData(self.model, self.data)
        mujoco.mj_forward(self.model, self.data)

    # ------------------------------------------------------------------
    # Agent control
    # ------------------------------------------------------------------

    def move_human(self, x: float, y: float, z: float = 0.0) -> None:
        """Move human mocap body to world position (x, y, z)."""
        self.data.mocap_pos[self._human_mocap_id] = [x, y, z]
        mujoco.mj_forward(self.model, self.data)

    def move_robot(self, x: float, y: float, z: float = 0.0) -> None:
        """Move robot mocap body to world position (x, y, z)."""
        self.data.mocap_pos[self._robot_mocap_id] = [x, y, z]
        mujoco.mj_forward(self.model, self.data)

    # ------------------------------------------------------------------
    # State queries
    # ------------------------------------------------------------------

    def get_state(self) -> dict:
        """Return positions of key bodies and sites."""
        return {
            "human_pos":    self._body_pos("human"),
            "human_hand":   self._site_pos("human_hand"),
            "human_com":    self._site_pos("human_com"),
            "robot_pos":    self._body_pos("robot_base"),
            "robot_ee":     self._site_pos("robot_ee"),
            "flame_pos":    self._body_pos("flame"),
            "knife_pos":    self._body_pos("knife"),
            "spatula_pos":  self._body_pos("spatula"),
            "cup_pos":      self._body_pos("cup"),
            "pan_pos":      self._body_pos("pan"),
            "sim_time":     float(self.data.time),
        }

    def is_human_near_hazard(self) -> bool:
        hand = self._site_pos("human_hand")
        flame = self._body_pos("flame")
        return float(np.linalg.norm(hand - flame)) < HAZARD_THRESHOLD

    def is_human_near_need(self) -> tuple[bool, str]:
        """Returns (True, object_name) if human hand is near any need object."""
        hand = self._site_pos("human_hand")
        need_objects = {"spatula": "spatula_pos", "cup": "cup_pos"}
        for name in need_objects:
            pos = self._body_pos(name)
            if float(np.linalg.norm(hand - pos)) < NEED_THRESHOLD:
                return True, name
        return False, ""

    def distance_robot_to_human(self) -> float:
        return float(np.linalg.norm(
            self._body_pos("robot_base") - self._body_pos("human")
        ))

    # ------------------------------------------------------------------
    # Rendering (headless off-screen)
    # ------------------------------------------------------------------

    def render_offscreen(
        self,
        width: int = 640,
        height: int = 480,
        camera_name: str = "-1",
    ) -> np.ndarray:
        """Return an (H, W, 3) uint8 RGB frame rendered off-screen."""
        renderer = mujoco.Renderer(self.model, height=height, width=width)
        renderer.update_scene(self.data)
        img = renderer.render()
        renderer.close()
        return img

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _body_pos(self, name: str) -> np.ndarray:
        return self.data.body(name).xpos.copy()

    def _site_pos(self, name: str) -> np.ndarray:
        return self.data.site(name).xpos.copy()

    def _mocap_id(self, body_name: str) -> int:
        """Return the mocap index for a named mocap body."""
        bid = self.model.body(body_name).id
        return int(self.model.body_mocapid[bid])
