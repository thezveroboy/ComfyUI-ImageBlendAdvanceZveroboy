"""
Blend modes implementation for ComfyUI ImageBlendAdvanceV3.
Self-contained, no external dependencies beyond numpy and PIL.
Based on blend_modes by flrs and Virtuoso Pack by chrisfreilich.
"""
import numpy as np
from PIL import Image

# ============================================================
# Helper functions for color space conversions
# ============================================================

def _rgb_to_hsv_np(rgb_numpy):
    """Convert RGB image (H,W,3) normalized 0-1 to HSV."""
    r, g, b = rgb_numpy[:,:,0], rgb_numpy[:,:,1], rgb_numpy[:,:,2]
    maxc = np.max(rgb_numpy, axis=2)
    minc = np.min(rgb_numpy, axis=2)
    v = maxc
    deltac = maxc - minc
    s = np.where(maxc != 0, deltac / maxc, 0.0)
    
    h = np.zeros_like(maxc)
    mask = deltac != 0
    
    mask_r = mask & (r == maxc)
    h[mask_r] = ((g[mask_r] - b[mask_r]) / deltac[mask_r]) % 6
    
    mask_g = mask & (g == maxc) & ~mask_r
    h[mask_g] = ((b[mask_g] - r[mask_g]) / deltac[mask_g]) + 2.0
    
    mask_b = mask & (b == maxc) & ~mask_r & ~mask_g
    h[mask_b] = ((r[mask_b] - g[mask_b]) / deltac[mask_b]) + 4.0
    
    h = (h / 6.0) % 1.0
    return np.stack([h, s, v], axis=2)

def _hsv_to_rgb_np(hsv_numpy):
    """Convert HSV image (H,W,3) normalized 0-1 to RGB."""
    h, s, v = hsv_numpy[:,:,0], hsv_numpy[:,:,1], hsv_numpy[:,:,2]
    c = v * s
    x = c * (1 - np.abs((h * 6) % 2 - 1))
    m = v - c
    
    rgb = np.zeros_like(hsv_numpy)
    
    cond = h < 1/6
    rgb[cond] = np.stack([c[cond], x[cond], np.zeros_like(c[cond])], axis=2)
    
    cond = (h >= 1/6) & (h < 2/6)
    rgb[cond] = np.stack([x[cond], c[cond], np.zeros_like(c[cond])], axis=2)
    
    cond = (h >= 2/6) & (h < 3/6)
    rgb[cond] = np.stack([np.zeros_like(c[cond]), c[cond], x[cond]], axis=2)
    
    cond = (h >= 3/6) & (h < 4/6)
    rgb[cond] = np.stack([np.zeros_like(c[cond]), x[cond], c[cond]], axis=2)
    
    cond = (h >= 4/6) & (h < 5/6)
    rgb[cond] = np.stack([x[cond], np.zeros_like(c[cond]), c[cond]], axis=2)
    
    cond = h >= 5/6
    rgb[cond] = np.stack([c[cond], np.zeros_like(c[cond]), x[cond]], axis=2)
    
    rgb = rgb + m[:,:,np.newaxis]
    return rgb

def _apply_alpha(backdrop, source, blend_rgb, opacity):
    """Apply alpha compositing with opacity."""
    backdrop_norm = backdrop[:, :, :3] / 255.0
    source_norm = source[:, :, :3] / 255.0
    source_alpha_norm = source[:, :, 3:4] / 255.0
    
    new_rgb = (1.0 - source_alpha_norm * opacity) * backdrop_norm + source_alpha_norm * opacity * blend_rgb
    new_rgb = np.clip(new_rgb, 0.0, 1.0)
    
    new_alpha = np.maximum(backdrop[:, :, 3:4], source[:, :, 3:4])
    
    result = np.dstack((new_rgb * 255.0, new_alpha))
    return result.astype(np.uint8)

# ============================================================
# Blend mode implementations
# All take (backdrop, source, opacity) where:
#   backdrop, source: RGBA numpy arrays, dtype=float, values 0-255
#   opacity: float 0-1
# Returns: RGBA numpy array, dtype=uint8, values 0-255
# ============================================================

def bm_normal(backdrop, source, opacity):
    source_norm = source[:, :, :3] / 255.0
    return _apply_alpha(backdrop, source, source_norm, opacity)

def bm_dissolve(backdrop, source, opacity):
    backdrop_norm = backdrop[:, :, :3] / 255.0
    source_norm = source[:, :, :3] / 255.0
    source_alpha_norm = source[:, :, 3] / 255.0
    transparency = opacity * source_alpha_norm
    random_matrix = np.random.random(source.shape[:2])
    mask = random_matrix < transparency
    blend = np.where(mask[..., None], source_norm, backdrop_norm)
    new_rgb = (1 - source_alpha_norm[..., None]) * backdrop_norm + source_alpha_norm[..., None] * blend
    new_rgb = np.clip(new_rgb, 0, 1)
    new_alpha = np.maximum(backdrop[:, :, 3], source[:, :, 3])
    return np.dstack((new_rgb * 255, new_alpha)).astype(np.uint8)

def bm_darken(backdrop, source, opacity):
    backdrop_norm = backdrop[:, :, :3] / 255.0
    source_norm = source[:, :, :3] / 255.0
    blend = np.minimum(backdrop_norm, source_norm)
    return _apply_alpha(backdrop, source, blend, opacity)

def bm_multiply(backdrop, source, opacity):
    backdrop_norm = backdrop[:, :, :3] / 255.0
    source_norm = source[:, :, :3] / 255.0
    blend = backdrop_norm * source_norm
    return _apply_alpha(backdrop, source, blend, opacity)

def bm_color_burn(backdrop, source, opacity):
    backdrop_norm = backdrop[:, :, :3] / 255.0
    source_norm = source[:, :, :3] / 255.0
    blend = np.where(source_norm == 0, 0, 1.0 - (1.0 - backdrop_norm) / source_norm)
    blend = np.clip(blend, 0, 1)
    return _apply_alpha(backdrop, source, blend, opacity)

def bm_linear_burn(backdrop, source, opacity):
    backdrop_norm = backdrop[:, :, :3] / 255.0
    source_norm = source[:, :, :3] / 255.0
    blend = backdrop_norm + source_norm - 1.0
    blend = np.clip(blend, 0, 1)
    return _apply_alpha(backdrop, source, blend, opacity)

def bm_darker_color(backdrop, source, opacity):
    backdrop_norm = backdrop[:, :, :3] / 255.0
    source_norm = source[:, :, :3] / 255.0
    lum_back = 0.299 * backdrop_norm[:,:,0] + 0.587 * backdrop_norm[:,:,1] + 0.114 * backdrop_norm[:,:,2]
    lum_src = 0.299 * source_norm[:,:,0] + 0.587 * source_norm[:,:,1] + 0.114 * source_norm[:,:,2]
    mask = lum_src < lum_back
    blend = np.where(mask[..., None], source_norm, backdrop_norm)
    return _apply_alpha(backdrop, source, blend, opacity)

def bm_lighten(backdrop, source, opacity):
    backdrop_norm = backdrop[:, :, :3] / 255.0
    source_norm = source[:, :, :3] / 255.0
    blend = np.maximum(backdrop_norm, source_norm)
    return _apply_alpha(backdrop, source, blend, opacity)

def bm_screen(backdrop, source, opacity):
    backdrop_norm = backdrop[:, :, :3] / 255.0
    source_norm = source[:, :, :3] / 255.0
    blend = 1.0 - (1.0 - backdrop_norm) * (1.0 - source_norm)
    return _apply_alpha(backdrop, source, blend, opacity)

def bm_color_dodge(backdrop, source, opacity):
    backdrop_norm = backdrop[:, :, :3] / 255.0
    source_norm = source[:, :, :3] / 255.0
    blend = np.where(source_norm == 1, 1, backdrop_norm / (1.0 - source_norm))
    blend = np.clip(blend, 0, 1)
    return _apply_alpha(backdrop, source, blend, opacity)

def bm_linear_dodge(backdrop, source, opacity):
    backdrop_norm = backdrop[:, :, :3] / 255.0
    source_norm = source[:, :, :3] / 255.0
    blend = backdrop_norm + source_norm
    blend = np.clip(blend, 0, 1)
    return _apply_alpha(backdrop, source, blend, opacity)

def bm_lighter_color(backdrop, source, opacity):
    backdrop_norm = backdrop[:, :, :3] / 255.0
    source_norm = source[:, :, :3] / 255.0
    lum_back = 0.299 * backdrop_norm[:,:,0] + 0.587 * backdrop_norm[:,:,1] + 0.114 * backdrop_norm[:,:,2]
    lum_src = 0.299 * source_norm[:,:,0] + 0.587 * source_norm[:,:,1] + 0.114 * source_norm[:,:,2]
    mask = lum_src > lum_back
    blend = np.where(mask[..., None], source_norm, backdrop_norm)
    return _apply_alpha(backdrop, source, blend, opacity)

def bm_overlay(backdrop, source, opacity):
    backdrop_norm = backdrop[:, :, :3] / 255.0
    source_norm = source[:, :, :3] / 255.0
    mask = backdrop_norm < 0.5
    blend = np.where(mask, 2 * backdrop_norm * source_norm, 1 - 2 * (1 - backdrop_norm) * (1 - source_norm))
    return _apply_alpha(backdrop, source, blend, opacity)

def bm_soft_light(backdrop, source, opacity):
    backdrop_norm = backdrop[:, :, :3] / 255.0
    source_norm = source[:, :, :3] / 255.0
    mask = source_norm <= 0.5
    t1 = (2 * source_norm - 1) * (backdrop_norm ** 2 - backdrop_norm) + backdrop_norm
    t2 = (2 * source_norm - 1) * (np.sqrt(np.clip(backdrop_norm, 0, 1)) - backdrop_norm) + backdrop_norm
    blend = np.where(mask, t1, t2)
    blend = np.clip(blend, 0, 1)
    return _apply_alpha(backdrop, source, blend, opacity)

def bm_hard_light(backdrop, source, opacity):
    backdrop_norm = backdrop[:, :, :3] / 255.0
    source_norm = source[:, :, :3] / 255.0
    mask = source_norm < 0.5
    blend = np.where(mask, 2 * backdrop_norm * source_norm, 1 - 2 * (1 - backdrop_norm) * (1 - source_norm))
    return _apply_alpha(backdrop, source, blend, opacity)

def bm_vivid_light(backdrop, source, opacity):
    backdrop_norm = backdrop[:, :, :3] / 255.0
    source_norm = source[:, :, :3] / 255.0
    mask = source_norm <= 0.5
    t1 = np.where(source_norm == 0, 0, 1.0 - (1.0 - backdrop_norm) / (2.0 * source_norm))
    t2 = np.where(source_norm == 1, 1, backdrop_norm / (2.0 * (1.0 - source_norm)))
    blend = np.where(mask, t1, t2)
    blend = np.clip(blend, 0, 1)
    return _apply_alpha(backdrop, source, blend, opacity)

def bm_linear_light(backdrop, source, opacity):
    backdrop_norm = backdrop[:, :, :3] / 255.0
    source_norm = source[:, :, :3] / 255.0
    blend = backdrop_norm + 2.0 * source_norm - 1.0
    blend = np.clip(blend, 0, 1)
    return _apply_alpha(backdrop, source, blend, opacity)

def bm_pin_light(backdrop, source, opacity):
    backdrop_norm = backdrop[:, :, :3] / 255.0
    source_norm = source[:, :, :3] / 255.0
    mask = source_norm <= 0.5
    blend = np.where(mask, np.minimum(backdrop_norm, 2.0 * source_norm), np.maximum(backdrop_norm, 2.0 * (source_norm - 0.5)))
    return _apply_alpha(backdrop, source, blend, opacity)

def bm_hard_mix(backdrop, source, opacity):
    backdrop_norm = backdrop[:, :, :3] / 255.0
    source_norm = source[:, :, :3] / 255.0
    blend = backdrop_norm + source_norm
    blend = np.round(np.clip(blend, 0, 1))
    return _apply_alpha(backdrop, source, blend, opacity)

def bm_difference(backdrop, source, opacity):
    backdrop_norm = backdrop[:, :, :3] / 255.0
    source_norm = source[:, :, :3] / 255.0
    blend = np.abs(backdrop_norm - source_norm)
    return _apply_alpha(backdrop, source, blend, opacity)

def bm_exclusion(backdrop, source, opacity):
    backdrop_norm = backdrop[:, :, :3] / 255.0
    source_norm = source[:, :, :3] / 255.0
    blend = backdrop_norm + source_norm - 2.0 * backdrop_norm * source_norm
    return _apply_alpha(backdrop, source, blend, opacity)

def bm_subtract(backdrop, source, opacity):
    backdrop_norm = backdrop[:, :, :3] / 255.0
    source_norm = source[:, :, :3] / 255.0
    blend = backdrop_norm - source_norm
    blend = np.clip(blend, 0, 1)
    return _apply_alpha(backdrop, source, blend, opacity)

def bm_divide(backdrop, source, opacity):
    backdrop_norm = backdrop[:, :, :3] / 255.0
    source_norm = source[:, :, :3] / 255.0
    blend = np.where(source_norm == 0, 1.0, backdrop_norm / source_norm)
    blend = np.clip(blend, 0, 1)
    return _apply_alpha(backdrop, source, blend, opacity)

def bm_hue(backdrop, source, opacity):
    backdrop_norm = backdrop[:, :, :3] / 255.0
    source_norm = source[:, :, :3] / 255.0
    backdrop_hsv = _rgb_to_hsv_np(backdrop_norm)
    source_hsv = _rgb_to_hsv_np(source_norm)
    new_hsv = backdrop_hsv.copy()
    new_hsv[:, :, 0] = source_hsv[:, :, 0]
    blend = _hsv_to_rgb_np(new_hsv)
    return _apply_alpha(backdrop, source, blend, opacity)

def bm_saturation(backdrop, source, opacity):
    backdrop_norm = backdrop[:, :, :3] / 255.0
    source_norm = source[:, :, :3] / 255.0
    backdrop_hsv = _rgb_to_hsv_np(backdrop_norm)
    source_hsv = _rgb_to_hsv_np(source_norm)
    new_hsv = backdrop_hsv.copy()
    new_hsv[:, :, 1] = source_hsv[:, :, 1]
    blend = _hsv_to_rgb_np(new_hsv)
    return _apply_alpha(backdrop, source, blend, opacity)

def bm_color(backdrop, source, opacity):
    backdrop_norm = backdrop[:, :, :3] / 255.0
    source_norm = source[:, :, :3] / 255.0
    backdrop_hsv = _rgb_to_hsv_np(backdrop_norm)
    source_hsv = _rgb_to_hsv_np(source_norm)
    new_hsv = backdrop_hsv.copy()
    new_hsv[:, :, :2] = source_hsv[:, :, :2]
    blend = _hsv_to_rgb_np(new_hsv)
    return _apply_alpha(backdrop, source, blend, opacity)

def bm_luminosity(backdrop, source, opacity):
    backdrop_norm = backdrop[:, :, :3] / 255.0
    source_norm = source[:, :, :3] / 255.0
    backdrop_hsv = _rgb_to_hsv_np(backdrop_norm)
    source_hsv = _rgb_to_hsv_np(source_norm)
    new_hsv = backdrop_hsv.copy()
    new_hsv[:, :, 2] = source_hsv[:, :, 2]
    blend = _hsv_to_rgb_np(new_hsv)
    return _apply_alpha(backdrop, source, blend, opacity)

def bm_grain_extract(backdrop, source, opacity):
    backdrop_norm = backdrop[:, :, :3] / 255.0
    source_norm = source[:, :, :3] / 255.0
    blend = backdrop_norm - source_norm + 0.5
    blend = np.clip(blend, 0, 1)
    return _apply_alpha(backdrop, source, blend, opacity)

def bm_grain_merge(backdrop, source, opacity):
    backdrop_norm = backdrop[:, :, :3] / 255.0
    source_norm = source[:, :, :3] / 255.0
    blend = backdrop_norm + source_norm - 0.5
    blend = np.clip(blend, 0, 1)
    return _apply_alpha(backdrop, source, blend, opacity)

# ============================================================
# BLEND_MODES dictionary
# ============================================================

BLEND_MODES = {
    "normal": bm_normal,
    "dissolve": bm_dissolve,
    "darken": bm_darken,
    "multiply": bm_multiply,
    "color burn": bm_color_burn,
    "linear burn": bm_linear_burn,
    "darker color": bm_darker_color,
    "lighten": bm_lighten,
    "screen": bm_screen,
    "color dodge": bm_color_dodge,
    "linear dodge(add)": bm_linear_dodge,
    "lighter color": bm_lighter_color,
    "overlay": bm_overlay,
    "soft light": bm_soft_light,
    "hard light": bm_hard_light,
    "vivid light": bm_vivid_light,
    "linear light": bm_linear_light,
    "pin light": bm_pin_light,
    "hard mix": bm_hard_mix,
    "difference": bm_difference,
    "exclusion": bm_exclusion,
    "subtract": bm_subtract,
    "divide": bm_divide,
    "hue": bm_hue,
    "saturation": bm_saturation,
    "color": bm_color,
    "luminosity": bm_luminosity,
    "grain extract": bm_grain_extract,
    "grain merge": bm_grain_merge,
}

chop_mode_v2 = list(BLEND_MODES.keys())