# Plan 117: style transfer beside the dream

**A design, nothing built** (2026-12-27). The owner wants a base video restyled by a
control video in three modes: **recorded base, live control**; **live, live** at lower
quality, perhaps only where a mask reveals it; and **baked, baked**, for a slow
introduction of high-fidelity work. The starting point was an ADR on real-time SD-Turbo
and SDXS; §2 checks its claims.

Marks: **[V]** read in this repo's code or docs; **[S]** from an outside source, read
through search extracts, since the pages could not be opened from the session;
**[I]** inferred; **[?]** unknown.

## 1. The recommendation

1. **Bake first, live second.** Baking has no frame budget and shows which looks are worth
   having. Playing a bake, crossfading to it and revealing it by a mask already work.
2. **Live diffusion runs off the show Mac.** SDXS on the M3 Max would give about 12–14 fps
   with the GPU to itself [I], and the show is using that GPU.
3. **Prove the live loop over NDI before writing engine code** (§5, S0). Outputs publish
   NDI and channels receive it today [V].
4. **For live/live on the Mac, test a feed-forward network** (AdaIN class), which the ADR
   leaves out. It takes a second picture as the style and needs no prompt or sampler.
5. **In the engine it is one effect, `style`,** on the dream's pattern: `src` is the picture
   restyled, `aux` the picture that steers it, and the worker sits behind a protocol so it
   can be local or on another machine.
6. **No adapter training** (the ADR's Path B, 90–160 hours).

## 2. The ADR's claims, checked

| Claim | Finding |
|---|---|
| Stock SD 1.5 ControlNet, T2I-Adapter and IP-Adapter work on SD-Turbo | **Wrong.** SD-Turbo is distilled from SD 2.1 [S1], whose text width is 1024 against SD 1.5's 768 [S2]. Daydream's StreamDiffusion says IP-Adapters are not available for SD-Turbo [S3]. Either use SD 2.1 ControlNets (ControlNet-XS has SD 2.1 depth weights [S4]) and give up IP-Adapter, or use an SD 1.5 few-step model with the SD 1.5 adapters |
| SDXS runs at 18–22 fps on an M3 Max | **Not supported.** 22.7 fps was an M3 **Ultra** [S5]. The same project lists an M4 Max (40-core) at 15.4 measured [S6]. Scaled by the 12–26 % gap between the chips [S7], an M3 Max gives about 12–14 [I], before adapters and before the show's own GPU work |
| SD-Turbo runs at 10–13 fps on an M3 Max | **Too high.** 13.8 fps is the M3 Ultra's CoreML figure [S5]; expect less on the Max |
| The RX 6900 XT gives 20–40 fps on all four effects | **No evidence found.** The one figure found is about 10 it/s, on an old stack [S8]. If that ran guidance (two UNet passes an iteration), a pass is about 50 ms: under 20 fps at one step, 13–15 with a ControlNet, half that at two steps [I]. A compiled graph may do better; S0 measures it |
| ROCm 7.x on the RX 6900 XT | **Works, not on AMD's official list.** The table has the same chip (gfx1030) as the PRO W6800 but not the 6900 XT [S9]; TheRock lists gfx1030 as release-ready on Linux. Pin versions. MIGraphX on it is [?] |
| Precompute the base's latents | **Small gain, real cost.** A tiny VAE's encode is about 5 ms on the Ultra [S5]. A stored latent cannot pass through the graph, so the base could take no effect, crop or warp first. A recorded base's better use is **look-ahead** (§4) |
| Interpolate control residuals at 10 Hz | **[?]** A ControlNet's residuals depend on the noised input as well as the control, so they go stale when the base moves [I] |
| Avoid optical flow; hold a fixed seed and an EMA | **Half supported.** Linear interpolation between frames flickered badly, and flow warping cost speed and quality in that paper [S5]. Smoothing belongs in the graph here: Delay, Trail, Flow and Accumulate exist [V] |
| Dropping below 512 saves little on a Mac | **[?]** Not confirmed |
| Quantising buys nothing | **Supported** on the Ultra [S5]. The Neural Engine is no escape either: 329 ms a UNet pass there [S5] |
| 60 fps display over a slower generator | **Right, and already how the dream works** [V] |
| Hyper-SD's one-step SD 1.5 LoRA as the fix for row 1 | **Only for text plus control.** It ships with a ControlNet example, but one step with img2img strength under 1 gives empty latents [S10]. A base video as the init needs two or more steps, or another model |

**Left out of the ADR:** the engine shares the Mac's GPU, and macOS gives an app no public
way to rank one process's GPU work under another's (DECISIONS, "The frame thread") [V].
So a frame rate measured on an idle Mac is not the show's.

**Licences to settle before a paid show:** SD-Turbo sends commercial users to Stability's
licence page [S1]; SDXS's is unclear in what could be read. Wan VACE is Apache-2.0 [S11].

## 3. What each mode needs

| Mode | Runs on | Method | Missing today |
|---|---|---|---|
| **Baked / baked** | the desktop, overnight, or a rented GPU | Wan 2.1 VACE: control video plus a reference picture. The 1.3B is 480p; the 14B does 720p but its weights are about 32 GB [S11], so not whole on a 16 GB card | the video proxy's size cap; locking a bake to its base |
| **Recorded / live** | the desktop over the LAN | few-step SD 1.5 with one adapter | the worker and the effect |
| **Live / live** | the Mac | feed-forward transfer at about 512 | the same effect, a local backend |

**A mask does not make the network cheaper by itself.** It saves work only if the engine
stops submitting while the mask is empty, or crops to the mask's bounds. Both are worth
building. The cut and composite after it exist [V].

**The ADR's "latent warp" needs no latent code:** wire Displace before `style`.

### Baked playback: two gaps

- **Resolution.** Files are capped at 1920×1080, and a clip of 10 minutes or less is read,
  after its first open, from an MJPEG proxy of at most 1280×720 (`proxy.MAX_SIZE`,
  `VideoSource._run`) [V]. A high-fidelity bake needs a per-clip "no proxy", encoded
  all-intra so scrubbing stays quick.
- **Sync.** Each channel has its own transport and none follows another [V]. To bring a look
  in slowly, bake two to four strengths from one seed and crossfade. Without engine work,
  pack them in one file as a grid and crop: they cannot drift. The proper fix is a channel
  that **follows** another's playhead.

## 4. The live design

```text
base ──► src ┐                        ┌► composite ► output
             ├► style (effect) ───────┤
control ► aux┘    │   ▲               └► cut (mask) ► …
                  ▼   │ newest result, with its index
            StyleSource (protocol): local process | desktop over the LAN
```

- **The effect:** `shaders/fx/style.glsl` with `// @hook style` and a Python half,
  `stylehook.py`, on `dreamhook`'s shape: pull the newest result, submit when free, draw.
  A hook runs after `aux` is bound (`FxChain.run_one`) but is not handed that texture, so
  `hook.run`'s arguments must grow [V].
- **The worker is a process, not a thread.** It keeps model code off the engine's
  interpreter lock, a crash does not end the show, and a remote host is the same thing at
  another address. pyzmq is already a dependency.
- **The message:** both pictures in one job, with an index, the knobs and the deck's lend
  count. Newest wins; nothing queues. Prompts are encoded on change only.
- **No waiting GL calls:** `gpu.LateRead` and `gpu.upload` from the start. The dream's own
  round trip still waits twice a step (DEBT `dream-picture-round-trip`); fix it with the same
  code.
- **One holder, lent between decks,** as `deck.Fade.lend` does for the dream. The dream and
  a local `style` do not run at once until a benchmark says they can.
- **Lateness.** The result is some frames old, so laying it over the live control
  misregisters. Give the live path a Delay, or for a recorded base submit the frame that will
  be showing when the result lands: base late by zero, control late by the round trip.
- **Losing the host:** hold the last result, then pass the picture through, said on the node.

## 5. The order, with a stop at each step

| Step | Do | Go on if |
|---|---|---|
| **B0** bake by hand | Record a control pass; run VACE 1.3B on 5 s of base at two strengths; play it in a channel, faded and masked | the look is wanted on stage |
| **S0** live over NDI, no engine code | A patch puts base and control side by side on a second output (1024×512, so the pair cannot slip); a script on the desktop restyles and sends back `ndi:` into a channel. Log UNet ms, fps and knob-to-eye ms | ≥ 12 fps, ≤ 200 ms, and it is worth performing |
| **S1** feed-forward on the Mac | A bench beside `tools/dream_bench`: AdaIN-class at 512² and 960×540, on MPS, alone and with the engine running | ≤ 25 ms a job, and the engine's p99 holds |
| **P1** the effect | `style`, its protocol, a numpy fake for tests, one backend: whichever of S0 or S1 won | `bench.py` and `bench_hw.py` clean on the show Mac |
| **P2** the second backend, mask gating and crop | | |
| **P3** channel follow, and the proxy opt-out | Can come first if B0 wins | |

S1's guess: 20–30 ms at 960×540 [I]. The dream's conv3_3 took 36 ms there (plan 90 §12),
and AdaIN is about three forward halves of such a net; the pass count behind the 36 ms was
not recorded, so this could be out by two.

If S0 misses its line, the next step is an NVIDIA GPU, rented or on the LAN, not training:
2026 streaming editors report 24 fps at 1280×704 on an RTX 5090 [S12], and 27–30 fps on an
RTX 3090 Ti but 0.5–1.0 s late [S13]. The protocol does not change.

## 6. The owner's decisions

1. **What does the control steer: shape, or colour and texture?** Shape means ControlNet;
   colour and texture means AdaIN or IP-Adapter. *Recommended:* try both in B0.
2. **May a show depend on the desktop?** *Recommended:* yes for recorded/live, with a baked
   fallback in the next bin slot. If no, live diffusion is out and S1 is the only live road.
3. **Is any show commercial?** It decides the models.

## 7. Sources

- S1 <https://huggingface.co/stabilityai/sd-turbo>
- S2 <https://github.com/Mikubill/sd-webui-controlnet/issues/634>
- S3 <https://daydreamlive.canny.io/changelog/community-beta-release-sdxl-ipadapters>
- S4 <https://github.com/vislearn/ControlNet-XS> (this one was opened)
- S5 <https://arxiv.org/abs/2605.16259>
- S6 <https://github.com/ochyai/streamdiffusion-mac>
- S7 <https://nanoreview.net/en/gpu-compare/apple-m4-max-gpu-40-core-vs-apple-m3-max-gpu-40-core> (12 %); 26 % is a Cinebench GPU figure
- S8 <https://huggingface.co/datasets/John6666/forum2/blob/main/amd_radeon_sd_1.md> (torch 2.0.1, ROCm 5.4)
- S9 <https://rocm.docs.amd.com/projects/install-on-linux/en/docs-7.0.2/reference/system-requirements.html>, <https://github.com/ROCm/TheRock/blob/main/SUPPORTED_GPUS.md>
- S10 <https://huggingface.co/ByteDance/Hyper-SD>, and its discussion 10
- S11 <https://github.com/ali-vilab/VACE>, <https://docs.comfy.org/tutorials/video/wan/vace>
- S12 <https://arxiv.org/abs/2605.30409>
- S13 <https://arxiv.org/abs/2606.05981>
