"""
Model architectures, written out by hand - no pretrained weights, no torchvision models.

All of them share the same input (3x128x128) and the same head interface, so the training
script can swap one for another without changing anything else.

    build("cnn", n_out=4)         ripeness, 4 classes
    build("mobilenet", n_out=1)   shelf life, 1 number
"""
import torch, torch.nn as nn, torch.nn.functional as F


# ----------------------------------------------------------------- 1. ANN
class ANN(nn.Module):
    """Fully-connected net over the flattened image - no convolution anywhere.

    It reads exactly the same pixels as the four convolutional models, so whatever
    they gain over it is the value of spatial structure, not of richer input. At
    128px the first layer alone holds 49,152 x 64 = 3.1M weights, which is also the
    point: a dense net is the expensive way to look at an image.
    """
    def __init__(self, n_out=4, img=128, h=(64, 32)):
        super().__init__()
        n_in = img * img * 3
        self.net = nn.Sequential(
            nn.Flatten(),
            nn.Linear(n_in, h[0]), nn.BatchNorm1d(h[0]), nn.ReLU(), nn.Dropout(0.3),
            nn.Linear(h[0], h[1]), nn.BatchNorm1d(h[1]), nn.ReLU(), nn.Dropout(0.2),
            nn.Linear(h[1], n_out))

    def forward(self, x):
        return self.net(x)


# ----------------------------------------------------------------- 2. CNN
def conv_bn(i, o, k=3, s=1):
    return nn.Sequential(nn.Conv2d(i, o, k, s, k // 2, bias=False),
                         nn.BatchNorm2d(o), nn.ReLU(inplace=True))


class PlainCNN(nn.Module):
    """Four conv blocks, each halving the map. The straightforward baseline CNN."""
    def __init__(self, n_out=4, w=32):
        super().__init__()
        self.features = nn.Sequential(
            conv_bn(3, w), conv_bn(w, w), nn.MaxPool2d(2),            # 64
            conv_bn(w, w * 2), conv_bn(w * 2, w * 2), nn.MaxPool2d(2),  # 32
            conv_bn(w * 2, w * 4), conv_bn(w * 4, w * 4), nn.MaxPool2d(2),  # 16
            conv_bn(w * 4, w * 8), conv_bn(w * 8, w * 8), nn.MaxPool2d(2),  # 8
        )
        self.head = nn.Sequential(nn.AdaptiveAvgPool2d(1), nn.Flatten(),
                                  nn.Dropout(0.4), nn.Linear(w * 8, n_out))

    def forward(self, x):
        return self.head(self.features(x))


# ----------------------------------------------------------- 3. MobileNet
class DepthwiseSeparable(nn.Module):
    """The MobileNet idea: one depthwise conv, then a 1x1 pointwise conv."""
    def __init__(self, i, o, s=1):
        super().__init__()
        self.dw = nn.Conv2d(i, i, 3, s, 1, groups=i, bias=False)
        self.bn1 = nn.BatchNorm2d(i)
        self.pw = nn.Conv2d(i, o, 1, bias=False)
        self.bn2 = nn.BatchNorm2d(o)

    def forward(self, x):
        x = F.relu(self.bn1(self.dw(x)), inplace=True)
        return F.relu(self.bn2(self.pw(x)), inplace=True)


class MobileNet(nn.Module):
    def __init__(self, n_out=4, w=32):
        super().__init__()
        cfg = [(w, w, 1), (w, w * 2, 2), (w * 2, w * 2, 1), (w * 2, w * 4, 2),
               (w * 4, w * 4, 1), (w * 4, w * 8, 2), (w * 8, w * 8, 1),
               (w * 8, w * 8, 1), (w * 8, w * 16, 2), (w * 16, w * 16, 1)]
        self.stem = conv_bn(3, w, 3, 2)
        self.blocks = nn.Sequential(*[DepthwiseSeparable(i, o, s) for i, o, s in cfg])
        self.head = nn.Sequential(nn.AdaptiveAvgPool2d(1), nn.Flatten(),
                                  nn.Dropout(0.3), nn.Linear(w * 16, n_out))

    def forward(self, x):
        return self.head(self.blocks(self.stem(x)))


# ------------------------------------------------------------- 4. ResNet
class BasicBlock(nn.Module):
    """The ResNet idea: output = F(x) + x, so gradients have a short path back."""
    def __init__(self, i, o, s=1):
        super().__init__()
        self.c1 = nn.Conv2d(i, o, 3, s, 1, bias=False); self.b1 = nn.BatchNorm2d(o)
        self.c2 = nn.Conv2d(o, o, 3, 1, 1, bias=False); self.b2 = nn.BatchNorm2d(o)
        self.short = nn.Sequential()
        if s != 1 or i != o:
            self.short = nn.Sequential(nn.Conv2d(i, o, 1, s, bias=False),
                                       nn.BatchNorm2d(o))

    def forward(self, x):
        y = F.relu(self.b1(self.c1(x)), inplace=True)
        y = self.b2(self.c2(y))
        return F.relu(y + self.short(x), inplace=True)


class ResNet18(nn.Module):
    def __init__(self, n_out=4, w=64):
        super().__init__()
        self.stem = nn.Sequential(nn.Conv2d(3, w, 7, 2, 3, bias=False),
                                  nn.BatchNorm2d(w), nn.ReLU(inplace=True),
                                  nn.MaxPool2d(3, 2, 1))
        def layer(i, o, s):
            return nn.Sequential(BasicBlock(i, o, s), BasicBlock(o, o, 1))
        self.l1 = layer(w, w, 1)
        self.l2 = layer(w, w * 2, 2)
        self.l3 = layer(w * 2, w * 4, 2)
        self.l4 = layer(w * 4, w * 8, 2)
        self.head = nn.Sequential(nn.AdaptiveAvgPool2d(1), nn.Flatten(),
                                  nn.Dropout(0.3), nn.Linear(w * 8, n_out))

    def forward(self, x):
        x = self.stem(x)
        x = self.l4(self.l3(self.l2(self.l1(x))))
        return self.head(x)


# -------------------------------------------------------- 5. EfficientNet
class SqueezeExcite(nn.Module):
    """Let the network reweight its own channels."""
    def __init__(self, c, r=4):
        super().__init__()
        h = max(1, c // r)
        self.fc1 = nn.Conv2d(c, h, 1); self.fc2 = nn.Conv2d(h, c, 1)

    def forward(self, x):
        s = F.adaptive_avg_pool2d(x, 1)
        s = torch.sigmoid(self.fc2(F.silu(self.fc1(s))))
        return x * s


class MBConv(nn.Module):
    """EfficientNet's block: expand 1x1, depthwise, squeeze-excite, project 1x1."""
    def __init__(self, i, o, s=1, expand=4, k=3):
        super().__init__()
        m = i * expand
        self.use_res = (s == 1 and i == o)
        layers = []
        if expand != 1:
            layers += [nn.Conv2d(i, m, 1, bias=False), nn.BatchNorm2d(m), nn.SiLU(True)]
        layers += [nn.Conv2d(m, m, k, s, k // 2, groups=m, bias=False),
                   nn.BatchNorm2d(m), nn.SiLU(True), SqueezeExcite(m),
                   nn.Conv2d(m, o, 1, bias=False), nn.BatchNorm2d(o)]
        self.block = nn.Sequential(*layers)

    def forward(self, x):
        y = self.block(x)
        return x + y if self.use_res else y


class EfficientNetB0(nn.Module):
    def __init__(self, n_out=4):
        super().__init__()
        # (in, out, stride, expand, kernel, repeats) - the B0 layout
        cfg = [(32, 16, 1, 1, 3, 1), (16, 24, 2, 6, 3, 2), (24, 40, 2, 6, 5, 2),
               (40, 80, 2, 6, 3, 3), (80, 112, 1, 6, 5, 3), (112, 192, 2, 6, 5, 4),
               (192, 320, 1, 6, 3, 1)]
        self.stem = nn.Sequential(nn.Conv2d(3, 32, 3, 2, 1, bias=False),
                                  nn.BatchNorm2d(32), nn.SiLU(True))
        blocks = []
        for i, o, s, e, k, rep in cfg:
            blocks.append(MBConv(i, o, s, e, k))
            for _ in range(rep - 1):
                blocks.append(MBConv(o, o, 1, e, k))
        self.blocks = nn.Sequential(*blocks)
        self.top = nn.Sequential(nn.Conv2d(320, 1280, 1, bias=False),
                                 nn.BatchNorm2d(1280), nn.SiLU(True))
        self.head = nn.Sequential(nn.AdaptiveAvgPool2d(1), nn.Flatten(),
                                  nn.Dropout(0.3), nn.Linear(1280, n_out))

    def forward(self, x):
        return self.head(self.top(self.blocks(self.stem(x))))


REGISTRY = {"ann": ANN, "cnn": PlainCNN, "mobilenet": MobileNet,
            "resnet18": ResNet18, "efficientnet": EfficientNetB0}


def build(name, n_out=4, img=128, **kw):
    """img only matters to the ANN, whose first layer depends on the pixel count."""
    name = name.lower()
    if name not in REGISTRY:
        raise ValueError(f"unknown model '{name}'. choose from {list(REGISTRY)}")
    if name == "ann":
        kw["img"] = img
    return REGISTRY[name](n_out=n_out, **kw)


def n_params(m):
    return sum(p.numel() for p in m.parameters() if p.requires_grad)


# YOLOv8n-cls and YOLO11n-cls (DEC-014, M2.4): classification only, trained from scratch with
# the same recipe. models_yolo.py adds them to REGISTRY; nothing above is changed.
try:
    import sys as _sys
    import models_yolo as _models_yolo
    _models_yolo.register(_sys.modules[__name__])
except ImportError:
    pass      # models_yolo.py missing: the other five work as before

if __name__ == "__main__":
    import sys
    IMG = int(sys.argv[1]) if len(sys.argv) > 1 else 128
    print(f"input 3x{IMG}x{IMG}\n{'model':14s} {'params':>12s}   output")
    for name in REGISTRY:
        m = build(name, 4, img=IMG).eval()
        with torch.no_grad():
            y = m(torch.randn(2, 3, IMG, IMG))
        print(f"{name:14s} {n_params(m):12,d}   {tuple(y.shape)}")
