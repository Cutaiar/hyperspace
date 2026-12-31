"""Run inside a built app's own executable: everything it carries is found
with nothing from the building Mac."""

from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path

resources = Path(sys.prefix).parent
sys.path.insert(0, str(resources / "app"))

import hyperspace_boot  # noqa: E402

os.environ.update(hyperspace_boot.carried(resources))

for name in ("av", "cyndilib", "glfw", "hid", "imgui_bundle", "libusb_package", "mido",
             "moderngl", "numpy", "Quartz", "rtmidi", "sounddevice", "soundfile",
             "syphon", "torch", "torchvision", "Vision", "zmq", "hyperspace.app",
             "hyperspace.panelmain"):
    importlib.import_module(name)
    print("imports", name)

from hyperspace import bodynative, dream, kinect, kinect2, macapp, mandelnative  # noqa: E402

assert bodynative.PATH.is_file(), bodynative.PATH
assert mandelnative.PATH.is_file(), mandelnative.PATH
kinect._load()
kinect2._load()
kinect.usb_cameras()
print("kinect libraries load")

assert macapp.launcher(macapp.PANEL).is_file(), macapp.launcher(macapp.PANEL)

weights = dream.find_weights("googlenet", resources / "nowhere")
assert weights is not None and resources in weights.parents, weights
stack = dream.net_stack("googlenet", dream.load_state("googlenet", resources / "nowhere"))
import torch  # noqa: E402

picture = torch.zeros(1, 3, 64, 64)
with torch.no_grad():
    for _, layer in stack:
        picture = layer.eval()(picture)
print("the Dream weights load from the app")
