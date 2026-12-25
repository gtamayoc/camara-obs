import numpy as np
from numpy.typing import NDArray

def backend_version() -> str: ...
def compose_rgba(
    frame_bgr: NDArray[np.uint8],
    mask: NDArray[np.float32],
    dist: NDArray[np.float32],
    outline_enabled: bool,
    color_rgb: tuple[int, int, int],
    thickness: float,
    opacity: float,
    glow_radius: float,
    glow_intensity: float,
    animation_mode: str,
    animation_speed: float,
    elapsed_s: float,
    premultiplied_alpha: bool,
) -> NDArray[np.uint8]: ...
def compose_chroma_bgr(
    frame_bgr: NDArray[np.uint8],
    mask: NDArray[np.float32],
    dist: NDArray[np.float32],
    chroma_bgr: tuple[int, int, int],
    outline_enabled: bool,
    color_rgb: tuple[int, int, int],
    thickness: float,
    opacity: float,
    glow_radius: float,
    glow_intensity: float,
    animation_mode: str,
    animation_speed: float,
    elapsed_s: float,
) -> NDArray[np.uint8]: ...
