"""
RF sensor module.

Generates dummy mmWave radar data of the correct shape and extracts a
scalar activity score from it.  The shape convention matches the existing
RFHOI pipeline: [num_chirps, num_receivers, num_samples].

Swap generate_dummy_rf_data() for real synthesized data later (see
simulation/raytracing/run.py in the RFHOI codebase).
"""

import numpy as np

# Default radar dimensions — match RFHOI pipeline conventions
DEFAULT_NUM_CHIRPS = 128
DEFAULT_NUM_RECEIVERS = 4
DEFAULT_NUM_SAMPLES = 256


def generate_dummy_rf_data(
    num_chirps: int = DEFAULT_NUM_CHIRPS,
    num_receivers: int = DEFAULT_NUM_RECEIVERS,
    num_samples: int = DEFAULT_NUM_SAMPLES,
    activity_level: float = 0.7,
    seed: int = 42,
) -> np.ndarray:
    """
    Return a complex-valued RF array of shape [num_chirps, num_receivers, num_samples].

    activity_level in [0, 1] controls how much simulated human motion energy
    is injected on top of background noise.  0 = noise only, 1 = strong motion.

    Physical model (simplified):
      - Each chirp is a time snapshot; Doppler from body motion causes
        phase to shift linearly across chirps (slow-time axis).
      - Range profile is a windowed sinc at a fixed "human distance" (~2 m).
    """
    rng = np.random.default_rng(seed)
    shape = (num_chirps, num_receivers, num_samples)

    # Background noise
    noise = (rng.normal(0, 0.1, shape) + 1j * rng.normal(0, 0.1, shape)).astype(np.complex64)

    if activity_level < 1e-6:
        return noise

    # Range profile: sinc peak at sample ~64 (proxy for ~2 m)
    range_bin = np.arange(num_samples)
    range_profile = np.sinc((range_bin - 64) / 8.0)  # shape [num_samples]

    # Doppler phase ramp across chirps: motion at ~1 Hz → phase cycles slowly
    chirp_idx = np.arange(num_chirps)
    doppler_hz = 1.0 + activity_level * 2.0   # 1–3 Hz breathing/motion proxy
    doppler_phase = np.exp(1j * 2 * np.pi * doppler_hz * chirp_idx / num_chirps)

    # Combine: broadcast over receivers and samples
    signal = (
        activity_level
        * doppler_phase[:, np.newaxis, np.newaxis]   # [chirps, 1, 1]
        * range_profile[np.newaxis, np.newaxis, :]    # [1, 1, samples]
    )
    signal = np.broadcast_to(signal, shape).astype(np.complex64)

    return noise + signal


def extract_rf_features(rf_data: np.ndarray) -> dict:
    """
    Extract scalar features from raw RF data.

    Returns:
        {
          "mean_intensity": float,   # mean magnitude across all samples
          "peak_intensity": float,   # 99th-percentile magnitude
          "variance": float,         # variance of magnitudes
          "activity_score": float,   # normalised 0-1 estimate of human activity
          "shape": tuple,
        }
    """
    magnitude = np.abs(rf_data)

    mean_intensity = float(magnitude.mean())
    peak_intensity = float(np.percentile(magnitude, 99))
    variance = float(magnitude.var())

    # Coefficient of variation: noise-only CV ≈ 0.52, full motion CV ≈ 0.96.
    # Subtract noise floor then normalise to [0, 1].
    cv = float(magnitude.std() / (magnitude.mean() + 1e-9))
    NOISE_CV = 0.52
    MOTION_CV = 0.96
    activity_score = float(np.clip((cv - NOISE_CV) / (MOTION_CV - NOISE_CV), 0.0, 1.0))

    return {
        "mean_intensity": mean_intensity,
        "peak_intensity": peak_intensity,
        "variance": variance,
        "cv": cv,
        "activity_score": activity_score,
        "shape": rf_data.shape,
    }
