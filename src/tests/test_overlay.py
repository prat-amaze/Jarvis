"""Tests for src.service.overlay.

The GIF decoding and opacity maths are pure functions, so they are tested
directly. The window itself is not created here, that needs a real desktop.
"""

import numpy as np
import pytest
from PIL import Image

from service.overlay import (
    BACKGROUND_CUTOFF,
    apply_opacity,
    load_gif_frames,
)


def test_decodes_the_real_gif(gif_frames):
    frames, duration = gif_frames
    assert len(frames) == 75
    assert duration == 40


def test_frames_are_bgra_uint8(gif_frames):
    frames, _ = gif_frames
    assert frames[0].dtype == np.uint8
    assert frames[0].shape == (480, 480, 4)


def test_background_pixels_become_transparent(gif_frames):
    frames, _ = gif_frames
    assert frames[0][0, 0, 3] == 0


def test_bright_pixels_stay_opaque(gif_frames):
    frames, _ = gif_frames
    assert frames[0][..., 3].max() == 255


def test_colour_is_premultiplied_by_alpha(gif_frames):
    """rgb must never exceed alpha, that is what UpdateLayeredWindow expects."""
    frames, _ = gif_frames
    for frame in frames[:5]:
        assert np.all(frame[..., :3] <= frame[..., 3:4])


def test_missing_file_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_gif_frames(tmp_path / "nope.gif")


def test_corrupt_file_raises(tmp_path):
    path = tmp_path / "broken.gif"
    path.write_bytes(b"not an image at all")
    with pytest.raises(Exception):
        load_gif_frames(path)


def test_a_single_frame_image_decodes_to_one_frame(tmp_path):
    """Pillow sniffs the format, so a static image still decodes."""
    path = tmp_path / "static.gif"
    Image.new("RGB", (8, 8), (0, 0, 0)).save(path, format="PNG")
    frames, duration = load_gif_frames(path)
    assert len(frames) == 1
    assert frames[0].shape == (8, 8, 4)


def _frame(alpha_value, rgb=(200, 100, 50)):
    """A one pixel premultiplied BGRA frame."""
    return np.array([[[rgb[2], rgb[1], rgb[0], alpha_value]]], dtype=np.uint8)


def test_apply_opacity_scales_alpha():
    result = apply_opacity(_frame(200), 0.5)
    assert result[0, 0, 3] == 100


def test_apply_opacity_of_zero_is_fully_transparent():
    result = apply_opacity(_frame(200), 0.0)
    assert result[0, 0, 3] == 0
    assert np.all(result[0, 0, :3] == 0)


def test_apply_opacity_of_one_keeps_the_frame():
    frame = _frame(200)
    result = apply_opacity(frame, 1.0)
    assert result[0, 0, 3] == 200
    assert result[0, 0, :3].tolist() == frame[0, 0, :3].tolist()


def test_apply_opacity_clamps_rgb_to_alpha():
    """Scaling must not leave rgb brighter than alpha."""
    frame = _frame(50, rgb=(200, 100, 50))
    result = apply_opacity(frame, 1.0)
    assert np.all(result[..., :3] <= result[..., 3:4])


def test_apply_opacity_does_not_mutate_the_input():
    frame = _frame(200)
    apply_opacity(frame, 0.5)
    assert frame[0, 0, 3] == 200


def test_apply_opacity_output_is_contiguous():
    result = apply_opacity(_frame(200), 0.5)
    assert result.flags["C_CONTIGUOUS"]


def test_background_cutoff_is_sane():
    assert 0 < BACKGROUND_CUTOFF < 255
