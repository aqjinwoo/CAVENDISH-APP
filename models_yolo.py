"""
YOLOv8-cls and YOLO11-cls as FROM-SCRATCH ripeness classifiers (DEC-001, DEC-014).

These are the nano classification variants (yolov8n-cls / yolo11n-cls) built from
their architecture files with random weights: no pretrained weights, and not the
ultralytics trainer. They are plain torch modules, so the shared train.py recipe
(same folds, 128 px, optimiser, loss, early stopping, augmentation) trains them
exactly like the other five. Classification only (DEC-014).

    import models, models_yolo
    models_yolo.register(models)          # adds "yolov8" and "yolo11" to models.REGISTRY
    models.build("yolo11", n_out=4)

Nothing in models.py or train.py is edited: register() only adds two entries to
the registry dictionary in memory.

WHY A WRAPPER: in eval mode an ultralytics classification head returns a tuple
(softmax probabilities, raw logits). train.py (and the app) expect raw logits, so
applying their own softmax to probabilities would be a bug. The wrapper always
returns the raw logits.
"""
import torch.nn as nn

SPECS = {                      # model key -> ultralytics architecture file
    "yolov8": "yolov8n-cls.yaml",
    "yolo11": "yolo11n-cls.yaml",
}
LABELS = {"yolov8": "YOLOv8n-cls", "yolo11": "YOLO11n-cls"}


class YoloCls(nn.Module):
    def __init__(self, cfg, n_out=4):
        super().__init__()
        from ultralytics.nn.tasks import ClassificationModel   # needs: pip install ultralytics
        self.net = ClassificationModel(cfg, nc=n_out, verbose=False)   # random init

    def forward(self, x):
        y = self.net(x)
        return y[1] if isinstance(y, (tuple, list)) else y     # raw logits, always


def make(key):
    def _build(n_out=4, **kw):
        if n_out != 4:
            raise ValueError(f"{key} is a classification-only model (n_out must be 4, got {n_out})")
        return YoloCls(SPECS[key], n_out=n_out)
    return _build


def register(models_module):
    """Add the YOLO classifiers to models.REGISTRY (in memory only)."""
    for key in SPECS:
        models_module.REGISTRY[key] = make(key)
    return list(SPECS)
