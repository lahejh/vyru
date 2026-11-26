"""Vyru's built-in ComfyUI workflows, built in code in API format.

They follow the example workflows ComfyUI ships for the models on PC one
(MOSS image edit, MiniMax H3 image-to-video, Stable Audio 3), with the same
samplers, steps and shifts. Every graph still goes through read_workflow /
fill_workflow, so the prompt, seed, size and pictures are put in the same way
as for a workflow you drop in yourself.
"""
from __future__ import annotations

PROMPT, NEGATIVE = "%%PROMPT%%", "%%NEGATIVE%%"

MOSS_UNET = "moss_image_sft_int8_convrot.safetensors"
MOSS_CLIP = "qwen3.5_9b_w4a8_gptq.safetensors"
MOSS_VAE = "flux2-vae_small.safetensors"
MOSS_EDIT_LORA = "moss_image_edit_lora_rank_64_bf16.safetensors"
MOSS_EDIT_NEGATIVE = "worst quality, bad anatomy, watermark, jpeg artifact"

H3_UNET = "minimax_h3_fl2va_pruned_int8_convrot.safetensors"
H3_CLIP = "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors"
H3_VAE = "minimax_h3_video_vae_int8_convrot.safetensors"
H3_AUDIO_VAE = "minimax_h3_audio_vae_fp32.safetensors"
H3_TURBO = "minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors"
H3_FPS = 24

# SaveVideo's format is a nested choice; "auto" keeps the h264 + AAC that CreateVideo makes
SAVE_VIDEO = {"format": "auto", "format.codec": "auto"}

SFX_CKPT = "stable_audio_3_small_sfx.safetensors"
SFX_CLIP = "t5gemma_b_b_ul2.safetensors"


def _n(class_type: str, title: str = "", **inputs) -> dict:
    return {"class_type": class_type, "inputs": inputs, "_meta": {"title": title or class_type}}


# MOSS on the 12 GB card: about 3 megapixels in all, the picture it draws plus the pictures it is given. A real check
# (25 Nov 2026): three pictures of 1 MP and a 1 MP result sat on step 2 of 30 for over half an hour (twice), while two
# pictures of 1 MP and a 1 MP result took 48 s.
MOSS_BUDGET_MP = 3.0


def moss_picture_sizes(n_images: int, size_from_image: bool, megapixels: float = 1.0) -> list[float]:
    """Megapixels for each picture MOSS is given, keeping the whole job within MOSS_BUDGET_MP. Picture 1 keeps its
    size when the result takes its size (edits); the reference pictures get smaller (never below 0.4 MP)."""
    sizes = [float(megapixels)] * n_images
    result = float(megapixels) if size_from_image else 1.0   # a new picture is drawn at about 1 MP
    fixed = result + (sizes[0] if size_from_image else 0.0)
    flexible = list(range(1, n_images)) if size_from_image else list(range(n_images))
    if flexible and fixed + sum(sizes[i] for i in flexible) > MOSS_BUDGET_MP:
        each = max(0.4, int((MOSS_BUDGET_MP - fixed) / len(flexible) * 100) / 100)   # rounded down
        for i in flexible:
            sizes[i] = min(sizes[i], each)
    return sizes


def moss_edit(n_images: int = 1, size_from_image: bool = True, steps: int = 30, cfg: float = 4.0,
              megapixels: float = 1.0) -> dict:
    """MOSS image edit: a short instruction plus 1–3 pictures (Picture 1 is edited, or all are references).
    size_from_image: the result keeps Picture 1's size (edits); otherwise a new picture of the size asked
    (drawing a new scene from a character's reference sheet)."""
    if not 1 <= n_images <= 3:
        raise ValueError("MOSS edit takes one to three pictures")
    sizes = moss_picture_sizes(n_images, size_from_image, megapixels)
    g: dict[str, dict] = {}
    for i in range(n_images):  # LoadImage nodes first, in order: they are filled with the pictures in this order
        g[f"2{i}"] = _n("LoadImage", f"Picture {i + 1}", image=f"vyru_picture_{i + 1}.png")
        g[f"3{i}"] = _n("ImageScaleToTotalPixels", f"Picture {i + 1} size", image=[f"2{i}", 0],
                        upscale_method="lanczos", megapixels=sizes[i], resolution_steps=16)
    g["1"] = _n("UNETLoader", unet_name=MOSS_UNET, weight_dtype="default")
    g["2"] = _n("LoraLoaderModelOnly", "MOSS edit LoRA", model=["1", 0], lora_name=MOSS_EDIT_LORA, strength_model=1.0)
    g["3"] = _n("SkipLayerGuidanceDiTSimple", model=["2", 0], double_layers="", single_layers="22",
                start_percent=0.0, end_percent=1.0)
    g["4"] = _n("CLIPLoader", clip_name=MOSS_CLIP, type="moss_image", device="default")
    g["5"] = _n("VAELoader", vae_name=MOSS_VAE)
    if size_from_image:
        g["8"] = _n("GetImageSize", image=["30", 0])
        g["9"] = _n("EmptyFlux2LatentImage", "Size from Picture 1", width=["8", 0], height=["8", 1], batch_size=1)
    else:
        g["9"] = _n("EmptyFlux2LatentImage", "Size", width=1024, height=1024, batch_size=1)
    images = {f"images.image_{i}": [f"3{i}", 0] for i in range(n_images)}
    g["10"] = _n("TextEncodeMOSSImageEdit", "Instruction", clip=["4", 0], prompt=PROMPT, edit_format="Moss-Image-Edit",
                 image_strength=1.0, vae=["5", 0], **images)
    g["11"] = _n("TextEncodeMOSSImageEdit", "Negative", clip=["4", 0], prompt=NEGATIVE, edit_format="Moss-Image-Edit",
                 image_strength=1.0, vae=["5", 0], **images)
    g["12"] = _n("KSampler", model=["3", 0], positive=["10", 0], negative=["11", 0], latent_image=["9", 0],
                 seed=42, steps=steps, cfg=cfg, sampler_name="euler", scheduler="normal", denoise=1.0)
    g["13"] = _n("VAEDecode", samples=["12", 0], vae=["5", 0])
    g["14"] = _n("SaveImage", images=["13", 0], filename_prefix="vyru_edit")
    return g


def moss_edit_masked(steps: int = 30, cfg: float = 4.0, separate_reference: bool = False) -> dict:
    """MOSS image edit that may only change the white part of a mask (Picture 1 = the picture, Picture 2 = the
    mask, same size, sides a multiple of 16). Used for fixing a spot and for extending the canvas: the rest of
    the picture can't change, and the instruction sees the whole picture."""
    g = {
        "20": _n("LoadImage", "Picture 1", image="vyru_picture_1.png"),
        "21": _n("LoadImage", "Mask", image="vyru_mask.png"),
        "1": _n("UNETLoader", unet_name=MOSS_UNET, weight_dtype="default"),
        "2": _n("LoraLoaderModelOnly", "MOSS edit LoRA", model=["1", 0], lora_name=MOSS_EDIT_LORA, strength_model=1.0),
        "3": _n("SkipLayerGuidanceDiTSimple", model=["2", 0], double_layers="", single_layers="22",
                start_percent=0.0, end_percent=1.0),
        "4": _n("CLIPLoader", clip_name=MOSS_CLIP, type="moss_image", device="default"),
        "5": _n("VAELoader", vae_name=MOSS_VAE),
        "6": _n("ImageToMask", image=["21", 0], channel="red"),
        "7": _n("VAEEncode", pixels=["20", 0], vae=["5", 0]),
        "8": _n("SetLatentNoiseMask", samples=["7", 0], mask=["6", 0]),
    }
    # extending: the instruction sees the original picture (Picture 3), not the canvas with its filled-in
    # border, which MOSS would otherwise copy faithfully, blur and all
    ref = "20"
    if separate_reference:
        g["22"] = _n("LoadImage", "Reference", image="vyru_reference.png")
        ref = "22"
    g.update({
        "10": _n("TextEncodeMOSSImageEdit", "Instruction", clip=["4", 0], prompt=PROMPT, edit_format="Moss-Image-Edit",
                 image_strength=1.0, vae=["5", 0], **{"images.image_0": [ref, 0]}),
        "11": _n("TextEncodeMOSSImageEdit", "Negative", clip=["4", 0], prompt=NEGATIVE, edit_format="Moss-Image-Edit",
                 image_strength=1.0, vae=["5", 0], **{"images.image_0": [ref, 0]}),
        "12": _n("KSampler", model=["3", 0], positive=["10", 0], negative=["11", 0], latent_image=["8", 0],
                 seed=42, steps=steps, cfg=cfg, sampler_name="euler", scheduler="normal", denoise=1.0),
        "13": _n("VAEDecode", samples=["12", 0], vae=["5", 0]),
        "14": _n("SaveImage", images=["13", 0], filename_prefix="vyru_edit"),
    })
    return g


MOSS_CONTROL_LORA = "moss_image_color_depth_control.safetensors"


def moss_depth_control(steps: int = 25, cfg: float = 3.0, end: float = 0.6, kind: str = "depth") -> dict:
    """MOSS drawing guided by a depth map (white near): the shapes and layout of a 3D design stay while the style
    comes from the words. Follows ComfyUI's own MOSS colour-and-depth-control example (ER-SDE, 25 steps, the map
    released at 60 % so the surfaces can follow the style). Picture 1 = the map; its size is the output size.
    kind "color": a region map instead (one flat colour per region; the colours are only region names), which
    keeps a picture's layout when it is redrawn in a very different style."""
    return {
        "20": _n("LoadImage", "Region map" if kind == "color" else "Depth map", image="vyru_depth.png"),
        "21": _n("GetImageSize", image=["20", 0]),
        "1": _n("UNETLoader", unet_name=MOSS_UNET, weight_dtype="default"),
        "2": _n("LoraLoaderModelOnly", "Depth control LoRA", model=["1", 0], lora_name=MOSS_CONTROL_LORA, strength_model=1.0),
        "3": _n("ModelSamplingAuraFlow", model=["2", 0], shift=5.0),
        "4": _n("TemporalScoreRescaling", model=["3", 0], tsr_k=0.95, tsr_sigma=1.0),
        "5": _n("SkipLayerGuidanceDiTSimple", model=["4", 0], double_layers="", single_layers="24", start_percent=0.0, end_percent=1.0),
        "6": _n("CLIPLoader", clip_name=MOSS_CLIP, type="moss_image", device="default"),
        "7": _n("VAELoader", vae_name=MOSS_VAE),
        "10": _n("CLIPTextEncode", "Prompt", clip=["6", 0], text=PROMPT),
        "11": _n("CLIPTextEncode", "Negative", clip=["6", 0], text=NEGATIVE),
        "12": _n("MOSSImageControl", positive=["10", 0], negative=["11", 0], vae=["7", 0], strength=1.0,
                 start_percent=0.0, end_percent=end, **({"color_map": ["20", 0]} if kind == "color" else {"depth_map": ["20", 0]})),
        "13": _n("EmptyLatentImage", width=["21", 0], height=["21", 1], batch_size=1),
        "14": _n("SamplerER_SDE", solver_type="ER-SDE", max_stage=3, eta=1.0, s_noise=1.05),
        "15": _n("BasicScheduler", model=["5", 0], scheduler="simple", steps=steps, denoise=1.0),
        "16": _n("SamplerCustom", model=["5", 0], add_noise=True, noise_seed=42, cfg=cfg, positive=["12", 0],
                 negative=["12", 1], sampler=["14", 0], sigmas=["15", 0], latent_image=["13", 0]),
        "17": _n("VAEDecode", samples=["16", 0], vae=["7", 0]),
        "18": _n("SaveImage", images=["17", 0], filename_prefix="vyru_control"),
    }


def h3_length(seconds: float) -> int:
    """Frames for MiniMax H3: 24 a second, rounded so length % 17 == 5 (as ComfyUI's example does)."""
    n = max(5, round(float(seconds) * H3_FPS))
    return n + (5 - n % 17) % 17


def minimax_i2v(seconds: float = 5, width: int = 832, height: int = 480, turbo: bool = True,
                last_frame: bool = False) -> dict:
    """MiniMax H3 image to video with sound: Picture 1 is the first frame (Picture 2 the last, if given).
    turbo: the 8-step LoRA that is installed (about three times faster on 12 GB)."""
    g: dict[str, dict] = {"20": _n("LoadImage", "First frame", image="vyru_first.png")}
    if last_frame:
        g["21"] = _n("LoadImage", "Last frame", image="vyru_last.png")
    g["1"] = _n("UNETLoader", unet_name=H3_UNET, weight_dtype="default")
    model = ["1", 0]
    if turbo:
        g["2"] = _n("LoraLoaderModelOnly", "Turbo LoRA", model=model, lora_name=H3_TURBO, strength_model=1.0)
        model = ["2", 0]
    g["4"] = _n("CLIPLoader", clip_name=H3_CLIP, type="minimax", device="default")
    g["5"] = _n("VAELoader", "Video VAE", vae_name=H3_VAE)
    g["6"] = _n("VAELoader", "Audio VAE", vae_name=H3_AUDIO_VAE)
    frames = {"first_frame": ["20", 0], **({"last_frame": ["21", 0]} if last_frame else {})}
    g["10"] = _n("MiniMaxH3ImageToVideo", "Motion", clip=["4", 0], vae=["5", 0], prompt=PROMPT, width=width,
                 height=height, length=h3_length(seconds), **frames)
    g["11"] = _n("RandomNoise", noise_seed=42)
    g["12"] = _n("BasicGuider", model=model, conditioning=["10", 0])
    g["13"] = _n("KSamplerSelect", sampler_name="res_multistep")
    g["14"] = _n("BasicScheduler", model=model, scheduler="simple", steps=6 if turbo else 20, denoise=1.0)
    g["15"] = _n("SamplerCustomAdvanced", noise=["11", 0], guider=["12", 0], sampler=["13", 0], sigmas=["14", 0],
                 latent_image=["10", 1])
    g["16"] = _n("VAEDecode", samples=["15", 0], vae=["5", 0])
    g["17"] = _n("VAEDecodeAudio", samples=["15", 0], vae=["6", 0])
    g["18"] = _n("CreateVideo", images=["16", 0], audio=["17", 0], fps=float(H3_FPS))
    g["19"] = _n("SaveVideo", video=["18", 0], filename_prefix="video/vyru_clip", **SAVE_VIDEO)
    return g


# MiniMax H3 reference to video (ref2va; downloaded with the user's approval 25 Nov 2026): the people come from their
# own pictures every time, not from the frame before, so long carry-ons keep their faces (a real check: 0.82 -> 0.75
# -> 0.80 over three 10 s carry-ons, against 0.72 -> 0.63 -> 0.55 from the first frame alone). ComfyUI's own R2V
# example: 20 steps, res_multistep, references fitted to the picture ("match"). About 4.5 min for 5 s on 12 GB.
H3_REF_UNET = "minimax_h3_ref2va_pruned_int8_convrot.safetensors"
REF_STEPS = 20
REF_MAX_PICTURES = 9          # the node takes up to nine
REF_GUIDE_FRAMES = 22         # the last second carried into a piece (a valid H3 clip length, 17k + 5)
# Keep faces' speed-up (approved and downloaded 26 Nov 2026): LightX2V's official 8-step ref2va LoRA, as in their own
# Ref2VA turbo graph (LoRA at 1.0, MiniMaxH3SigmaShift, euler, simple). Shift 6/3 is what their 768p LoRAs were
# trained with (12/3 for the 544p ones); turbo=False keeps the slower 20-step example.
H3_REF_TURBO = "minimax_h3_ref2v_turbo_8step_v1.1_768p_comfyui_bf16.safetensors"
REF_TURBO_STEPS = 8
REF_TURBO_SHIFT = (6.0, 3.0)  # video, audio


def minimax_r2v(n_refs: int, seconds: float = 5, width: int = 832, height: int = 480, guide: str | None = None,
                turbo: bool = True) -> dict:
    """MiniMax H3 from reference pictures (<Picture 1>..<Picture n> in the words), with sound. guide: "image" anchors a
    picture at the first frame (Picture n+1), "clip" anchors a short clip there (the last second before the new
    part, so it carries on smoothly; the clip's own frames come back first and are cut off afterwards).
    turbo: the 8-step speed-up LoRA (H3_REF_TURBO); off, the 20-step example."""
    if not 1 <= n_refs <= REF_MAX_PICTURES:
        raise ValueError("H3 takes one to nine reference pictures")
    g: dict[str, dict] = {}
    for i in range(n_refs):   # LoadImage nodes first and in order: they are filled with the pictures in this order
        g[f"4{i}"] = _n("LoadImage", f"Picture {i + 1}", image=f"vyru_ref_{i + 1}.png")
    if guide == "image":
        g["30"] = _n("LoadImage", "Start", image="vyru_start.png")
    g["1"] = _n("UNETLoader", unet_name=H3_REF_UNET, weight_dtype="default")
    model = ["1", 0]
    if turbo:
        g["2"] = _n("LoraLoaderModelOnly", "Speed-up LoRA", model=model, lora_name=H3_REF_TURBO, strength_model=1.0)
        g["3"] = _n("MiniMaxH3SigmaShift", "Speed-up shift", model=["2", 0], shift_video=REF_TURBO_SHIFT[0],
                    shift_audio=REF_TURBO_SHIFT[1])
        model = ["3", 0]
    g["4"] = _n("CLIPLoader", clip_name=H3_CLIP, type="minimax", device="default")
    g["5"] = _n("VAELoader", "Video VAE", vae_name=H3_VAE)
    g["6"] = _n("VAELoader", "Audio VAE", vae_name=H3_AUDIO_VAE)
    g["10"] = _n("MiniMaxH3ReferenceToVideo", "References", clip=["4", 0], prompt=PROMPT, width=width, height=height,
                 length=h3_length(seconds), ref_image_size="match", vae=["5", 0], audio_vae=["6", 0],
                 **{f"ref_images.ref_image_{i}": [f"4{i}", 0] for i in range(n_refs)})
    cond = ["10", 0]
    if guide == "clip":
        g["32"] = _n("LoadVideo", "Last second", file="vyru_last_second.mp4")
        g["33"] = _n("GetVideoComponents", video=["32", 0])
    if guide:
        g["31"] = _n("MiniMaxH3AddGuide", "Start here", positive=cond, latent=["10", 1], frame_idx=0, vae=["5", 0],
                     image=["30", 0] if guide == "image" else ["33", 0])
        cond = ["31", 0]
    g["11"] = _n("RandomNoise", noise_seed=42)
    g["12"] = _n("BasicGuider", model=model, conditioning=cond)
    g["13"] = _n("KSamplerSelect", sampler_name="euler" if turbo else "res_multistep")
    g["14"] = _n("BasicScheduler", model=model, scheduler="simple", steps=REF_TURBO_STEPS if turbo else REF_STEPS,
                 denoise=1.0)
    g["15"] = _n("SamplerCustomAdvanced", noise=["11", 0], guider=["12", 0], sampler=["13", 0], sigmas=["14", 0],
                 latent_image=["10", 1])
    g["16"] = _n("VAEDecode", samples=["15", 0], vae=["5", 0])
    g["17"] = _n("VAEDecodeAudio", samples=["15", 0], vae=["6", 0])
    g["18"] = _n("CreateVideo", images=["16", 0], audio=["17", 0], fps=float(H3_FPS))
    g["19"] = _n("SaveVideo", video=["18", 0], filename_prefix="video/vyru_clip", **SAVE_VIDEO)
    return g


# Wan 2.2 TI2V 5B (added 24 Nov 2026, the user's choice): sharper (up to 1280×704), no sound, made beside MiniMax H3.
# Every setting below is from ComfyUI's own "Wan 2.2 5B video generation" example (video_wan2_2_5B_ti2v).
WAN22_UNET = "wan2.2_ti2v_5B_fp16.safetensors"
WAN22_CLIP = "umt5_xxl_fp8_e4m3fn_scaled.safetensors"
WAN22_VAE = "wan2.2_vae.safetensors"
WAN22_FPS = 24
WAN22_NEGATIVE = ("色调艳丽，过曝，静态，细节模糊不清，字幕，风格，作品，画作，画面，静止，整体发灰，最差质量，低质量，JPEG压缩残留，"
                  "丑陋的，残缺的，多余的手指，画得不好的手部，画得不好的脸部，畸形的，毁容的，形态畸形的肢体，手指融合，"
                  "静止不动的画面，杂乱的背景，三条腿，背景人很多，倒着走")   # the example's own negative, word for word


def wan22_length(seconds: float) -> int:
    """Frames for Wan 2.2: 24 a second, rounded to 4n + 1 (the example's 121 frames is 5 seconds)."""
    n = max(1, round(float(seconds) * WAN22_FPS / 4))
    return 4 * n + 1


def wan22_i2v(seconds: float = 5, width: int = 1280, height: int = 704) -> dict:
    """Wan 2.2 TI2V 5B image to video: the picture is the first frame. No sound (Vyru adds sound itself)."""
    return {
        "20": _n("LoadImage", "First frame", image="vyru_first.png"),
        "1": _n("UNETLoader", unet_name=WAN22_UNET, weight_dtype="default"),
        "2": _n("ModelSamplingSD3", model=["1", 0], shift=8.0),
        "3": _n("CLIPLoader", clip_name=WAN22_CLIP, type="wan", device="default"),
        "4": _n("VAELoader", "Video VAE", vae_name=WAN22_VAE),
        "5": _n("CLIPTextEncode", "Motion", clip=["3", 0], text=PROMPT),
        "6": _n("CLIPTextEncode", "Negative", clip=["3", 0], text=WAN22_NEGATIVE),
        "7": _n("Wan22ImageToVideoLatent", vae=["4", 0], start_image=["20", 0], width=width, height=height,
                length=wan22_length(seconds), batch_size=1),
        "8": _n("KSampler", model=["2", 0], positive=["5", 0], negative=["6", 0], latent_image=["7", 0],
                seed=42, steps=20, cfg=5.0, sampler_name="uni_pc", scheduler="simple", denoise=1.0),
        "9": _n("VAEDecode", samples=["8", 0], vae=["4", 0]),
        "10": _n("CreateVideo", images=["9", 0], fps=float(WAN22_FPS)),
        "11": _n("SaveVideo", video=["10", 0], filename_prefix="video/vyru_clip", **SAVE_VIDEO),
    }


def sound_effect(seconds: float = 4.0, steps: int = 8) -> dict:
    """Stable Audio 3 small (sound effects), as in ComfyUI's example: 8 steps, cfg 1, lcm."""
    g = {
        "1": _n("CheckpointLoaderSimple", ckpt_name=SFX_CKPT),
        "2": _n("CLIPLoader", clip_name=SFX_CLIP, type="stable_audio", device="default"),
        "3": _n("CLIPTextEncode", "Sound", clip=["2", 0], text=PROMPT),
        "4": _n("CLIPTextEncode", "Negative", clip=["2", 0], text=NEGATIVE),
        "5": _n("EmptyLatentAudio", seconds=max(1.0, float(seconds)), batch_size=1),
        "6": _n("KSampler", model=["1", 0], positive=["3", 0], negative=["4", 0], latent_image=["5", 0],
                seed=42, steps=steps, cfg=1.0, sampler_name="lcm", scheduler="simple", denoise=1.0),
        "7": _n("VAEDecodeAudio", samples=["6", 0], vae=["1", 2]),
        "8": _n("SaveAudio", audio=["7", 0], filename_prefix="audio/vyru_sfx"),
    }
    return g


def frame_smoothing(model_name: str, multiplier: int = 2, fps: float | None = None) -> dict:
    """Frame interpolation for smoother video (needs an interpolation model; offered as a download). fps: the
    video's own frame rate, so the smoother copy plays at the same speed and its sound stays in time (it was
    fixed at H3's 24: a 30 fps video played slower and its sound drifted, code review of 24 Nov 2026)."""
    return {
        "1": _n("LoadVideo", "Video", file="vyru_video.mp4"),
        "2": _n("GetVideoComponents", video=["1", 0]),
        "3": _n("FrameInterpolationModelLoader", model_name=model_name),
        "4": _n("FrameInterpolate", interp_model=["3", 0], images=["2", 0], multiplier=multiplier),
        "5": _n("CreateVideo", images=["4", 0], audio=["2", 1], fps=float((fps or H3_FPS) * multiplier)),
        "6": _n("SaveVideo", video=["5", 0], filename_prefix="video/vyru_smooth", **SAVE_VIDEO),
    }


# ------------------------------------------------------------------ the webtoon panel engine (your earlier pipeline)
# Anima Turbo places the people (sentences), Nova Anime XL repaints it in clean line art (Danbooru tags), with the
# series' style copied from up to four reference panels; hires for small faces, monsters and detailed places.

ANIMA_UNET = "anima-turbo-v1.1.safetensors"
ANIMA_CLIP = "qwen_3_06b_base.safetensors"
ANIMA_VAE = "qwen_image_vae.safetensors"
NOVA_CKPT = "NovaAnimeXL_IL_v19.safetensors"
NOVA_IPADAPTER = "noobIPAMARK1_mark1.safetensors"
NOVA_CLIP_VISION = "CLIP-ViT-bigG-14-laion2B-39B-b160k.safetensors"
NOVA_OPENPOSE = "noob_openpose_pre.safetensors"
# Content comes from the words asked (the user's decision, 23 Nov 2026): no built-in rating or content negatives. The one
# rule kept: nothing sexual with characters who are children (by the age on their card) — see CHILD_* and story/tags.py.
ANIMA_QUALITY = ("masterpiece, best quality. One single full-frame illustration of one moment, with no panel borders "
                 "and no split frames. Thin clean lines, smooth soft gradient cel shading.")
ANIMA_NEGATIVE = "worst quality, low quality, blurry, jpeg artifacts, speech bubble, text"
NOVA_QUALITY = "masterpiece, best quality, amazing quality, very aesthetic, absurdres, newest"
NOVA_NEGATIVE = ("worst quality, low quality, lowres, bad anatomy, bad hands, extra digits, jpeg artifacts, watermark, "
                 "signature, speech bubble, text")
CHILD_RATING = {"anima": "safe", "nova": "general"}   # only when a character under 18 is in the picture
CHILD_NEGATIVE = "nsfw, explicit, sensitive, suggestive, nude, sexual"


def anima_layout(steps: int = 10, cfg: float = 1.0, shift: float = 3.0, from_sketch: bool = False,
                 denoise: float = 0.8) -> dict:
    """Anima Turbo: the layout pass (who is where). from_sketch: start from a flat colour sketch (true-scale
    layouts, exact shapes) at the given denoise instead of from noise."""
    g: dict[str, dict] = {}
    if from_sketch:
        g["20"] = _n("LoadImage", "Sketch", image="vyru_sketch.png")
    g["1"] = _n("UNETLoader", unet_name=ANIMA_UNET, weight_dtype="default")
    g["2"] = _n("ModelSamplingAuraFlow", model=["1", 0], shift=shift)
    g["3"] = _n("CLIPLoader", clip_name=ANIMA_CLIP, type="stable_diffusion", device="default")
    g["4"] = _n("VAELoader", vae_name=ANIMA_VAE)
    g["5"] = _n("CLIPTextEncode", "Positive", clip=["3", 0], text=PROMPT)
    g["6"] = _n("CLIPTextEncode", "Negative", clip=["3", 0], text=NEGATIVE)
    if from_sketch:
        g["7"] = _n("VAEEncode", "Sketch to latent", pixels=["20", 0], vae=["4", 0])
    else:
        g["7"] = _n("EmptyLatentImage", "Size", width=832, height=1216, batch_size=1)
    g["8"] = _n("KSampler", model=["2", 0], positive=["5", 0], negative=["6", 0], latent_image=["7", 0], seed=41,
                steps=steps, cfg=cfg, sampler_name="euler", scheduler="simple", denoise=denoise if from_sketch else 1.0)
    g["9"] = _n("VAEDecode", samples=["8", 0], vae=["4", 0])
    g["10"] = _n("SaveImage", images=["9", 0], filename_prefix="vyru_layout")
    return g


def nova_repaint(style_refs: int = 0, denoise: float = 0.6, steps: int = 28, cfg: float = 5.5, style: float = 1.0,
                 hires: float | None = None, hires_denoise: float = 0.4, brightness: float = 1.08,
                 from_image: bool = True, pose: bool = False, pose_strength: float = 0.9, pose_end: float = 0.8,
                 mask: bool = False, width: int = 832, height: int = 1216, lora: str | None = None,
                 lora_strength: float = 1.0) -> dict:
    """Nova Anime XL: img2img over a layout (or a sketch, or from noise when from_image is False), with up to four
    reference panels for the series' style (IP-Adapter, 'style transfer precise', averaged), an optional pose
    (OpenPose stick figure, ControlNet), an optional mask (repaint one person only), an optional hires pass, and
    the brightness finish. Image inputs, in order: layout, [mask], [pose], style references."""
    if not 0 <= style_refs <= 4:
        raise ValueError("Nova takes up to four style references")
    g: dict[str, dict] = {}
    if from_image:
        g["20"] = _n("LoadImage", "Layout", image="vyru_layout.png")
    if mask:
        g["21"] = _n("LoadImageMask", "Repaint here", image="vyru_mask.png", channel="red")
    if pose:
        g["22"] = _n("LoadImage", "Pose", image="vyru_pose.png")
    for i in range(style_refs):
        g[f"3{i}"] = _n("LoadImage", f"Style reference {i + 1}", image=f"vyru_style_{i + 1}.png")
        g[f"4{i}"] = _n("PrepImageForClipVision", f"Style reference {i + 1} for the adapter", image=[f"3{i}", 0],
                        interpolation="LANCZOS", crop_position="center", sharpening=0.0)
    g["1"] = _n("CheckpointLoaderSimple", ckpt_name=NOVA_CKPT)
    model, clip = ["1", 0], ["1", 1]
    if lora:   # a taught face (Teach Vyru her face)
        g["26"] = _n("LoraLoader", "Taught face", model=model, clip=clip, lora_name=lora, strength_model=lora_strength,
                     strength_clip=lora_strength)
        model, clip = ["26", 0], ["26", 1]
    g["2"] = _n("CLIPSetLastLayer", "Clip skip 2", clip=clip, stop_at_clip_layer=-2)
    if style_refs and style > 0:
        refs = ["40", 0]
        for i in range(1, style_refs):   # one batch of references, averaged by the adapter
            g[f"5{i}"] = _n("ImageBatch", image1=refs, image2=[f"4{i}", 0])
            refs = [f"5{i}", 0]
        g["6"] = _n("IPAdapterModelLoader", ipadapter_file=NOVA_IPADAPTER)
        g["7"] = _n("CLIPVisionLoader", clip_name=NOVA_CLIP_VISION)
        g["8"] = _n("IPAdapterAdvanced", "Series style", model=model, ipadapter=["6", 0], image=refs, weight=style,
                    weight_type="style transfer precise", combine_embeds="average", start_at=0.0, end_at=1.0,
                    embeds_scaling="V only", clip_vision=["7", 0])
        model = ["8", 0]
    g["9"] = _n("CLIPTextEncode", "Positive", clip=["2", 0], text=PROMPT)
    g["10"] = _n("CLIPTextEncode", "Negative", clip=["2", 0], text=NEGATIVE)
    positive, negative = ["9", 0], ["10", 0]
    if pose:
        g["11"] = _n("ControlNetLoader", control_net_name=NOVA_OPENPOSE)
        g["12"] = _n("ControlNetApplyAdvanced", "Pose", positive=positive, negative=negative, control_net=["11", 0],
                     image=["22", 0], strength=pose_strength, start_percent=0.0, end_percent=pose_end, vae=["1", 2])
        positive, negative = ["12", 0], ["12", 1]
    if from_image:
        g["13"] = _n("VAEEncode", "Layout to latent", pixels=["20", 0], vae=["1", 2])
    else:
        g["13"] = _n("EmptyLatentImage", "Size", width=width, height=height, batch_size=1)
    latent = ["13", 0]
    if mask:
        g["14"] = _n("SetLatentNoiseMask", samples=latent, mask=["21", 0])
        latent = ["14", 0]
    g["15"] = _n("KSampler", "Repaint", model=model, positive=positive, negative=negative, latent_image=latent, seed=41,
                 steps=steps, cfg=cfg, sampler_name="euler_ancestral", scheduler="normal",
                 denoise=denoise if from_image else 1.0)
    g["16"] = _n("VAEDecode", samples=["15", 0], vae=["1", 2])
    image = ["16", 0]
    if hires:
        g["17"] = _n("ImageScaleBy", "Hires: larger", image=image, upscale_method="lanczos", scale_by=hires)
        g["18"] = _n("VAEEncode", pixels=["17", 0], vae=["1", 2])
        g["19"] = _n("KSampler", "Hires", model=model, positive=positive, negative=negative, latent_image=["18", 0],
                     seed=41, steps=24, cfg=cfg, sampler_name="euler_ancestral", scheduler="normal", denoise=hires_denoise)
        g["23"] = _n("VAEDecode", samples=["19", 0], vae=["1", 2])
        image = ["23", 0]
    if brightness and abs(brightness - 1.0) > 1e-3:
        g["24"] = _n("AdjustBrightness", "Finish", images=image, factor=brightness)
        image = ["24", 0]
    g["25"] = _n("SaveImage", images=image, filename_prefix="vyru_panel")
    return g


# ------------------------------------------------------------------ realistic models (from ComfyUI's own example workflows)
ZIMAGE_UNET = "z_image_turbo_int8_convrot.safetensors"
QWEN3_4B = "qwen_3_4b.safetensors"
ZIMAGE_VAE = "ae.safetensors"
KLEIN_UNET = "flux-2-klein-4b-fp8.safetensors"
KLEIN_VAE = "flux2-vae.safetensors"


def zimage_txt2img(steps: int = 8, shift: float = 3.0) -> dict:
    """Z-Image Turbo, as ComfyUI's 'Z-Image Turbo int8' example: AuraFlow shift 3, 8 steps, CFG 1,
    res_multistep/simple, the negative zeroed out."""
    g = {
        "1": _n("UNETLoader", unet_name=ZIMAGE_UNET, weight_dtype="default"),
        "2": _n("ModelSamplingAuraFlow", model=["1", 0], shift=shift),
        "3": _n("CLIPLoader", clip_name=QWEN3_4B, type="lumina2", device="default"),
        "4": _n("VAELoader", vae_name=ZIMAGE_VAE),
        "5": _n("CLIPTextEncode", "Positive", clip=["3", 0], text=PROMPT),
        "6": _n("ConditioningZeroOut", "Negative (zeroed)", conditioning=["5", 0]),
        "7": _n("EmptySD3LatentImage", "Size", width=1024, height=1024, batch_size=1),
        "8": _n("KSampler", model=["2", 0], positive=["5", 0], negative=["6", 0], latent_image=["7", 0], seed=41,
                steps=steps, cfg=1.0, sampler_name="res_multistep", scheduler="simple", denoise=1.0),
        "9": _n("VAEDecode", samples=["8", 0], vae=["4", 0]),
        "10": _n("SaveImage", images=["9", 0], filename_prefix="vyru_zimage"),
    }
    return g


def klein_txt2img(width: int = 1024, height: int = 1024, steps: int = 4) -> dict:
    """FLUX.2 klein 4B (distilled), as ComfyUI's 'FLUX.2 klein text to image' example: 4 steps, CFG 1, euler,
    the FLUX.2 scheduler for the picture's size, the negative zeroed out."""
    return {
        "1": _n("UNETLoader", unet_name=KLEIN_UNET, weight_dtype="default"),
        "2": _n("CLIPLoader", clip_name=QWEN3_4B, type="flux2", device="default"),
        "3": _n("VAELoader", vae_name=KLEIN_VAE),
        "4": _n("CLIPTextEncode", "Positive", clip=["2", 0], text=PROMPT),
        "5": _n("ConditioningZeroOut", "Negative (zeroed)", conditioning=["4", 0]),
        "6": _n("CFGGuider", model=["1", 0], positive=["4", 0], negative=["5", 0], cfg=1.0),
        "7": _n("KSamplerSelect", sampler_name="euler"),
        "8": _n("Flux2Scheduler", steps=steps, width=width, height=height),
        "9": _n("RandomNoise", noise_seed=41),
        "10": _n("EmptyFlux2LatentImage", "Size", width=width, height=height, batch_size=1),
        "11": _n("SamplerCustomAdvanced", noise=["9", 0], guider=["6", 0], sampler=["7", 0], sigmas=["8", 0],
                 latent_image=["10", 0]),
        "12": _n("VAEDecode", samples=["11", 0], vae=["3", 0]),
        "13": _n("SaveImage", images=["12", 0], filename_prefix="vyru_klein"),
    }


# ---------------------------------------------------------------- lip sync: LTX-2.3 (image + voice -> talking video)
LTX_UNET = "ltx-2.3-22b-distilled-Q4_K_S.gguf"
LTX_TEXT = "gemma-3-12b-it-qat-Q4_K_M.gguf"
LTX_CONNECTORS = "ltx-2.3-22b-distilled_embeddings_connectors.safetensors"
LTX_VIDEO_VAE = "ltx-2.3-22b-distilled_video_vae.safetensors"
LTX_AUDIO_VAE = "ltx-2.3-22b-distilled_audio_vae.safetensors"
LTX_SIGMAS = "1.0, 0.99375, 0.9875, 0.98125, 0.975, 0.909375, 0.725, 0.421875, 0.0"   # the distilled model's 8 steps
LTX_NEGATIVE = "blurry, low quality, still frame, frozen face, closed mouth, scene cut, distorted mouth, extra limbs, text, watermark"


def ltx_frames(seconds: float, fps: int = 24) -> int:
    """LTX wants 8k + 1 frames."""
    return max(9, int(round(seconds * fps / 8.0)) * 8 + 1)


def ltx_lipsync(seconds: float = 5.0, width: int = 768, height: int = 512, fps: int = 24, image_strength: float = 0.7) -> dict:
    """LTX-2.3 distilled (GGUF, fits 12 GB with offloading): Picture 1 starts the clip and the voice is given
    (its latent is kept, not redrawn), so the character talks in time with it. From ComfyUI's own LTX-2.3
    image + audio template, one stage (no upscaler)."""
    frames = ltx_frames(seconds, fps)
    return {
        "1": _n("LoadImage", "Picture 1", image="vyru_picture_1.png"),
        "2": _n("ImageScale", image=["1", 0], upscale_method="lanczos", width=width, height=height, crop="center"),
        "3": _n("LTXVPreprocess", image=["2", 0], img_compression=18),
        "4": _n("UnetLoaderGGUF", unet_name=LTX_UNET),
        "5": _n("DualCLIPLoaderGGUF", clip_name1=LTX_TEXT, clip_name2=LTX_CONNECTORS, type="ltxv"),
        "6": _n("VAELoader", "Video VAE", vae_name=LTX_VIDEO_VAE),
        "7": _n("VAELoader", "Audio VAE", vae_name=LTX_AUDIO_VAE),
        "8": _n("CLIPTextEncode", "Prompt", clip=["5", 0], text=PROMPT),
        "9": _n("CLIPTextEncode", "Negative", clip=["5", 0], text=LTX_NEGATIVE),
        "10": _n("LTXVConditioning", positive=["8", 0], negative=["9", 0], frame_rate=float(fps)),
        "11": _n("EmptyLTXVLatentVideo", width=width, height=height, length=frames, batch_size=1),
        "12": _n("LTXVImgToVideoInplace", vae=["6", 0], image=["3", 0], latent=["11", 0], strength=image_strength,
                 bypass=False),
        "13": _n("LoadAudio", "Voice", audio="vyru_voice.wav"),
        "14": _n("TrimAudioDuration", audio=["13", 0], start_index=0.0, duration=float(seconds)),
        "15": _n("LTXVAudioVAEEncode", audio=["14", 0], audio_vae=["7", 0]),
        "16": _n("SolidMask", value=0.0, width=1024, height=1024),
        "17": _n("SetLatentNoiseMask", samples=["15", 0], mask=["16", 0]),
        "18": _n("LTXVConcatAVLatent", video_latent=["12", 0], audio_latent=["17", 0]),
        "19": _n("RandomNoise", noise_seed=42),
        "20": _n("KSamplerSelect", sampler_name="euler_ancestral_cfg_pp"),   # as ComfyUI's IA2V template (plain euler froze the mouth)
        "21": _n("ManualSigmas", sigmas=LTX_SIGMAS),
        "22": _n("CFGGuider", model=["4", 0], positive=["10", 0], negative=["10", 1], cfg=1.0),
        "23": _n("SamplerCustomAdvanced", noise=["19", 0], guider=["22", 0], sampler=["20", 0], sigmas=["21", 0],
                 latent_image=["18", 0]),
        "24": _n("LTXVSeparateAVLatent", av_latent=["23", 0]),
        "25": _n("VAEDecodeTiled", samples=["24", 0], vae=["6", 0], tile_size=768, overlap=64, temporal_size=4096,
                 temporal_overlap=4),
        "26": _n("CreateVideo", images=["25", 0], audio=["14", 0], fps=float(fps)),
        "27": _n("SaveVideo", video=["26", 0], filename_prefix="video/vyru_talking", **SAVE_VIDEO),
    }
