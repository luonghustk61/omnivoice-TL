#!/usr/bin/env python3
# Copyright    2026  Xiaomi Corp.        (authors:  Han Zhu)
#
# See ../../LICENSE for clarification regarding multiple authors
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""
Gradio demo for OmniVoice.

Supports voice cloning and voice design.

Usage:
    omnivoice-demo --model /path/to/checkpoint --port 8000
"""

import argparse
import json
import logging
import os
from pathlib import Path
from typing import Any, Dict

import gradio as gr
import numpy as np
import torch

from omnivoice import OmniVoice, OmniVoiceGenerationConfig
from omnivoice.utils.common import get_best_device
from omnivoice.utils.lang_map import LANG_NAMES, lang_display_name


# ---------------------------------------------------------------------------
# Language list — all 600+ supported languages
# ---------------------------------------------------------------------------
_ALL_LANGUAGES = ["Auto"] + sorted(lang_display_name(n) for n in LANG_NAMES)


# ---------------------------------------------------------------------------
# Local voice library
# ---------------------------------------------------------------------------
_VOICE_LIBRARY_EMPTY = "Upload manually / Tải audio thủ công"
_VOICE_LIBRARY_EXTS = {".wav", ".mp3", ".m4a", ".flac", ".ogg", ".aac"}


def _voice_library_dir() -> Path:
    return Path(os.environ.get("OMNIVOICE_VOICE_LIBRARY", "voice_library")).resolve()


def _scan_voice_library() -> Dict[str, Dict[str, str]]:
    """Return selectable local reference voices.

    Each audio file under voice_library becomes one dropdown entry. A sidecar
    .txt file with the same stem is used as the optional reference transcript.
    """
    root = _voice_library_dir()
    root.mkdir(parents=True, exist_ok=True)

    voices: Dict[str, Dict[str, str]] = {}
    for audio_path in sorted(root.rglob("*")):
        if not audio_path.is_file() or audio_path.suffix.lower() not in _VOICE_LIBRARY_EXTS:
            continue
        label = audio_path.relative_to(root).as_posix()
        text_path = audio_path.with_suffix(".txt")
        ref_text = text_path.read_text(encoding="utf-8").strip() if text_path.exists() else ""
        voices[label] = {"audio": str(audio_path), "text": ref_text}
    return voices


def _voice_library_choices() -> list[str]:
    return [_VOICE_LIBRARY_EMPTY] + list(_scan_voice_library().keys())


def _resolve_library_voice(choice: str | None) -> Dict[str, str] | None:
    if not choice or choice == _VOICE_LIBRARY_EMPTY:
        return None
    return _scan_voice_library().get(choice)


# ---------------------------------------------------------------------------
# Voice Design instruction templates
# ---------------------------------------------------------------------------
# Each option is displayed as "English / 中文".
# The model expects English for accents and Chinese for dialects.
_CATEGORIES = {
    "Gender / 性别": ["Male / 男", "Female / 女"],
    "Age / 年龄": [
        "Child / 儿童",
        "Teenager / 少年",
        "Young Adult / 青年",
        "Middle-aged / 中年",
        "Elderly / 老年",
    ],
    "Pitch / 音调": [
        "Very Low Pitch / 极低音调",
        "Low Pitch / 低音调",
        "Moderate Pitch / 中音调",
        "High Pitch / 高音调",
        "Very High Pitch / 极高音调",
    ],
    "Style / 风格": ["Whisper / 耳语"],
    "English Accent / 英文口音": [
        "American Accent / 美式口音",
        "Australian Accent / 澳大利亚口音",
        "British Accent / 英国口音",
        "Chinese Accent / 中国口音",
        "Canadian Accent / 加拿大口音",
        "Indian Accent / 印度口音",
        "Korean Accent / 韩国口音",
        "Portuguese Accent / 葡萄牙口音",
        "Russian Accent / 俄罗斯口音",
        "Japanese Accent / 日本口音",
    ],
    "Chinese Dialect / 中文方言": [
        "Henan Dialect / 河南话",
        "Shaanxi Dialect / 陕西话",
        "Sichuan Dialect / 四川话",
        "Guizhou Dialect / 贵州话",
        "Yunnan Dialect / 云南话",
        "Guilin Dialect / 桂林话",
        "Jinan Dialect / 济南话",
        "Shijiazhuang Dialect / 石家庄话",
        "Gansu Dialect / 甘肃话",
        "Ningxia Dialect / 宁夏话",
        "Qingdao Dialect / 青岛话",
        "Northeast Dialect / 东北话",
    ],
}

_ATTR_INFO = {
    "English Accent / 英文口音": "Only effective for English speech.",
    "Chinese Dialect / 中文方言": "Only effective for Chinese speech.",
}

_PRESET_EMPTY = "Custom / Tu chinh"
_VOICE_DESIGN_PRESETS = {
    "Female MC - warm young": [
        "Female / å¥³",
        "Young Adult / é’å¹´",
        "Moderate Pitch / ä¸­éŸ³è°ƒ",
        "American Accent / ç¾Žå¼å£éŸ³",
    ],
    "Female narrator - calm low": [
        "Female / å¥³",
        "Middle-aged / ä¸­å¹´",
        "Low Pitch / ä½ŽéŸ³è°ƒ",
        "American Accent / ç¾Žå¼å£éŸ³",
    ],
    "Female podcast - bright": [
        "Female / å¥³",
        "Young Adult / é’å¹´",
        "High Pitch / é«˜éŸ³è°ƒ",
        "Canadian Accent / åŠ æ‹¿å¤§å£éŸ³",
    ],
    "Female news - British": [
        "Female / å¥³",
        "Middle-aged / ä¸­å¹´",
        "Moderate Pitch / ä¸­éŸ³è°ƒ",
        "British Accent / è‹±å›½å£éŸ³",
    ],
    "Female soft whisper": [
        "Female / å¥³",
        "Young Adult / é’å¹´",
        "Low Pitch / ä½ŽéŸ³è°ƒ",
        "Whisper / è€³è¯­",
    ],
    "Female energetic teen": [
        "Female / å¥³",
        "Teenager / å°‘å¹´",
        "High Pitch / é«˜éŸ³è°ƒ",
        "American Accent / ç¾Žå¼å£éŸ³",
    ],
    "Female character - child": [
        "Female / å¥³",
        "Child / å„¿ç«¥",
        "Very High Pitch / æžé«˜éŸ³è°ƒ",
        "American Accent / ç¾Žå¼å£éŸ³",
    ],
    "Male announcer - deep": [
        "Male / ç”·",
        "Middle-aged / ä¸­å¹´",
        "Low Pitch / ä½ŽéŸ³è°ƒ",
        "American Accent / ç¾Žå¼å£éŸ³",
    ],
    "Male trailer - very deep": [
        "Male / ç”·",
        "Middle-aged / ä¸­å¹´",
        "Very Low Pitch / æžä½ŽéŸ³è°ƒ",
        "American Accent / ç¾Žå¼å£éŸ³",
    ],
    "Male audiobook - British": [
        "Male / ç”·",
        "Middle-aged / ä¸­å¹´",
        "Low Pitch / ä½ŽéŸ³è°ƒ",
        "British Accent / è‹±å›½å£éŸ³",
    ],
    "Male friendly young": [
        "Male / ç”·",
        "Young Adult / é’å¹´",
        "Moderate Pitch / ä¸­éŸ³è°ƒ",
        "Canadian Accent / åŠ æ‹¿å¤§å£éŸ³",
    ],
    "Male Indian English": [
        "Male / ç”·",
        "Young Adult / é’å¹´",
        "Moderate Pitch / ä¸­éŸ³è°ƒ",
        "Indian Accent / å°åº¦å£éŸ³",
    ],
    "Male elderly storyteller": [
        "Male / ç”·",
        "Elderly / è€å¹´",
        "Low Pitch / ä½ŽéŸ³è°ƒ",
        "British Accent / è‹±å›½å£éŸ³",
    ],
    "Male soft whisper": [
        "Male / ç”·",
        "Young Adult / é’å¹´",
        "Low Pitch / ä½ŽéŸ³è°ƒ",
        "Whisper / è€³è¯­",
    ],
    "Chinese female - standard young": [
        "Female / å¥³",
        "Young Adult / é’å¹´",
        "Moderate Pitch / ä¸­éŸ³è°ƒ",
    ],
    "Chinese male - standard deep": [
        "Male / ç”·",
        "Middle-aged / ä¸­å¹´",
        "Low Pitch / ä½ŽéŸ³è°ƒ",
    ],
    "Chinese female - Sichuan": [
        "Female / å¥³",
        "Young Adult / é’å¹´",
        "Moderate Pitch / ä¸­éŸ³è°ƒ",
        "Sichuan Dialect / å››å·è¯",
    ],
    "Chinese male - Henan": [
        "Male / ç”·",
        "Middle-aged / ä¸­å¹´",
        "Low Pitch / ä½ŽéŸ³è°ƒ",
        "Henan Dialect / æ²³å—è¯",
    ],
    "Chinese female - Northeast": [
        "Female / å¥³",
        "Middle-aged / ä¸­å¹´",
        "Moderate Pitch / ä¸­éŸ³è°ƒ",
        "Northeast Dialect / ä¸œåŒ—è¯",
    ],
    "Child cartoon bright": [
        "Child / å„¿ç«¥",
        "Very High Pitch / æžé«˜éŸ³è°ƒ",
    ],
    "Teen creator voice": [
        "Teenager / å°‘å¹´",
        "High Pitch / é«˜éŸ³è°ƒ",
        "American Accent / ç¾Žå¼å£éŸ³",
    ],
    "Calm neutral voice": [
        "Young Adult / é’å¹´",
        "Moderate Pitch / ä¸­éŸ³è°ƒ",
    ],
}


def _load_studio_archetypes() -> list[dict]:
    path = Path(__file__).with_name("studio_archetypes.json")
    if not path.exists():
        return []
    try:
        items = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        logging.exception("Could not load Studio voice archetypes from %s", path)
        return []
    return [
        item
        for item in items
        if item.get("name") and item.get("instruct")
    ]


def _studio_preset_label(item: dict, index: int) -> str:
    tag = "Featured" if item.get("is_featured") else "Gallery"
    language = item.get("language") or "Auto"
    use_case = str(item.get("use_case") or "voice").replace("_", " ").title()
    return f"{tag} - {item['name']} ({language} / {use_case}) #{index + 1}"


_STUDIO_ARCHETYPES = _load_studio_archetypes()
_STUDIO_PRESETS = {
    _studio_preset_label(item, index): item
    for index, item in enumerate(_STUDIO_ARCHETYPES)
}
_STUDIO_PRESET_BY_ID = {
    str(item.get("id")): label
    for label, item in _STUDIO_PRESETS.items()
    if item.get("id")
}
_VOICE_DESIGN_PRESET_CHOICES = (
    [_PRESET_EMPTY]
    + list(_VOICE_DESIGN_PRESETS.keys())
    + list(_STUDIO_PRESETS.keys())
)
_DEFAULT_PREVIEW_TEXT = (
    "Hello, this is a quick preview of the selected voice. "
    "Use this sample to compare tone, age, pitch, and accent."
)
_FAVORITES_PATH = Path(os.environ.get("OMNIVOICE_VOICE_FAVORITES", "voice_favorites.json")).resolve()
_USE_CASE_FILTERS = [
    "All",
    "narration",
    "conversational",
    "characters",
    "social",
    "entertainment",
    "advertisement",
    "informative",
]
_GENDER_FILTERS = ["All", "female", "male"]
_AGE_FILTERS = ["All", "child", "teenager", "young adult", "middle-aged", "elderly"]
_PITCH_FILTERS = [
    "All",
    "very low pitch",
    "low pitch",
    "moderate pitch",
    "high pitch",
    "very high pitch",
]
_LANGUAGE_FILTERS = ["All"] + sorted(
    {str(item.get("language")) for item in _STUDIO_ARCHETYPES if item.get("language")}
)


def _instruct_tokens(item: dict) -> set[str]:
    return {token.strip() for token in str(item.get("instruct", "")).split(",") if token.strip()}


_VOICE_DESIGN_ACCENTS = sorted(
    {
        token
        for item in _STUDIO_ARCHETYPES
        for token in _instruct_tokens(item)
        if token not in set(_GENDER_FILTERS + _AGE_FILTERS + _PITCH_FILTERS + ["whisper", "All"])
    }
)
_ACCENT_FILTERS = ["All", "Neutral"] + _VOICE_DESIGN_ACCENTS


def _favorite_key(label: str | None) -> str | None:
    if not label or label == _PRESET_EMPTY:
        return None
    item = _STUDIO_PRESETS.get(label)
    if item and item.get("id"):
        return f"studio:{item['id']}"
    if label in _VOICE_DESIGN_PRESETS:
        return f"local:{label}"
    return None


def _favorite_label_from_key(key: str) -> str | None:
    if key.startswith("studio:"):
        return _STUDIO_PRESET_BY_ID.get(key.split(":", 1)[1])
    if key.startswith("local:"):
        label = key.split(":", 1)[1]
        return label if label in _VOICE_DESIGN_PRESETS else None
    return None


def _load_favorite_keys() -> set[str]:
    if not _FAVORITES_PATH.exists():
        return set()
    try:
        data = json.loads(_FAVORITES_PATH.read_text(encoding="utf-8"))
    except Exception:
        logging.exception("Could not load voice favorites from %s", _FAVORITES_PATH)
        return set()
    return {str(item) for item in data if item}


def _save_favorite_keys(keys: set[str]) -> None:
    _FAVORITES_PATH.write_text(
        json.dumps(sorted(keys), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _label_is_favorite(label: str | None) -> bool:
    key = _favorite_key(label)
    return bool(key and key in _load_favorite_keys())


def _favorite_choices() -> list[str]:
    labels = [
        label
        for key in sorted(_load_favorite_keys())
        for label in [_favorite_label_from_key(key)]
        if label
    ]
    return [_PRESET_EMPTY] + labels


def _filtered_preset_choices(
    use_case="All",
    gender="All",
    age="All",
    pitch="All",
    accent="All",
    language="All",
    whisper_only=False,
    favorites_only=False,
) -> list[str]:
    favorite_keys = _load_favorite_keys()
    choices = [_PRESET_EMPTY]

    filters_active = any(
        [
            use_case != "All",
            gender != "All",
            age != "All",
            pitch != "All",
            accent != "All",
            language != "All",
            whisper_only,
        ]
    )

    if not filters_active:
        for label in _VOICE_DESIGN_PRESETS:
            key = _favorite_key(label)
            if not favorites_only or key in favorite_keys:
                choices.append(label)

    for label, item in _STUDIO_PRESETS.items():
        key = _favorite_key(label)
        if favorites_only and key not in favorite_keys:
            continue
        tokens = _instruct_tokens(item)
        if use_case != "All" and item.get("use_case") != use_case:
            continue
        if gender != "All" and gender not in tokens:
            continue
        if age != "All" and age not in tokens:
            continue
        if pitch != "All" and pitch not in tokens:
            continue
        if language != "All" and item.get("language") != language:
            continue
        if whisper_only and "whisper" not in tokens:
            continue
        if accent == "Neutral" and any(token in _VOICE_DESIGN_ACCENTS for token in tokens):
            continue
        if accent not in ("All", "Neutral") and accent not in tokens:
            continue
        choices.append(label)

    return choices

_PRESET_INDEX = {}
for _cat, _values in _CATEGORIES.items():
    for _value in _values:
        _PRESET_INDEX[_value] = (_cat, _value)
        if " / " in _value:
            _left, _right = _value.split(" / ", 1)
            _PRESET_INDEX[_left.lower()] = (_cat, _value)
            _PRESET_INDEX[_right] = (_cat, _value)
        else:
            _PRESET_INDEX[_value.lower()] = (_cat, _value)


def _resolve_preset_attr(attr: str) -> tuple[str, str] | None:
    return _PRESET_INDEX.get(attr) or _PRESET_INDEX.get(attr.split(" / ", 1)[0].lower())


# ---------------------------------------------------------------------------
# Argument parser
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="omnivoice-demo",
        description="Launch a Gradio demo for OmniVoice.",
        formatter_class=argparse.RawTextHelpFormatter,
    )
    parser.add_argument(
        "--model",
        default="k2-fsa/OmniVoice",
        help="Model checkpoint path or HuggingFace repo id.",
    )
    parser.add_argument(
        "--device", default=None, help="Device to use. Auto-detected if not specified."
    )
    parser.add_argument("--ip", default="0.0.0.0", help="Server IP (default: 0.0.0.0).")
    parser.add_argument(
        "--port", type=int, default=7860, help="Server port (default: 7860)."
    )
    parser.add_argument(
        "--root-path",
        default=None,
        help="Root path for reverse proxy.",
    )
    parser.add_argument(
        "--share", action="store_true", default=False, help="Create public link."
    )
    parser.add_argument(
        "--no-asr",
        action="store_true",
        default=False,
        help="Skip loading Whisper ASR model. Reference text auto-transcription"
        " will be unavailable.",
    )
    parser.add_argument(
        "--asr-model",
        default="openai/whisper-large-v3-turbo",
        help="ASR model path or HuggingFace repo id"
        " (default: openai/whisper-large-v3-turbo).",
    )
    return parser


# ---------------------------------------------------------------------------
# Build demo
# ---------------------------------------------------------------------------


def build_demo(
    model: OmniVoice,
    checkpoint: str,
    generate_fn=None,
) -> gr.Blocks:

    sampling_rate = model.sampling_rate

    # -- shared generation core --
    def _gen_core(
        text,
        language,
        ref_audio,
        instruct,
        num_step,
        guidance_scale,
        denoise,
        speed,
        duration,
        preprocess_prompt,
        postprocess_output,
        mode,
        ref_text=None,
    ):
        if not text or not text.strip():
            return None, "Please enter the text to synthesize."

        gen_config = OmniVoiceGenerationConfig(
            num_step=int(num_step or 32),
            guidance_scale=float(guidance_scale) if guidance_scale is not None else 2.0,
            denoise=bool(denoise) if denoise is not None else True,
            preprocess_prompt=bool(preprocess_prompt),
            postprocess_output=bool(postprocess_output),
        )

        lang = language if (language and language != "Auto") else None

        kw: Dict[str, Any] = dict(
            text=text.strip(), language=lang, generation_config=gen_config
        )

        if speed is not None and float(speed) != 1.0:
            kw["speed"] = float(speed)
        if duration is not None and float(duration) > 0:
            kw["duration"] = float(duration)

        if mode == "clone":
            if not ref_audio:
                return None, "Please upload a reference audio."
            kw["voice_clone_prompt"] = model.create_voice_clone_prompt(
                ref_audio=ref_audio,
                ref_text=ref_text,
            )

        if instruct and instruct.strip():
            kw["instruct"] = instruct.strip()

        try:
            audio = model.generate(**kw)
        except Exception as e:
            return None, f"Error: {type(e).__name__}: {e}"

        waveform = (audio[0] * 32767).astype(np.int16)
        return (sampling_rate, waveform), "Done."

    # Allow external wrappers (e.g. spaces.GPU for ZeroGPU Spaces)
    _gen = generate_fn if generate_fn is not None else _gen_core

    # =====================================================================
    # UI
    # =====================================================================
    theme = gr.themes.Soft(
        font=["Inter", "Arial", "sans-serif"],
    )
    css = """
    .gradio-container {max-width: 100% !important; font-size: 16px !important;}
    .gradio-container h1 {font-size: 1.5em !important;}
    .gradio-container .prose {font-size: 1.1em !important;}
    .compact-audio audio {height: 60px !important;}
    .compact-audio .waveform {min-height: 80px !important;}
    """

    # Reusable: language dropdown component
    def _lang_dropdown(label="Language (optional) / 语种 (可选)", value="Auto"):
        return gr.Dropdown(
            label=label,
            choices=_ALL_LANGUAGES,
            value=value,
            allow_custom_value=False,
            interactive=True,
            info="Keep as Auto to auto-detect the language.",
        )

    # Reusable: optional generation settings accordion
    def _gen_settings():
        with gr.Accordion("Generation Settings (optional)", open=False):
            sp = gr.Slider(
                0.5,
                1.5,
                value=1.0,
                step=0.05,
                label="Speed",
                info="1.0 = normal. >1 faster, <1 slower. Ignored if Duration is set.",
            )
            du = gr.Number(
                value=None,
                label="Duration (seconds)",
                info=(
                    "Leave empty to use speed."
                    " Set a fixed duration to override speed."
                ),
            )
            ns = gr.Slider(
                4,
                64,
                value=32,
                step=1,
                label="Inference Steps",
                info="Default: 32. Lower = faster, higher = better quality.",
            )
            dn = gr.Checkbox(
                label="Denoise",
                value=True,
                info="Default: enabled. Uncheck to disable denoising.",
            )
            gs = gr.Slider(
                0.0,
                4.0,
                value=2.0,
                step=0.1,
                label="Guidance Scale (CFG)",
                info="Default: 2.0.",
            )
            pp = gr.Checkbox(
                label="Preprocess Prompt",
                value=True,
                info="apply silence removal and trimming to the reference "
                "audio, add punctuation in the end of reference text (if not already)",
            )
            po = gr.Checkbox(
                label="Postprocess Output",
                value=True,
                info="Remove long silences from generated audio.",
            )
        return ns, gs, dn, sp, du, pp, po

    with gr.Blocks(theme=theme, css=css, title="OmniVoice Demo") as demo:
        gr.Markdown(
            """
# OmniVoice Demo

State-of-the-art text-to-speech model for **600+ languages**, supporting:

- **Voice Clone** — Clone any voice from a reference audio
- **Voice Design** — Create custom voices with speaker attributes

Built with [OmniVoice](https://github.com/k2-fsa/OmniVoice)
by Xiaomi AI Lab Next-gen Kaldi team.
"""
        )

        with gr.Tabs():
            # ==============================================================
            # Voice Clone
            # ==============================================================
            with gr.TabItem("Voice Clone"):
                with gr.Row():
                    with gr.Column(scale=1):
                        vc_text = gr.Textbox(
                            label="Text to Synthesize / 待合成文本",
                            lines=4,
                            placeholder="Enter the text you want to synthesize...",
                        )
                        vc_library = gr.Dropdown(
                            label="Voice Library / Thu vien giong",
                            choices=_voice_library_choices(),
                            value=_VOICE_LIBRARY_EMPTY,
                            interactive=True,
                            info=(
                                "Put reference voices in the voice_library folder. "
                                "Selecting one fills the reference audio below."
                            ),
                        )
                        vc_refresh_library = gr.Button("Refresh Voice Library")
                        vc_ref_audio = gr.Audio(
                            label="Reference Audio / 参考音频",
                            type="filepath",
                            elem_classes="compact-audio",
                        )
                        gr.Markdown(
                            "<span style='font-size:0.85em;color:#888;'>"
                            "Recommended: 3–10 seconds audio. "
                            "</span>"
                        )
                        vc_ref_text = gr.Textbox(
                            label=("Reference Text (optional)" " / 参考音频文本（可选）"),
                            lines=2,
                            placeholder="Transcript of the reference audio. Leave empty"
                            " to auto-transcribe via ASR models.",
                        )
                        vc_lang = _lang_dropdown("Language (optional) / 语种 (可选)")
                        with gr.Accordion("Instruct (optional)", open=False):
                            vc_instruct = gr.Textbox(label="Instruct", lines=2)
                        (
                            vc_ns,
                            vc_gs,
                            vc_dn,
                            vc_sp,
                            vc_du,
                            vc_pp,
                            vc_po,
                        ) = _gen_settings()
                        vc_btn = gr.Button("Generate / 生成", variant="primary")
                    with gr.Column(scale=1):
                        vc_audio = gr.Audio(
                            label="Output Audio / 合成结果",
                            type="numpy",
                        )
                        vc_status = gr.Textbox(label="Status / 状态", lines=2)

                def _clone_fn(
                    text,
                    lang,
                    library_choice,
                    ref_aud,
                    ref_text,
                    instruct,
                    ns,
                    gs,
                    dn,
                    sp,
                    du,
                    pp,
                    po,
                ):
                    selected_voice = _resolve_library_voice(library_choice)
                    if selected_voice:
                        ref_aud = selected_voice["audio"]
                        ref_text = ref_text or selected_voice["text"] or None
                    return _gen(
                        text,
                        lang,
                        ref_aud,
                        instruct,
                        ns,
                        gs,
                        dn,
                        sp,
                        du,
                        pp,
                        po,
                        mode="clone",
                        ref_text=ref_text or None,
                    )

                def _select_library_voice(library_choice):
                    selected_voice = _resolve_library_voice(library_choice)
                    if not selected_voice:
                        return None, ""
                    return selected_voice["audio"], selected_voice["text"]

                def _refresh_library():
                    return gr.update(
                        choices=_voice_library_choices(),
                        value=_VOICE_LIBRARY_EMPTY,
                    )

                vc_library.change(
                    _select_library_voice,
                    inputs=[vc_library],
                    outputs=[vc_ref_audio, vc_ref_text],
                )
                vc_refresh_library.click(
                    _refresh_library,
                    inputs=[],
                    outputs=[vc_library],
                )

                vc_btn.click(
                    _clone_fn,
                    inputs=[
                        vc_text,
                        vc_lang,
                        vc_library,
                        vc_ref_audio,
                        vc_ref_text,
                        vc_instruct,
                        vc_ns,
                        vc_gs,
                        vc_dn,
                        vc_sp,
                        vc_du,
                        vc_pp,
                        vc_po,
                    ],
                    outputs=[vc_audio, vc_status],
                )

            # ==============================================================
            # Voice Design
            # ==============================================================
            with gr.TabItem("Voice Design"):
                with gr.Row():
                    with gr.Column(scale=1):
                        vd_text = gr.Textbox(
                            label="Text to Synthesize / 待合成文本",
                            lines=4,
                            placeholder="Enter the text you want to synthesize...",
                        )
                        vd_lang = _lang_dropdown()
                        with gr.Row():
                            vd_filter_use_case = gr.Dropdown(
                                label="Category",
                                choices=_USE_CASE_FILTERS,
                                value="All",
                                interactive=True,
                            )
                            vd_filter_gender = gr.Dropdown(
                                label="Gender",
                                choices=_GENDER_FILTERS,
                                value="All",
                                interactive=True,
                            )
                            vd_filter_age = gr.Dropdown(
                                label="Age",
                                choices=_AGE_FILTERS,
                                value="All",
                                interactive=True,
                            )
                        with gr.Row():
                            vd_filter_pitch = gr.Dropdown(
                                label="Pitch",
                                choices=_PITCH_FILTERS,
                                value="All",
                                interactive=True,
                            )
                            vd_filter_accent = gr.Dropdown(
                                label="Accent / Dialect",
                                choices=_ACCENT_FILTERS,
                                value="All",
                                interactive=True,
                            )
                            vd_filter_language = gr.Dropdown(
                                label="Language",
                                choices=_LANGUAGE_FILTERS,
                                value="All",
                                interactive=True,
                            )
                        with gr.Row():
                            vd_filter_whisper = gr.Checkbox(
                                label="Whisper",
                                value=False,
                            )
                            vd_filter_favorites = gr.Checkbox(
                                label="Favorites only",
                                value=False,
                            )
                            vd_filter_reset = gr.Button("Reset Filters")
                        vd_preset = gr.Dropdown(
                            label="Designed Voice Preset / Mau giong co san",
                            choices=_filtered_preset_choices(),
                            value=_PRESET_EMPTY,
                            interactive=True,
                            info=(
                                f"Choose from local presets plus "
                                f"{len(_STUDIO_ARCHETYPES)} OmniVoice Studio Gallery voices."
                            ),
                        )
                        with gr.Row():
                            vd_favorite_btn = gr.Button("Save Favorite")
                            vd_unfavorite_btn = gr.Button("Remove Favorite")
                        vd_saved_favorites = gr.Dropdown(
                            label="Saved Favorite Voices / Danh sach giong da luu",
                            choices=_favorite_choices(),
                            value=_PRESET_EMPTY,
                            interactive=True,
                            info="Pick a saved voice here to load it back into the preset selector.",
                        )
                        vd_refresh_favorites = gr.Button("Refresh Favorites")
                        vd_favorite_status = gr.Textbox(
                            label="Favorite Status",
                            value="",
                            lines=1,
                            interactive=False,
                        )

                        _AUTO = "Auto"
                        vd_groups = []
                        for _cat, _choices in _CATEGORIES.items():
                            vd_groups.append(
                                gr.Dropdown(
                                    label=_cat,
                                    choices=[_AUTO] + _choices,
                                    value=_AUTO,
                                    info=_ATTR_INFO.get(_cat),
                                )
                            )

                        (
                            vd_ns,
                            vd_gs,
                            vd_dn,
                            vd_sp,
                            vd_du,
                            vd_pp,
                            vd_po,
                        ) = _gen_settings()
                        vd_btn = gr.Button("Generate / 生成", variant="primary")
                    with gr.Column(scale=1):
                        vd_audio = gr.Audio(
                            label="Output Audio / 合成结果",
                            type="numpy",
                        )
                        vd_status = gr.Textbox(label="Status / 状态", lines=2)
                        vd_preview_text = gr.Textbox(
                            label="Preview Script / Noi dung nghe thu",
                            value=_DEFAULT_PREVIEW_TEXT,
                            lines=3,
                        )
                        vd_preview_btn = gr.Button("Preview Selected Voice")
                        vd_preview_audio = gr.Audio(
                            label="Voice Preview / Nghe thu giong",
                            type="numpy",
                        )
                        vd_preview_status = gr.Textbox(
                            label="Preview Status / Trang thai nghe thu",
                            lines=2,
                        )

                def _build_instruct(groups):
                    """Extract instruct text from UI dropdowns.

                    Language unification and validation is handled by
                    _resolve_instruct inside _preprocess_all.
                    """
                    selected = [g for g in groups if g and g != "Auto"]
                    if not selected:
                        return None
                    parts = []
                    for v in selected:
                        if " / " in v:
                            en, zh = v.split(" / ", 1)
                            # Dialects have no English equivalent
                            if "Dialect" in v.split(" / ")[0]:
                                parts.append(zh.strip())
                            else:
                                parts.append(en.strip())
                        else:
                            parts.append(v)
                    return ", ".join(parts)

                def _favorite_status(preset):
                    key = _favorite_key(preset)
                    if not key:
                        return "Select a voice preset to save it as favorite."
                    return "Favorited" if _label_is_favorite(preset) else "Not favorited"

                def _update_preset_filter(
                    use_case,
                    gender,
                    age,
                    pitch,
                    accent,
                    language,
                    whisper_only,
                    favorites_only,
                    current_preset,
                ):
                    choices = _filtered_preset_choices(
                        use_case,
                        gender,
                        age,
                        pitch,
                        accent,
                        language,
                        whisper_only,
                        favorites_only,
                    )
                    value = current_preset if current_preset in choices else _PRESET_EMPTY
                    return (
                        gr.update(choices=choices, value=value),
                        f"{max(0, len(choices) - 1)} voices shown. {_favorite_status(value)}",
                    )

                def _reset_preset_filters():
                    choices = _filtered_preset_choices()
                    return (
                        "All",
                        "All",
                        "All",
                        "All",
                        "All",
                        "All",
                        False,
                        False,
                        gr.update(choices=choices, value=_PRESET_EMPTY),
                        f"{max(0, len(choices) - 1)} voices shown.",
                    )

                def _save_favorite(preset):
                    key = _favorite_key(preset)
                    if not key:
                        return (
                            "Select a voice preset first.",
                            gr.update(choices=_favorite_choices(), value=_PRESET_EMPTY),
                        )
                    favorites = _load_favorite_keys()
                    favorites.add(key)
                    _save_favorite_keys(favorites)
                    return (
                        f"Saved favorite: {preset}. Total saved: {len(favorites)}",
                        gr.update(choices=_favorite_choices(), value=preset),
                    )

                def _remove_favorite(preset):
                    key = _favorite_key(preset)
                    if not key:
                        return (
                            "Select a voice preset first.",
                            gr.update(choices=_favorite_choices(), value=_PRESET_EMPTY),
                        )
                    favorites = _load_favorite_keys()
                    favorites.discard(key)
                    _save_favorite_keys(favorites)
                    return (
                        f"Removed favorite: {preset}. Total saved: {len(favorites)}",
                        gr.update(choices=_favorite_choices(), value=_PRESET_EMPTY),
                    )

                def _refresh_favorites():
                    choices = _favorite_choices()
                    return (
                        gr.update(choices=choices, value=_PRESET_EMPTY),
                        f"{max(0, len(choices) - 1)} saved favorite voices.",
                    )

                def _load_saved_favorite(favorite_label):
                    if not favorite_label or favorite_label == _PRESET_EMPTY:
                        return (
                            gr.update(value=_PRESET_EMPTY),
                            *["Auto" for _ in _CATEGORIES],
                            _DEFAULT_PREVIEW_TEXT,
                            "Select a saved favorite voice.",
                        )
                    choices = _filtered_preset_choices()
                    preset_values = _apply_voice_preset(favorite_label)
                    return (
                        gr.update(choices=choices, value=favorite_label),
                        *preset_values[:-1],
                        f"Loaded favorite: {favorite_label}",
                    )

                def _apply_voice_preset(preset):
                    values = {cat: "Auto" for cat in _CATEGORIES}
                    attrs = _VOICE_DESIGN_PRESETS.get(preset)
                    studio_item = _STUDIO_PRESETS.get(preset)
                    if attrs is None and studio_item:
                        attrs = [
                            token.strip()
                            for token in studio_item["instruct"].split(",")
                            if token.strip()
                        ]
                    for attr in attrs or []:
                        item = _resolve_preset_attr(attr)
                        if item:
                            cat, value = item
                            values[cat] = value
                    preview_text = (
                        studio_item.get("sample_script")
                        if studio_item and studio_item.get("sample_script")
                        else _DEFAULT_PREVIEW_TEXT
                    )
                    return [values[cat] for cat in _CATEGORIES] + [
                        preview_text,
                        _favorite_status(preset),
                    ]

                def _preset_instruct_and_language(preset, lang):
                    studio_item = _STUDIO_PRESETS.get(preset)
                    if studio_item:
                        chosen_lang = lang
                        if chosen_lang == "Auto" and studio_item.get("language"):
                            chosen_lang = studio_item["language"]
                        return studio_item["instruct"], chosen_lang

                    if preset and preset != _PRESET_EMPTY:
                        resolved_attrs = [
                            item[1]
                            for attr in _VOICE_DESIGN_PRESETS.get(preset, [])
                            for item in [_resolve_preset_attr(attr)]
                            if item
                        ]
                        return _build_instruct(resolved_attrs), lang

                    return None, lang

                def _design_fn(text, lang, preset, ns, gs, dn, sp, du, pp, po, *groups):
                    preset_instruct, lang = _preset_instruct_and_language(preset, lang)

                    if preset and preset != _PRESET_EMPTY and all(
                        not g or g == "Auto" for g in groups
                    ):
                        instruct = preset_instruct
                    else:
                        instruct = _build_instruct(groups)
                    return _gen(
                        text,
                        lang,
                        None,
                        instruct,
                        ns,
                        gs,
                        dn,
                        sp,
                        du,
                        pp,
                        po,
                        mode="design",
                    )

                def _preview_design_fn(preview_text, lang, preset, *groups):
                    if not preset or preset == _PRESET_EMPTY:
                        instruct = _build_instruct(groups)
                    else:
                        instruct, lang = _preset_instruct_and_language(preset, lang)

                    if not instruct:
                        return None, "Please select a designed voice preset or attributes first."

                    text = (preview_text or "").strip() or _DEFAULT_PREVIEW_TEXT
                    return _gen(
                        text,
                        lang,
                        None,
                        instruct,
                        16,
                        2.0,
                        True,
                        1.0,
                        None,
                        True,
                        True,
                        mode="design",
                    )

                vd_preset.change(
                    _apply_voice_preset,
                    inputs=[vd_preset],
                    outputs=vd_groups + [vd_preview_text, vd_favorite_status],
                )

                _filter_inputs = [
                    vd_filter_use_case,
                    vd_filter_gender,
                    vd_filter_age,
                    vd_filter_pitch,
                    vd_filter_accent,
                    vd_filter_language,
                    vd_filter_whisper,
                    vd_filter_favorites,
                    vd_preset,
                ]
                for _filter_control in _filter_inputs[:-1]:
                    _filter_control.change(
                        _update_preset_filter,
                        inputs=_filter_inputs,
                        outputs=[vd_preset, vd_favorite_status],
                    )

                vd_filter_reset.click(
                    _reset_preset_filters,
                    inputs=[],
                    outputs=[
                        vd_filter_use_case,
                        vd_filter_gender,
                        vd_filter_age,
                        vd_filter_pitch,
                        vd_filter_accent,
                        vd_filter_language,
                        vd_filter_whisper,
                        vd_filter_favorites,
                        vd_preset,
                        vd_favorite_status,
                    ],
                )

                vd_favorite_btn.click(
                    _save_favorite,
                    inputs=[vd_preset],
                    outputs=[vd_favorite_status, vd_saved_favorites],
                )
                vd_unfavorite_btn.click(
                    _remove_favorite,
                    inputs=[vd_preset],
                    outputs=[vd_favorite_status, vd_saved_favorites],
                )
                vd_refresh_favorites.click(
                    _refresh_favorites,
                    inputs=[],
                    outputs=[vd_saved_favorites, vd_favorite_status],
                )
                vd_saved_favorites.change(
                    _load_saved_favorite,
                    inputs=[vd_saved_favorites],
                    outputs=[vd_preset] + vd_groups + [vd_preview_text, vd_favorite_status],
                )

                vd_btn.click(
                    _design_fn,
                    inputs=[
                        vd_text,
                        vd_lang,
                        vd_preset,
                        vd_ns,
                        vd_gs,
                        vd_dn,
                        vd_sp,
                        vd_du,
                        vd_pp,
                        vd_po,
                    ]
                    + vd_groups,
                    outputs=[vd_audio, vd_status],
                )

                vd_preview_btn.click(
                    _preview_design_fn,
                    inputs=[vd_preview_text, vd_lang, vd_preset] + vd_groups,
                    outputs=[vd_preview_audio, vd_preview_status],
                )

    return demo


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main(argv=None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(name)s %(levelname)s: %(message)s",
    )
    parser = build_parser()
    args = parser.parse_args(argv)

    device = args.device or get_best_device()

    checkpoint = args.model
    if not checkpoint:
        parser.print_help()
        return 0
    logging.info(f"Loading model from {checkpoint}, device={device} ...")
    model = OmniVoice.from_pretrained(
        checkpoint,
        device_map=device,
        dtype=torch.float16,
        load_asr=not args.no_asr,
        asr_model_name=args.asr_model,
    )
    print("Model loaded.")

    demo = build_demo(model, checkpoint)

    demo.queue().launch(
        server_name=args.ip,
        server_port=args.port,
        share=args.share,
        root_path=args.root_path,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
