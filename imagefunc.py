"""
Utility functions for ComfyUI ImageBlendAdvanceV3 node.
Only includes functions needed by the node.
"""
import numpy as np
import torch
from PIL import Image
from .blendmodes import BLEND_MODES, chop_mode_v2


def log(message: str, message_type: str = 'info'):
    name = 'ImageBlendAdvanceV3'
    if message_type == 'error':
        message = '\033[1;41m' + message + '\033[m'
    elif message_type == 'warning':
        message = '\033[1;31m' + message + '\033[m'
    elif message_type == 'finish':
        message = '\033[1;32m' + message + '\033[m'
    else:
        message = '\033[1;33m' + message + '\033[m'
    print(f"# {name} -> {message}")


# ============================================================
# Converter functions
# ============================================================

def pil2tensor(image: Image) -> torch.Tensor:
    return torch.from_numpy(np.array(image).astype(np.float32) / 255.0).unsqueeze(0)

def tensor2pil(t_image: torch.Tensor) -> Image:
    if t_image.dtype != torch.float32:
        t_image = t_image.float()
    return Image.fromarray(
        np.clip(
            255.0 * t_image.cpu().numpy().squeeze(),
            0, 255
        ).astype(np.uint8)
    )

def image2mask(image: Image) -> torch.Tensor:
    if image.mode == 'L':
        return torch.tensor([pil2tensor(image)[0, :, :].tolist()])
    else:
        image = image.convert('RGB').split()[0]
        return torch.tensor([pil2tensor(image)[0, :, :].tolist()])


# ============================================================
# Image compositing functions
# ============================================================

def chop_image_v2(background_image: Image, layer_image: Image, blend_mode: str, opacity: int) -> Image:
    """
    Blend two images using the specified blend mode and opacity.
    opacity: 0-100
    """
    backdrop_prepped = np.asarray(background_image.convert('RGBA'), dtype=float)
    source_prepped = np.asarray(layer_image.convert('RGBA'), dtype=float)
    
    # Convert opacity from 0-100 to 0-1 for the blend functions
    opacity_norm = float(opacity) / 100.0
    
    blended_np = BLEND_MODES[blend_mode](backdrop_prepped, source_prepped, opacity_norm)
    return Image.fromarray(np.uint8(blended_np)).convert('RGB')


# ============================================================
# Rotation functions
# ============================================================

def __rotate_expand(image: Image, angle: float, SSAA: int = 0, method: str = "lanczos") -> Image:
    """Rotate image with canvas expansion."""
    images = pil2tensor(image)
    expand = True
    height, width = images[0, :, :, 0].shape

    resize_sampler_map = {
        "lanczos": Image.LANCZOS,
        "bicubic": Image.BICUBIC,
        "hamming": Image.HAMMING,
        "bilinear": Image.BILINEAR,
        "box": Image.BOX,
        "nearest": Image.NEAREST,
    }
    rotate_sampler_map = {
        "lanczos": Image.BICUBIC,
        "bicubic": Image.BICUBIC,
        "hamming": Image.BILINEAR,
        "bilinear": Image.BILINEAR,
        "box": Image.NEAREST,
        "nearest": Image.NEAREST,
    }
    
    resize_sampler = resize_sampler_map.get(method, Image.LANCZOS)
    rotate_sampler = rotate_sampler_map.get(method, Image.BICUBIC)

    def rotate_tensor(tensor):
        img = tensor2pil(tensor)
        if SSAA > 1:
            img_us_scaled = img.resize((width * SSAA, height * SSAA), resize_sampler)
            img_rotated = img_us_scaled.rotate(angle, rotate_sampler, expand, fillcolor=(0, 0, 0, 0))
            img_down_scaled = img_rotated.resize((img_rotated.width // SSAA, img_rotated.height // SSAA), resize_sampler)
            result = pil2tensor(img_down_scaled)
        else:
            img_rotated = img.rotate(angle, rotate_sampler, expand, fillcolor=(0, 0, 0, 0))
            result = pil2tensor(img_rotated)
        return result

    if angle == 0.0 or angle == 360.0:
        return tensor2pil(images)
    else:
        rotated_tensor = torch.stack([rotate_tensor(images[i]) for i in range(len(images))])
        return tensor2pil(rotated_tensor).convert('RGB')


def RGB2RGBA(image: Image, mask: Image) -> Image:
    (R, G, B) = image.convert('RGB').split()
    return Image.merge('RGBA', (R, G, B, mask.convert('L')))


def image_rotate_extend_with_alpha(image: Image, angle: float, alpha: Image = None, method: str = "lanczos", SSAA: int = 0) -> tuple:
    """
    Rotate image with canvas expansion, also rotating the alpha mask.
    Returns: (rotated_rgb_image, rotated_alpha_as_L, rotated_rgba_image)
    """
    _image = __rotate_expand(image.convert('RGB'), angle, SSAA, method)
    if alpha is not None:
        _alpha = __rotate_expand(alpha.convert('RGB'), angle, SSAA, method)
        ret_image = RGB2RGBA(_image, _alpha)
    else:
        _alpha = Image.new('L', _image.size, 255)
        ret_image = _image
    return (_image, _alpha.convert('L'), ret_image)