// The C ABI of hs_freenect2.h over libfreenect2's C++ API.

#include "hs_freenect2.h"

#include <libfreenect2/config.h>
#include <libfreenect2/frame_listener_impl.h>
#include <libfreenect2/libfreenect2.hpp>
#include <libfreenect2/logger.h>
#include <libfreenect2/packet_pipeline.h>
#include <libfreenect2/registration.h>

#ifdef HS_F2_GLFW
#include <GLFW/glfw3.h>
#endif

#include <cmath>
#include <cstring>
#include <memory>
#include <mutex>
#include <string>

namespace {

using libfreenect2::Frame;
using libfreenect2::FrameMap;

std::mutex said_lock;
std::string said_line;

void say(const std::string &line) {
  std::lock_guard<std::mutex> g(said_lock);
  said_line = line;
}

// libfreenect2 logs from its own USB and decoder threads: the last error or
// warning is kept for hs_f2_said.
class Keeper : public libfreenect2::Logger {
 public:
  Keeper() { level_ = Warning; }
  void log(Level level, const std::string &message) override {
    if (level <= Warning) say(message);
  }
};

Keeper *keeper() {
  static Keeper *k = [] {
    Keeper *made = new Keeper();
    libfreenect2::setGlobalLogger(made);
    return made;
  }();
  return k;
}

// libfreenect2's OpenGL pipeline calls glfwInit. On macOS that init moves the
// process's working directory into the app bundle's Resources unless told not
// to, before the first init.
void keep_working_directory() {
#ifdef HS_F2_GLFW
  static bool done = [] {
#ifdef GLFW_COCOA_CHDIR_RESOURCES
    glfwInitHint(GLFW_COCOA_CHDIR_RESOURCES, GLFW_FALSE);
#endif
    return true;
  }();
  (void)done;
#endif
}

libfreenect2::Freenect2 &context() {
  keep_working_directory();
  keeper();
  static libfreenect2::Freenect2 *ctx = new libfreenect2::Freenect2();
  return *ctx;
}

int put(const std::string &s, char *out, int n) {
  if (!out || n <= 0) return -1;
  std::strncpy(out, s.c_str(), static_cast<size_t>(n - 1));
  out[n - 1] = '\0';
  return static_cast<int>(s.size());
}

const char *const PIPELINES[] = {
    "cpu",
#ifdef LIBFREENECT2_WITH_OPENGL_SUPPORT
    "opengl",
#endif
#ifdef LIBFREENECT2_WITH_OPENCL_SUPPORT
    "opencl",
    "opencl-kde",
#endif
};

bool known(const std::string &name) {
  for (const char *p : PIPELINES)
    if (name == p) return true;
  return false;
}

libfreenect2::PacketPipeline *make_pipeline(const std::string &name) {
  if (name == "cpu") return new libfreenect2::CpuPacketPipeline();
#ifdef LIBFREENECT2_WITH_OPENGL_SUPPORT
  if (name == "opengl") return new libfreenect2::OpenGLPacketPipeline();
#endif
#ifdef LIBFREENECT2_WITH_OPENCL_SUPPORT
  if (name == "opencl") return new libfreenect2::OpenCLPacketPipeline();
  if (name == "opencl-kde") return new libfreenect2::OpenCLKdePacketPipeline();
#endif
  return nullptr;
}

}  // namespace

struct hs_f2 {
  libfreenect2::Freenect2Device *dev = nullptr;
  std::unique_ptr<libfreenect2::SyncMultiFrameListener> depth_ir{
      new libfreenect2::SyncMultiFrameListener(Frame::Ir | Frame::Depth)};
  std::unique_ptr<libfreenect2::SyncMultiFrameListener> colour{
      new libfreenect2::SyncMultiFrameListener(Frame::Color)};
  libfreenect2::Registration *reg = nullptr;
  std::string pipeline;
  bool with_colour = false;
  bool have_colour = false;
  unsigned char *colour_buf = nullptr;   // the newest colour picture, 1920 x 1080 BGRX
  Frame undistorted{HS_F2_W, HS_F2_H, 4};
  Frame registered{HS_F2_W, HS_F2_H, 4};
  Frame ir_out{HS_F2_W, HS_F2_H, 4};

  ~hs_f2() {
    if (dev) {
      dev->stop();
      dev->close();
      // a frame still pending in a listener is freed through the pipeline that
      // made it (OpenCL's buffers), and deleting the device deletes the pipeline
      dev->setIrAndDepthFrameListener(nullptr);
      dev->setColorFrameListener(nullptr);
      depth_ir.reset();
      colour.reset();
      delete dev;
    }
    delete reg;
    delete[] colour_buf;
  }
};

extern "C" {

int hs_f2_abi(void) { return HS_F2_ABI; }

int hs_f2_pipelines(char *out, int n) {
  std::string all;
  for (const char *p : PIPELINES) {
    if (!all.empty()) all += ",";
    all += p;
  }
  return put(all, out, n);
}

int hs_f2_said(char *out, int n) {
  std::lock_guard<std::mutex> g(said_lock);
  return put(said_line, out, n);
}

int hs_f2_count(void) { return context().enumerateDevices(); }

int hs_f2_serial(int index, char *out, int n) {
  libfreenect2::Freenect2 &ctx = context();
  if (index < 0 || index >= ctx.enumerateDevices()) return -1;
  return put(ctx.getDeviceSerialNumber(index), out, n);
}

hs_f2 *hs_f2_open(const char *serial, int index, const char *pipeline, int color,
                  float min_m, float max_m, int bilateral, int edge_aware) {
  libfreenect2::Freenect2 &ctx = context();
  int count = ctx.enumerateDevices();
  if (count <= 0) {
    say("no Kinect v2 found");
    return nullptr;
  }
  std::string want = serial ? serial : "";
  if (want.empty()) {
    if (index < 0 || index >= count) {
      say("no Kinect v2 at index " + std::to_string(index));
      return nullptr;
    }
    want = ctx.getDeviceSerialNumber(index);
  }
  std::string asked = pipeline ? pipeline : "auto";
  const char *order[] = {"opencl", "cpu"};
  hs_f2 *d = new hs_f2();
  for (const char *name : order) {
    std::string tried = asked == "auto" ? name : asked;
    libfreenect2::PacketPipeline *p = make_pipeline(tried);
    if (p) {
      d->dev = ctx.openDevice(want, p);    // the device owns the pipeline
      if (d->dev) {
        d->pipeline = tried;
        break;
      }
    }
    if (asked != "auto") break;
  }
  if (!d->dev) {
    say(asked == "auto" || known(asked)
            ? "the Kinect v2 " + want + " would not open"
            : "this libfreenect2 has no " + asked + " pipeline");
    delete d;
    return nullptr;
  }
  libfreenect2::Freenect2Device::Config cfg;
  cfg.MinDepth = min_m;
  cfg.MaxDepth = max_m;
  cfg.EnableBilateralFilter = bilateral != 0;
  cfg.EnableEdgeAwareFilter = edge_aware != 0;
  d->dev->setConfiguration(cfg);
  d->dev->setIrAndDepthFrameListener(d->depth_ir.get());
  d->with_colour = color != 0;
  if (d->with_colour) d->dev->setColorFrameListener(d->colour.get());
  if (!d->dev->startStreams(d->with_colour, true)) {
    say("the Kinect v2 " + want + " would not start");
    delete d;
    return nullptr;
  }
  // the factory intrinsics are read from the sensor once its streams run
  d->reg = new libfreenect2::Registration(d->dev->getIrCameraParams(),
                                          d->dev->getColorCameraParams());
  if (d->with_colour) d->colour_buf = new unsigned char[HS_F2_COLOR_W * HS_F2_COLOR_H * 4]();
  return d;
}

int hs_f2_info(hs_f2 *d, char *serial, int sn, char *firmware, int fn, char *pipeline,
               int pn) {
  if (!d || !d->dev) return -1;
  put(d->dev->getSerialNumber(), serial, sn);
  put(d->dev->getFirmwareVersion(), firmware, fn);
  put(d->pipeline, pipeline, pn);
  return 0;
}

int hs_f2_ir_params(hs_f2 *d, float out[9]) {
  if (!d || !d->dev || !out) return -1;
  libfreenect2::Freenect2Device::IrCameraParams p = d->dev->getIrCameraParams();
  const float v[9] = {p.fx, p.fy, p.cx, p.cy, p.k1, p.k2, p.k3, p.p1, p.p2};
  std::memcpy(out, v, sizeof v);
  return 0;
}

int hs_f2_color_params(hs_f2 *d, float out[4]) {
  if (!d || !d->dev || !out) return -1;
  libfreenect2::Freenect2Device::ColorCameraParams p = d->dev->getColorCameraParams();
  const float v[4] = {p.fx, p.fy, p.cx, p.cy};
  std::memcpy(out, v, sizeof v);
  return 0;
}

int hs_f2_wait(hs_f2 *d, int timeout_ms, float *depth, float *ir, uint8_t *color,
               uint8_t *color_full, int *color_fresh, uint32_t *seq, uint32_t *stamp) {
  if (!d || !d->dev) return -1;
  if (color_fresh) *color_fresh = 0;
  // the colour runs at its own rate (15 fps in a dim room): its newest picture
  // is kept, and never waited for
  if (d->with_colour && d->colour->hasNewFrame()) {
    FrameMap c;
    if (d->colour->waitForNewFrame(c, 0)) {
      Frame *f = c[Frame::Color];
      if (f && f->status == 0 && f->width == HS_F2_COLOR_W && f->height == HS_F2_COLOR_H) {
        std::memcpy(d->colour_buf, f->data, HS_F2_COLOR_W * HS_F2_COLOR_H * 4);
        d->have_colour = true;
        if (color_fresh) *color_fresh = 1;
      }
      d->colour->release(c);
    }
  }
  FrameMap m;
  if (!d->depth_ir->waitForNewFrame(m, timeout_ms)) return 0;
  Frame *dep = m[Frame::Depth];
  Frame *irf = m[Frame::Ir];
  if (!dep || !irf) {
    d->depth_ir->release(m);
    return -2;
  }
  if (seq) *seq = dep->sequence;
  if (stamp) *stamp = dep->timestamp;
  const size_t bytes = HS_F2_W * HS_F2_H * 4;
  if (d->with_colour && d->have_colour && (color || depth)) {
    Frame rgb(HS_F2_COLOR_W, HS_F2_COLOR_H, 4, d->colour_buf);
    d->reg->apply(&rgb, dep, &d->undistorted, &d->registered);
    if (color) std::memcpy(color, d->registered.data, bytes);
  } else {
    d->reg->undistortDepth(dep, &d->undistorted);
    if (color) std::memset(color, 0, bytes);
  }
  if (depth) {
    // libfreenect2's "no reading" is non-positive, NaN or infinite: all 0 here
    const float *src = reinterpret_cast<const float *>(d->undistorted.data);
    for (int i = 0; i < HS_F2_W * HS_F2_H; ++i) {
      const float z = src[i];
      depth[i] = std::isfinite(z) && z > 0.0f ? z : 0.0f;
    }
  }
  if (ir) {
    d->reg->undistortDepth(irf, &d->ir_out);
    std::memcpy(ir, d->ir_out.data, bytes);
  }
  if (color_full && d->have_colour) {
    std::memcpy(color_full, d->colour_buf, HS_F2_COLOR_W * HS_F2_COLOR_H * 4);
  }
  d->depth_ir->release(m);
  return 1;
}

int hs_f2_color_auto(hs_f2 *d, float compensation) {
  if (!d || !d->dev || !d->with_colour) return -1;
  d->dev->setColorAutoExposure(compensation);
  return 0;
}

int hs_f2_color_manual(hs_f2 *d, float integration_ms, float gain) {
  if (!d || !d->dev || !d->with_colour) return -1;
  d->dev->setColorManualExposure(integration_ms, gain);
  return 0;
}

float hs_f2_color_exposure_ms(hs_f2 *d) {
  if (!d || !d->dev || !d->with_colour) return -1.0f;
  return d->dev->getColorSettingFloat(libfreenect2::COLOR_SETTING_GET_EXPOSURE_TIME_MS);
}

float hs_f2_color_gain(hs_f2 *d) {
  if (!d || !d->dev || !d->with_colour) return -1.0f;
  return d->dev->getColorSettingFloat(libfreenect2::COLOR_SETTING_GET_ANALOG_GAIN);
}

int hs_f2_led(hs_f2 *d, int id, int mode, int start, int stop, int interval_ms) {
  if (!d || !d->dev || id < 0 || id > 1) return -1;
  libfreenect2::LedSettings s;
  s.LedId = static_cast<uint16_t>(id);
  s.Mode = static_cast<uint16_t>(mode ? 1 : 0);
  s.StartLevel = static_cast<uint16_t>(start < 0 ? 0 : start > 1000 ? 1000 : start);
  s.StopLevel = static_cast<uint16_t>(stop < 0 ? 0 : stop > 1000 ? 1000 : stop);
  s.IntervalInMs = static_cast<uint32_t>(interval_ms < 0 ? 0 : interval_ms);
  s.Reserved = 0;
  d->dev->setLedStatus(s);
  return 0;
}

void hs_f2_close(hs_f2 *d) { delete d; }

}  // extern "C"
