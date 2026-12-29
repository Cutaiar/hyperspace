# hs_freenect2

A C ABI over [libfreenect2](https://github.com/OpenKinect/libfreenect2), the
Xbox One Kinect's (Kinect v2's) driver, for `hyperspace/kinect2.py` to load
with ctypes: libfreenect2 is C++. The contract is `hs_freenect2.h`.

`tools/build_freenect2.sh` builds libfreenect2 at a pinned commit and this
library into `out/` (`build/` holds the sources and objects); neither folder
is in git. libfreenect2 is Apache 2.0 or GPL 2, at the user's choice; this
library links it dynamically.
