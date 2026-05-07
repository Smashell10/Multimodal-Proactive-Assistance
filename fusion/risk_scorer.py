"""
Fusion module: combines visual scene description + RF features into
a risk flag and a need flag.

All logic is rule-based.  Replace rules with learned thresholds once you
have labelled EPIC-Kitchens data.

Risk levels
-----------
  0 = LOW    — no hazard detected
  1 = MEDIUM — one signal (vision or RF) suggests danger
  2 = HIGH   — both signals agree on danger

Need flag
---------
  0 = no assistance needed
  1 = human likely needs an object handed to them
"""

from __future__ import annotations
from dataclasses import dataclass
from typing import List

# Thresholds — easy to tune without touching logic
RF_ACTIVITY_THRESHOLD = 0.4   # score above this → human is moving/active
RF_HIGH_THRESHOLD = 0.65      # score above this → vigorous / unusual movement


@dataclass
class PipelineOutput:
    risk_flag: int          # 0=low, 1=medium, 2=high
    risk_label: str         # human-readable
    need_flag: int          # 0 or 1
    risk_objects: List[str]
    need_objects: List[str]
    activity_score: float
    reasoning: str


def compute_flags(
    scene: dict,
    rf_features: dict,
) -> PipelineOutput:
    """
    Args:
        scene: output of perception.visual.detect_objects()
        rf_features: output of perception.rf_sensor.extract_rf_features()
    """
    risk_objects: List[str] = scene.get("risk_objects", [])
    need_objects: List[str] = scene.get("need_objects", [])
    activity_score: float = rf_features.get("activity_score", 0.0)

    vision_risk = len(risk_objects) > 0
    rf_active = activity_score >= RF_ACTIVITY_THRESHOLD
    rf_high = activity_score >= RF_HIGH_THRESHOLD

    # Risk flag logic
    if vision_risk and rf_active:
        risk_flag = 2
        risk_label = "HIGH"
        reasoning = (
            f"Risk objects detected ({risk_objects}) AND RF activity elevated "
            f"(score={activity_score:.2f} >= {RF_ACTIVITY_THRESHOLD}). "
            "Human is active near a hazard."
        )
    elif vision_risk or rf_high:
        risk_flag = 1
        risk_label = "MEDIUM"
        source = "vision" if vision_risk else "RF"
        reasoning = (
            f"Single-modality risk signal from {source}. "
            f"risk_objects={risk_objects}, activity_score={activity_score:.2f}."
        )
    else:
        risk_flag = 0
        risk_label = "LOW"
        reasoning = (
            f"No risk objects detected and RF activity normal "
            f"(score={activity_score:.2f})."
        )

    # Need flag logic: human is active AND there are graspable objects nearby
    need_flag = 1 if (rf_active and len(need_objects) > 0) else 0

    return PipelineOutput(
        risk_flag=risk_flag,
        risk_label=risk_label,
        need_flag=need_flag,
        risk_objects=risk_objects,
        need_objects=need_objects,
        activity_score=activity_score,
        reasoning=reasoning,
    )
