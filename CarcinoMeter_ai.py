# =============================================================================
# INFLAMMAHUB: CarcinoMeter AI Segmentation Module
# Author: Beatriz Carvalho <beacarvalho@biof.ufrj.br>
# Description: Modular ONNX + JSON inference engine for deep learning-based
#              organoid and spheroid segmentation inside CarcinoMeter.
# =============================================================================

# =============================================================================
# 1. IMPORTS & DEPENDENCIES
# =============================================================================
import json
from pathlib import Path
import cv2
import numpy as np

try:
    import onnxruntime as ort

    ONNX_AVAILABLE = True
    ONNX_IMPORT_ERROR = None
except ImportError as exc:
    ort = None
    ONNX_AVAILABLE = False
    ONNX_IMPORT_ERROR = str(exc)

# =============================================================================
# 2. MODULE CONSTANTS
# =============================================================================
_INTERPOLATION_MAP = {
    "INTER_NEAREST": cv2.INTER_NEAREST,
    "INTER_LINEAR": cv2.INTER_LINEAR,
    "INTER_AREA": cv2.INTER_AREA,
    "INTER_CUBIC": cv2.INTER_CUBIC,
    "INTER_LANCZOS4": cv2.INTER_LANCZOS4,
}


# =============================================================================
# 3. HELPER FUNCTIONS
# =============================================================================
def _get_interpolation(name, default):
    if not name:
        return default
    return _INTERPOLATION_MAP.get(str(name).upper(), default)


def _is_positive_int(val):
    return isinstance(val, (int, np.integer)) and int(val) > 0


def _estimate_border_median(img):
    """Estimates background intensity from the outer border pixels."""
    if img.ndim == 2:
        borders = np.concatenate([img[0, :], img[-1, :], img[:, 0], img[:, -1]])
        return float(np.median(borders))
    borders = np.concatenate(
        [img[0, :, :], img[-1, :, :], img[:, 0, :], img[:, -1, :]], axis=0
    )
    return [float(v) for v in np.median(borders, axis=0)]


def _compute_tile_starts(total_len, tile_size, min_overlap=0.15):
    """Computes evenly spaced tile start indices covering [0, total_len]."""
    if total_len <= tile_size:
        return [0]
    max_stride = max(1, int(round(tile_size * (1.0 - min_overlap))))
    n_tiles = int(np.ceil((total_len - tile_size) / float(max_stride))) + 1
    starts = np.linspace(0, total_len - tile_size, n_tiles)
    return [int(round(s)) for s in starts]


def _make_1d_blend_weight(length, feather_left, feather_right, feather_frac=0.12):
    """
    Creates a 1D blending weight vector that stays 1.0 on real image borders
    and smoothly tapers near internal tile cuts to avoid seam artifacts.
    """
    w = np.ones(length, dtype=np.float32)
    feather = max(1, int(round(length * feather_frac)))
    feather = min(feather, max(1, length // 3))

    if feather_left and feather > 1:
        w[:feather] = np.linspace(0.1, 1.0, feather, dtype=np.float32)
    if feather_right and feather > 1:
        w[-feather:] = np.minimum(
            w[-feather:], np.linspace(1.0, 0.1, feather, dtype=np.float32)
        )
    return w


def resolve_model_pair(selected_path):
    """
    Given either a .json or .onnx file path, attempts to locate its companion
    file in the same directory.

    Returns:
        tuple: (onnx_path, json_path) where either element may be None.
    """
    path = Path(selected_path).resolve()
    suffix = path.suffix.lower()

    if suffix == ".json":
        json_path = path
        onnx_path = None
        try:
            cfg = json.loads(json_path.read_text(encoding="utf-8"))
            onnx_name = cfg.get("onnx_file")
            if onnx_name:
                candidate = json_path.parent / onnx_name
                if candidate.exists():
                    onnx_path = candidate
        except Exception:
            pass

        if onnx_path is None:
            same_stem = json_path.with_suffix(".onnx")
            if same_stem.exists():
                onnx_path = same_stem
        return onnx_path, json_path

    if suffix == ".onnx":
        onnx_path = path
        same_stem = onnx_path.with_suffix(".json")
        json_path = same_stem if same_stem.exists() else None
        return onnx_path, json_path

    return None, None


# =============================================================================
# 4. ONNX SEGMENTATION MODEL RUNNER
# =============================================================================
class ONNXSegmentationModel:
    """
    Loads an ONNX semantic segmentation model along with its JSON contract and
    produces binary masks aligned to the original image dimensions.
    """

    def __init__(
        self,
        onnx_path,
        json_path,
        threshold_override=None,
        crop_height_override=None,
    ):
        if not ONNX_AVAILABLE:
            raise ImportError(
                "The 'onnxruntime' library is not installed. "
                "Install it with 'pip install onnxruntime' to enable AI models.\n"
                f"Details: {ONNX_IMPORT_ERROR}"
            )

        self.onnx_path = Path(onnx_path).resolve()
        self.json_path = Path(json_path).resolve()

        if not self.onnx_path.exists():
            raise FileNotFoundError(f"ONNX model file not found: {self.onnx_path}")
        if not self.json_path.exists():
            raise FileNotFoundError(f"Model config JSON not found: {self.json_path}")

        self.config = self._load_and_validate_json(self.json_path)
        self.model_name = str(
            self.config.get("model_name") or self.onnx_path.stem
        ).strip()

        # Initialize ONNX Runtime session first so metadata can fill/validate defaults
        self.session = self._create_session(self.onnx_path)

        in_cfg = self.config.get("input", {})
        prep_cfg = self.config.get("preprocessing", {})
        out_cfg = self.config.get("output", {})

        self.input_name = self._resolve_io_name(
            in_cfg.get("tensor_name"), [i.name for i in self.session.get_inputs()]
        )
        self.output_name = self._resolve_io_name(
            out_cfg.get("tensor_name"), [o.name for o in self.session.get_outputs()]
        )
        onnx_in_meta = next(
            i for i in self.session.get_inputs() if i.name == self.input_name
        )
        onnx_shape = list(onnx_in_meta.shape) if onnx_in_meta.shape else []

        # Infer layout, dtype, channels, and spatial size (JSON overrides ONNX defaults)
        self.input_layout = self._resolve_layout(in_cfg.get("layout"), onnx_shape)
        self.input_dtype = self._resolve_dtype(in_cfg.get("dtype"), onnx_in_meta.type)
        self.in_channels, self.target_h, self.target_w = self._resolve_input_dims(
            in_cfg, prep_cfg, onnx_shape, self.input_layout
        )
        self._validate_against_onnx_shape(onnx_shape)

        self.color_order = str(in_cfg.get("color_order", "RGB")).upper()
        self.norm_cfg = in_cfg.get("normalization", {})
        if not isinstance(self.norm_cfg, dict):
            self.norm_cfg = {"type": str(self.norm_cfg)}

        # Spatial preprocessing mode
        # When square_center_crop is True, overlapping square tiling is enabled by
        # default so wide/tall images never chop off spheroid edges, unless the JSON
        # explicitly sets overlap_tiles=false or strict_center_crop=true.
        self.square_center_crop = bool(prep_cfg.get("square_center_crop", False))
        self.strict_center_crop = bool(prep_cfg.get("strict_center_crop", False))
        if "overlap_tiles" in prep_cfg:
            self.overlap_tiles = bool(prep_cfg["overlap_tiles"])
        elif "horizontal_overlap_tiles" in prep_cfg:
            self.overlap_tiles = bool(prep_cfg["horizontal_overlap_tiles"])
        else:
            self.overlap_tiles = self.square_center_crop and not self.strict_center_crop

        self.tile_min_overlap = float(prep_cfg.get("tile_min_overlap", 0.15))
        self.letterbox = bool(prep_cfg.get("letterbox", False))
        self.letterbox_pad_mode = str(
            prep_cfg.get("letterbox_pad_mode", "border_median")
        ).lower()
        self.letterbox_pad_value = prep_cfg.get("letterbox_pad_value", 0)

        self.default_crop_height_limit = prep_cfg.get("crop_height_limit_px", None)
        self.crop_height_override = crop_height_override
        self.resize_interp = _get_interpolation(
            prep_cfg.get("resize_interpolation"), cv2.INTER_AREA
        )

        # Output postprocessing configuration
        self.output_layout = str(out_cfg.get("layout", self.input_layout)).upper()
        self.is_logits = bool(out_cfg.get("is_logits", False))
        if "activation" in out_cfg:
            self.output_activation = str(out_cfg["activation"]).lower()
        elif self.is_logits:
            self.output_activation = "auto_logits"
        elif out_cfg.get("value_range") == [0.0, 1.0]:
            self.output_activation = "none"
        else:
            self.output_activation = "auto"

        self.target_class_index = int(out_cfg.get("target_class_index", 1))
        self.default_threshold = float(out_cfg.get("threshold", 0.50))
        self.threshold = (
            float(threshold_override)
            if threshold_override is not None
            else self.default_threshold
        )
        self.restore_to_original_size = bool(
            out_cfg.get("restore_to_original_size", True)
        )
        self.restore_interp = _get_interpolation(
            out_cfg.get("restore_interpolation"), cv2.INTER_NEAREST
        )

    # -------------------------------------------------------------------------
    # INITIALIZATION & VALIDATION HELPERS
    # -------------------------------------------------------------------------
    @staticmethod
    def _load_and_validate_json(json_path):
        try:
            data = json.loads(Path(json_path).read_text(encoding="utf-8"))
        except Exception as exc:
            raise ValueError(f"Invalid JSON configuration file: {exc}") from exc

        if not isinstance(data, dict):
            raise ValueError("Model configuration JSON must contain a JSON object.")

        fmt = str(data.get("format", "onnx")).lower()
        if fmt != "onnx":
            raise ValueError(
                f"Unsupported model format '{fmt}'. Only 'onnx' models are supported."
            )
        return data

    @staticmethod
    def _create_session(onnx_path):
        sess_options = ort.SessionOptions()
        sess_options.graph_optimization_level = (
            ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        )
        sess_options.intra_op_num_threads = 0
        providers = ["CPUExecutionProvider"]

        try:
            return ort.InferenceSession(
                str(onnx_path), sess_options=sess_options, providers=providers
            )
        except Exception as path_exc:
            has_external_data = (
                Path(onnx_path).parent / f"{Path(onnx_path).name}.data"
            ).exists()
            if has_external_data:
                raise RuntimeError(
                    f"Failed to load ONNX model with external data: {path_exc}"
                ) from path_exc
            try:
                model_bytes = Path(onnx_path).read_bytes()
                return ort.InferenceSession(
                    model_bytes, sess_options=sess_options, providers=providers
                )
            except Exception as bytes_exc:
                raise RuntimeError(
                    f"Failed to initialize ONNX Runtime session: {bytes_exc}"
                ) from bytes_exc

    @staticmethod
    def _resolve_io_name(preferred, available):
        if not available:
            raise RuntimeError("ONNX model exposes no valid input/output tensors.")
        if preferred and preferred in available:
            return preferred
        return available[0]

    @staticmethod
    def _resolve_layout(json_layout, onnx_shape):
        if json_layout:
            layout = str(json_layout).upper()
            if layout in ("NCHW", "NHWC"):
                return layout
        if len(onnx_shape) == 4:
            c_first = onnx_shape[1]
            c_last = onnx_shape[3]
            if _is_positive_int(c_last) and int(c_last) in (1, 3) and not (
                _is_positive_int(c_first) and int(c_first) in (1, 3)
            ):
                return "NHWC"
        return "NCHW"

    @staticmethod
    def _resolve_dtype(json_dtype, onnx_type):
        if json_dtype:
            return (
                np.float16
                if str(json_dtype).lower() == "float16"
                else np.float32
            )
        if onnx_type and "float16" in str(onnx_type).lower():
            return np.float16
        return np.float32

    @staticmethod
    def _resolve_input_dims(in_cfg, prep_cfg, onnx_shape, layout):
        in_shape = in_cfg.get("shape")
        c_val = in_cfg.get("channels")
        h_val, w_val = None, None

        if isinstance(in_shape, (list, tuple)) and len(in_shape) == 4:
            if layout == "NHWC":
                h_val, w_val = in_shape[1], in_shape[2]
                if c_val is None:
                    c_val = in_shape[3]
            else:
                if c_val is None:
                    c_val = in_shape[1]
                h_val, w_val = in_shape[2], in_shape[3]

        resize_to = prep_cfg.get("resize_to")
        if isinstance(resize_to, (list, tuple)) and len(resize_to) == 2:
            h_val, w_val = resize_to[0], resize_to[1]

        # Fill missing values from ONNX graph metadata if available
        if len(onnx_shape) == 4:
            if layout == "NHWC":
                if not _is_positive_int(h_val) and _is_positive_int(onnx_shape[1]):
                    h_val = onnx_shape[1]
                if not _is_positive_int(w_val) and _is_positive_int(onnx_shape[2]):
                    w_val = onnx_shape[2]
                if not _is_positive_int(c_val) and _is_positive_int(onnx_shape[3]):
                    c_val = onnx_shape[3]
            else:
                if not _is_positive_int(c_val) and _is_positive_int(onnx_shape[1]):
                    c_val = onnx_shape[1]
                if not _is_positive_int(h_val) and _is_positive_int(onnx_shape[2]):
                    h_val = onnx_shape[2]
                if not _is_positive_int(w_val) and _is_positive_int(onnx_shape[3]):
                    w_val = onnx_shape[3]

        channels = int(c_val) if _is_positive_int(c_val) else 1
        target_h = int(h_val) if _is_positive_int(h_val) else 512
        target_w = int(w_val) if _is_positive_int(w_val) else 512
        return channels, target_h, target_w

    def _validate_against_onnx_shape(self, onnx_shape):
        if not onnx_shape:
            return
        if len(onnx_shape) != 4:
            raise ValueError(
                f"ONNX input '{self.input_name}' expects rank {len(onnx_shape)}, "
                f"but 4D image tensor is required."
            )

        if self.input_layout == "NHWC":
            exp_h, exp_w, exp_c = onnx_shape[1], onnx_shape[2], onnx_shape[3]
        else:
            exp_c, exp_h, exp_w = onnx_shape[1], onnx_shape[2], onnx_shape[3]

        if _is_positive_int(exp_c) and int(exp_c) != self.in_channels:
            raise ValueError(
                f"Channel mismatch: ONNX expects {int(exp_c)} channel(s), "
                f"but JSON configured {self.in_channels}."
            )
        if _is_positive_int(exp_h) and int(exp_h) != self.target_h:
            raise ValueError(
                f"Height mismatch: ONNX expects {int(exp_h)} px, "
                f"but JSON configured {self.target_h} px."
            )
        if _is_positive_int(exp_w) and int(exp_w) != self.target_w:
            raise ValueError(
                f"Width mismatch: ONNX expects {int(exp_w)} px, "
                f"but JSON configured {self.target_w} px."
            )

    def get_filter_label(self):
        """Returns identifier recorded in the CSV 'Filter' column."""
        return self.model_name

    def get_summary(self):
        """Returns a short summary for the GUI status label."""
        if self.overlap_tiles:
            mode_tag = "tiled"
        elif self.letterbox:
            mode_tag = "letterbox"
        elif self.square_center_crop:
            mode_tag = "crop"
        else:
            mode_tag = "resize"
        return (
            f"{self.model_name} "
            f"({self.target_w}x{self.target_h} | thr={self.threshold:.2f} | {mode_tag})"
        )

    # -------------------------------------------------------------------------
    # PREPROCESSING
    # -------------------------------------------------------------------------
    def _prepare_channels(self, img):
        """Converts input image to the channel count and color order expected."""
        if self.in_channels == 1:
            if img.ndim == 2:
                return img
            if img.shape[2] == 4:
                return cv2.cvtColor(img, cv2.COLOR_BGRA2GRAY)
            return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

        if self.in_channels == 3:
            if img.ndim == 2:
                img_bgr = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
            elif img.shape[2] == 4:
                img_bgr = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
            else:
                img_bgr = img
            if self.color_order == "BGR":
                return img_bgr
            return cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)

        raise ValueError(f"Unsupported input channel count: {self.in_channels}")

    def _get_effective_crop_limit(self, orig_h):
        if self.crop_height_override is not None:
            return (
                orig_h
                if int(self.crop_height_override) <= 0
                else int(self.crop_height_override)
            )
        if (
            self.default_crop_height_limit is not None
            and int(self.default_crop_height_limit) > 0
        ):
            return int(self.default_crop_height_limit)
        return orig_h

    def _get_letterbox_pad_value(self, resized_img):
        if self.letterbox_pad_mode in ("zero", "black"):
            return 0 if resized_img.ndim == 2 else [0, 0, 0]
        if self.letterbox_pad_mode == "constant":
            val = self.letterbox_pad_value
            if resized_img.ndim == 2:
                return float(val[0]) if isinstance(val, (list, tuple)) else float(val)
            if isinstance(val, (list, tuple)) and len(val) == 3:
                return [float(v) for v in val]
            return [float(val)] * 3
        return _estimate_border_median(resized_img)

    def _spatial_preprocess(self, img):
        orig_h, orig_w = img.shape[:2]

        if self.square_center_crop and self.strict_center_crop:
            limit_h = self._get_effective_crop_limit(orig_h)
            side = max(1, min(orig_h, orig_w, limit_h))
            x1 = max(0, (orig_w - side) // 2)
            y1 = max(0, (orig_h - side) // 2)
            x2 = x1 + side
            y2 = y1 + side
            cropped = img[y1:y2, x1:x2]
            resized = cv2.resize(
                cropped,
                (self.target_w, self.target_h),
                interpolation=self.resize_interp,
            )
            meta = {
                "mode": "square_center_crop",
                "orig_hw": (orig_h, orig_w),
                "box": (x1, y1, x2, y2, side),
            }
            return resized, meta

        if self.letterbox:
            scale = min(
                self.target_w / float(orig_w), self.target_h / float(orig_h)
            )
            new_w = max(1, int(round(orig_w * scale)))
            new_h = max(1, int(round(orig_h * scale)))
            resized = cv2.resize(
                img, (new_w, new_h), interpolation=self.resize_interp
            )

            pad_w = self.target_w - new_w
            pad_h = self.target_h - new_h
            top = pad_h // 2
            bottom = pad_h - top
            left = pad_w // 2
            right = pad_w - left
            bg_val = self._get_letterbox_pad_value(resized)
            padded = cv2.copyMakeBorder(
                resized,
                top,
                bottom,
                left,
                right,
                cv2.BORDER_CONSTANT,
                value=bg_val,
            )
            meta = {
                "mode": "letterbox",
                "orig_hw": (orig_h, orig_w),
                "pad": (top, left, new_h, new_w),
            }
            return padded, meta

        resized = cv2.resize(
            img,
            (self.target_w, self.target_h),
            interpolation=self.resize_interp,
        )
        meta = {"mode": "direct_resize", "orig_hw": (orig_h, orig_w)}
        return resized, meta

    def _normalize(self, img):
        img_f = img.astype(np.float32)
        norm_type = str(self.norm_cfg.get("type", "scale_0_1")).lower()

        if norm_type in ("zscore_clip_scale", "zscore_clip"):
            mean = float(np.mean(img_f))
            std = float(np.std(img_f))
            eps = float(self.norm_cfg.get("low_std_epsilon", 1e-6))
            if std > eps:
                clip_range = self.norm_cfg.get("clip_range", [-4.0, 4.0])
                c_min, c_max = float(clip_range[0]), float(clip_range[1])
                div = float(self.norm_cfg.get("divide_by", 4.0))
                return np.clip((img_f - mean) / std, c_min, c_max) / div
            return (img_f / 127.5) - 1.0

        if norm_type in ("zscore", "zscore_per_image"):
            mean = float(np.mean(img_f))
            std = float(np.std(img_f))
            eps = float(self.norm_cfg.get("low_std_epsilon", 1e-6))
            if std > eps:
                return (img_f - mean) / std
            return img_f - mean

        if norm_type in ("scale_0_1", "minmax_0_1", "unit"):
            return img_f / 255.0

        if norm_type in ("scale_minus1_1", "minus1_1"):
            return (img_f / 127.5) - 1.0

        if norm_type in ("mean_std", "imagenet"):
            default_mean = (
                [0.485, 0.456, 0.406] if self.in_channels == 3 else [0.5]
            )
            default_std = (
                [0.229, 0.224, 0.225] if self.in_channels == 3 else [0.5]
            )
            mean = np.asarray(
                self.norm_cfg.get("mean", default_mean), dtype=np.float32
            )
            std = np.asarray(
                self.norm_cfg.get("std", default_std), dtype=np.float32
            )
            scale_first = bool(self.norm_cfg.get("scale_0_1_first", True))
            base = (img_f / 255.0) if scale_first else img_f
            return (base - mean) / np.maximum(std, 1e-6)

        if norm_type == "none":
            return img_f

        raise ValueError(f"Unsupported normalization type in JSON: '{norm_type}'")

    def _to_tensor(self, img_norm):
        if self.input_layout == "NHWC":
            if img_norm.ndim == 2:
                tensor = img_norm[np.newaxis, :, :, np.newaxis]
            else:
                tensor = img_norm[np.newaxis, :, :, :]
        else:
            if img_norm.ndim == 2:
                tensor = img_norm[np.newaxis, np.newaxis, :, :]
            else:
                tensor = np.transpose(img_norm, (2, 0, 1))[np.newaxis, :, :, :]
        return np.ascontiguousarray(tensor, dtype=self.input_dtype)

    # -------------------------------------------------------------------------
    # INFERENCE & POSTPROCESSING
    # -------------------------------------------------------------------------
    def _run_session_prob(self, img_resized):
        img_norm = self._normalize(img_resized)
        input_tensor = self._to_tensor(img_norm)
        raw_out = self.session.run(
            [self.output_name], {self.input_name: input_tensor}
        )[0]
        return self._extract_prob_map(raw_out)

    def _extract_prob_map(self, raw_output):
        arr = np.asarray(raw_output, dtype=np.float32)

        def _needs_auto_activation(x):
            return float(np.min(x)) < -0.05 or float(np.max(x)) > 1.05

        if arr.ndim == 4:
            if self.output_layout == "NHWC":
                channels = arr.shape[3]
                if channels == 1:
                    prob = arr[0, :, :, 0]
                    is_multiclass = False
                else:
                    is_multiclass = True
                    apply_sm = self.output_activation in (
                        "softmax",
                        "auto_logits",
                    ) or (
                        self.output_activation == "auto"
                        and _needs_auto_activation(arr[0])
                    )
                    if apply_sm:
                        shifted = arr[0] - np.max(arr[0], axis=-1, keepdims=True)
                        exps = np.exp(shifted)
                        probs = exps / np.sum(exps, axis=-1, keepdims=True)
                        prob = probs[:, :, self.target_class_index]
                    else:
                        prob = arr[0, :, :, self.target_class_index]
            else:
                channels = arr.shape[1]
                if channels == 1:
                    prob = arr[0, 0, :, :]
                    is_multiclass = False
                else:
                    is_multiclass = True
                    apply_sm = self.output_activation in (
                        "softmax",
                        "auto_logits",
                    ) or (
                        self.output_activation == "auto"
                        and _needs_auto_activation(arr[0])
                    )
                    if apply_sm:
                        shifted = arr[0] - np.max(arr[0], axis=0, keepdims=True)
                        exps = np.exp(shifted)
                        probs = exps / np.sum(exps, axis=0, keepdims=True)
                        prob = probs[self.target_class_index, :, :]
                    else:
                        prob = arr[0, self.target_class_index, :, :]
        elif arr.ndim == 3:
            prob = arr[0]
            is_multiclass = False
        elif arr.ndim == 2:
            prob = arr
            is_multiclass = False
        else:
            raise ValueError(f"Unexpected ONNX output tensor shape: {arr.shape}")

        if not is_multiclass:
            apply_sig = self.output_activation in ("sigmoid", "auto_logits") or (
                self.output_activation == "auto" and _needs_auto_activation(prob)
            )
            if apply_sig:
                prob = 1.0 / (1.0 + np.exp(-np.clip(prob, -50.0, 50.0)))

        return prob

    def _predict_tiled_prob(self, img_ch):
        """
        Covers the full image with overlapping square tiles (side x side) and
        blends probability maps smoothly so spheroids are never cropped.
        """
        orig_h, orig_w = img_ch.shape[:2]
        limit_h = self._get_effective_crop_limit(orig_h)
        side = max(1, min(orig_h, orig_w, limit_h))

        x_starts = _compute_tile_starts(orig_w, side, self.tile_min_overlap)
        y_starts = _compute_tile_starts(orig_h, side, self.tile_min_overlap)

        prob_sum = np.zeros((orig_h, orig_w), dtype=np.float32)
        weight_sum = np.zeros((orig_h, orig_w), dtype=np.float32)

        for y1 in y_starts:
            y2 = y1 + side
            wy = _make_1d_blend_weight(
                side, feather_left=(y1 > 0), feather_right=(y2 < orig_h)
            )
            for x1 in x_starts:
                x2 = x1 + side
                wx = _make_1d_blend_weight(
                    side, feather_left=(x1 > 0), feather_right=(x2 < orig_w)
                )

                crop = img_ch[y1:y2, x1:x2]
                resized = cv2.resize(
                    crop,
                    (self.target_w, self.target_h),
                    interpolation=self.resize_interp,
                )
                prob_small = self._run_session_prob(resized)
                prob_tile = cv2.resize(
                    prob_small, (side, side), interpolation=cv2.INTER_LINEAR
                )

                weight_2d = np.outer(wy, wx)
                prob_sum[y1:y2, x1:x2] += prob_tile * weight_2d
                weight_sum[y1:y2, x1:x2] += weight_2d

        return np.divide(
            prob_sum,
            weight_sum,
            out=np.zeros_like(prob_sum),
            where=weight_sum > 0,
        )

    def _restore_spatial(self, mask_model, spatial_meta):
        orig_h, orig_w = spatial_meta["orig_hw"]
        if not self.restore_to_original_size:
            return mask_model

        mode = spatial_meta["mode"]
        if mode == "square_center_crop":
            x1, y1, x2, y2, side = spatial_meta["box"]
            mask_crop = cv2.resize(
                mask_model, (side, side), interpolation=self.restore_interp
            )
            full_mask = np.zeros((orig_h, orig_w), dtype=np.uint8)
            full_mask[y1:y2, x1:x2] = mask_crop
            return full_mask

        if mode == "letterbox":
            top, left, new_h, new_w = spatial_meta["pad"]
            unpadded = mask_model[top : top + new_h, left : left + new_w]
            return cv2.resize(
                unpadded, (orig_w, orig_h), interpolation=self.restore_interp
            )

        return cv2.resize(
            mask_model, (orig_w, orig_h), interpolation=self.restore_interp
        )

    # -------------------------------------------------------------------------
    # PUBLIC INFERENCE API
    # -------------------------------------------------------------------------
    def predict_mask(
        self,
        img_origin,
        threshold_override=None,
        return_prob_map=False,
    ):
        """
        Runs segmentation on an OpenCV image (BGR or grayscale) and returns a
        binary uint8 mask (values 0 and 255) aligned to img_origin's shape.
        """
        if img_origin is None or img_origin.size == 0:
            raise ValueError("Input image is empty or None.")

        img_ch = self._prepare_channels(img_origin)
        thr = (
            float(threshold_override)
            if threshold_override is not None
            else self.threshold
        )

        # Full-coverage overlapping square tiling (prevents lateral/vertical cuts)
        if self.overlap_tiles and self.restore_to_original_size:
            prob_full = self._predict_tiled_prob(img_ch)
            full_mask = (prob_full >= thr).astype(np.uint8) * 255
            if return_prob_map:
                return full_mask, prob_full
            return full_mask

        img_spatial, spatial_meta = self._spatial_preprocess(img_ch)
        prob_map = self._run_session_prob(img_spatial)
        mask_small = (prob_map >= thr).astype(np.uint8) * 255
        full_mask = self._restore_spatial(mask_small, spatial_meta)

        if return_prob_map:
            return full_mask, prob_map
        return full_mask


# =============================================================================
# 5. STANDALONE CLI TEST
# Run: python CarcinoMeter_ai.py path/to/model.json path/to/image.png
# =============================================================================
if __name__ == "__main__":
    import sys
    import time

    if len(sys.argv) < 3:
        print(
            "Usage: python CarcinoMeter_ai.py <model.json|model.onnx> <image_path> [output_mask.png]"
        )
        sys.exit(1)

    model_arg = Path(sys.argv[1])
    img_arg = Path(sys.argv[2])
    out_arg = (
        Path(sys.argv[3])
        if len(sys.argv) >= 4
        else img_arg.with_name(f"{img_arg.stem}_ai_mask.png")
    )

    onnx_p, json_p = resolve_model_pair(model_arg)
    if not onnx_p or not json_p:
        print(f"[ERROR] Could not resolve both .onnx and .json from: {model_arg}")
        sys.exit(1)

    data = np.fromfile(str(img_arg), dtype=np.uint8)
    img_bgr = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if img_bgr is None:
        print(f"[ERROR] Failed to read image: {img_arg}")
        sys.exit(1)

    t0 = time.perf_counter()
    runner = ONNXSegmentationModel(onnx_p, json_p)
    t_load = time.perf_counter() - t0

    t1 = time.perf_counter()
    mask = runner.predict_mask(img_bgr)
    t_inf = time.perf_counter() - t1

    ok, buf = cv2.imencode(".png", mask)
    if ok:
        out_arg.write_bytes(buf.tobytes())

    print(f"[OK] Model     : {runner.get_summary()}")
    print(f"[OK] Load time : {t_load:.3f} s")
    print(f"[OK] Infer time: {t_inf:.3f} s")
    print(
        f"[OK] Output    : {out_arg} (shape={mask.shape}, fg_pixels={int((mask > 0).sum())})"
    )