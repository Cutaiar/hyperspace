/* A C ABI over libfreenect2 for ctypes: one Xbox One Kinect (Kinect v2)
 * opened, streamed and closed through plain functions and caller-owned
 * buffers.
 *
 * Every call on one handle is made from one thread. Strings are written
 * NUL-terminated into the caller's buffer, cut to its length. A call that
 * fails returns a negative number and leaves its reason in hs_f2_said.
 *
 * Pictures are 512 x 424, row-major, as libfreenect2 delivers them:
 *   depth  float millimetres, undistorted (the IR camera's fx, fy, cx, cy
 *          with no lens distortion); 0 where nothing was read
 *   ir     float 0..65535, undistorted by the same map
 *   color  4 bytes a pixel, B G R X, the colour camera's picture
 *          registered onto the undistorted depth (0 where none)
 */
#ifndef HS_FREENECT2_H
#define HS_FREENECT2_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define HS_F2_ABI 1
#define HS_F2_W 512
#define HS_F2_H 424
#define HS_F2_COLOR_W 1920
#define HS_F2_COLOR_H 1080

typedef struct hs_f2 hs_f2;

/* HS_F2_ABI of the built library. */
int hs_f2_abi(void);

/* The packet pipelines this build has, comma-separated
 * ("cpu,opengl,opencl,opencl-kde"). */
int hs_f2_pipelines(char *out, int n);

/* libfreenect2's last error or warning line, "" none yet. */
int hs_f2_said(char *out, int n);

/* Sensors on the bus; each one's serial by its index. Opens nothing. */
int hs_f2_count(void);
int hs_f2_serial(int index, char *out, int n);

/* Open and start one sensor: by `serial`, or "" for the one at `index`.
 * `pipeline` is one hs_f2_pipelines names, or "auto" (the first of
 * opencl, cpu that opens). "opengl" makes a GLFW window, which macOS allows
 * only on the main thread: it is opened only when asked for by name. `color` 1 also starts the colour camera.
 * min_m and max_m clip the depth (metres); `bilateral` and `edge_aware`
 * are libfreenect2's two depth filters. NULL on failure. */
hs_f2 *hs_f2_open(const char *serial, int index, const char *pipeline, int color,
                  float min_m, float max_m, int bilateral, int edge_aware);

/* What the open sensor is: its serial, firmware and the pipeline in use. */
int hs_f2_info(hs_f2 *d, char *serial, int sn, char *firmware, int fn,
               char *pipeline, int pn);

/* The IR (depth) camera's factory intrinsics: fx fy cx cy k1 k2 k3 p1 p2. */
int hs_f2_ir_params(hs_f2 *d, float out[9]);

/* The colour camera's: fx fy cx cy. */
int hs_f2_color_params(hs_f2 *d, float out[4]);

/* Wait up to `timeout_ms` for the next depth frame. 1: a frame was
 * written; 0: none in time; negative: the sensor is gone.
 * Any of `depth`, `ir`, `color` (and `color_full`, the camera's own
 * 1920 x 1080 BGRX picture) may be NULL. `color_fresh` is set to 1 when
 * the colour written is newer than the last call's. `seq` and `stamp`
 * are libfreenect2's for the depth frame (stamp in 0.125 ms ticks). */
int hs_f2_wait(hs_f2 *d, int timeout_ms, float *depth, float *ir, uint8_t *color,
               uint8_t *color_full, int *color_fresh, uint32_t *seq, uint32_t *stamp);

/* The colour camera's exposure: automatic with a compensation (-2..2 EV),
 * or manual (integration time in ms, analog gain 1..4). */
int hs_f2_color_auto(hs_f2 *d, float compensation);
int hs_f2_color_manual(hs_f2 *d, float integration_ms, float gain);

/* The colour camera's integration time (ms) and analog gain as read back;
 * negative when the sensor would not say. */
float hs_f2_color_exposure_ms(hs_f2 *d);
float hs_f2_color_gain(hs_f2 *d);

/* One of the two LEDs (id 0 or 1): mode 0 steady at `start`, 1 blinking
 * between `start` and `stop` every `interval_ms`; levels 0..1000. */
int hs_f2_led(hs_f2 *d, int id, int mode, int start, int stop, int interval_ms);

/* Stop the streams and close the sensor. `d` is freed. */
void hs_f2_close(hs_f2 *d);

#ifdef __cplusplus
}
#endif

#endif
