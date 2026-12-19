"""
models/model_registry.py
Saves and loads trained sklearn models + metadata using joblib.
"""

import json
import logging
from pathlib import Path
from typing import Any, Dict, Optional

import joblib

from utils.date_utils import format_dt, utcnow_naive

logger = logging.getLogger("ml.registry")

MODELS_DIR = Path(__file__).parent / "saved_models"
MODELS_DIR.mkdir(parents=True, exist_ok=True)


def _model_path(model_name: str) -> Path:
    return MODELS_DIR / f"{model_name}.joblib"


def _meta_path(model_name: str) -> Path:
    return MODELS_DIR / f"{model_name}_meta.json"


def save_model(model: Any, model_name: str, metadata: Dict[str, Any]) -> str:
    """Persist model to disk and save metadata JSON. Returns file path."""
    mpath = _model_path(model_name)
    joblib.dump(model, mpath)

    metadata["saved_at"] = format_dt(utcnow_naive())
    metadata["model_name"] = model_name
    with open(_meta_path(model_name), "w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=2, default=str)

    logger.info("Model saved: %s", mpath)
    return str(mpath)


def load_model(model_name: str) -> Optional[Any]:
    """Load a model from disk. Returns None if not found."""
    mpath = _model_path(model_name)
    if not mpath.exists():
        logger.warning("Model not found: %s", mpath)
        return None
    try:
        return joblib.load(mpath)
    except Exception as exc:
        logger.error("Failed to load model %s: %s", mpath, exc)
        return None


def load_metadata(model_name: str) -> Optional[Dict[str, Any]]:
    """Load model metadata JSON. Returns None if not found."""
    mpath = _meta_path(model_name)
    if not mpath.exists():
        return None
    try:
        with open(mpath, encoding="utf-8") as f:
            return json.load(f)
    except Exception as exc:
        logger.error("Failed to load metadata for %s: %s", model_name, exc)
        return None


def list_models() -> list:
    """Return names of all saved models."""
    return [p.stem for p in MODELS_DIR.glob("*.joblib")]


def model_exists(model_name: str) -> bool:
    return _model_path(model_name).exists()
