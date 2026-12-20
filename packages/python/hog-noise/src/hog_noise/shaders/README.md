# The emitted shaders

**Status:** Living. Generated files beside a hand-written page: this README and `__init__.py` are the only files here
written by hand.

HogNoise's noise as compute shaders for a host that does not run WGSL: naga's translation of
[`noise.wgsl`](../wgsl/noise.wgsl), the shader the wgpu rung runs, into HLSL, GLSL, SPIR-V and Metal. Read them with
`hog_noise.shaders`, which needs no `wgpu` and no GPU (only numpy, the package's one dependency), or take the files
from this folder:

```python
from hog_noise import shaders

hlsl = shaders.source("hlsl")  # str, every entry point
glsl = shaders.source("glsl", "sample_points_3d")  # str, one entry point per file
spirv = shaders.source("spirv")  # bytes
metal = shaders.source("metal")  # str, every entry point
table = shaders.tables()  # the 8,192 bytes binding 1 holds
shaders.path("hlsl")  # where it is on disk
```

## The files

Every file below is written by `make shaders` (`uv run hog-noise-emit-shaders`) with two tools built from the naga
version pinned in `apps/hog-noise-tools/naga-version.txt`: naga's command line, naga-cli, and `hog-noise-msl`, the MSL
emitter (`packages/rust/hog-noise-msl`), which `make shaders` builds from naga's library with Rust's `cargo`.
**Never edit one by hand**: CI regenerates them on every push and fails on any
difference, and the drift tests fail when `noise.wgsl` or `tables.py` changes without a new run.

| File | What it is |
| --- | --- |
| `noise.hlsl` | HLSL, every entry point; compiles in FXC (`cs_5_0`) and DXC (`cs_6_0`) |
| `noise.<entry_point>.comp` | GLSL 4.30 core, one file per entry point; validates in `glslangValidator` |
| `noise.spv` | SPIR-V, every entry point; validates in `spirv-val` |
| `noise.metal` | Metal Shading Language 2.1, every entry point, written by the MSL emitter; compiles in Apple's `metal` |
| `tables.f32` | The lookup tables binding 1 holds, 2,048 float32 little-endian (`hog_noise.tables.binding_table()`) |
| `manifest.json` | The run that wrote them: the naga version, the WGSL's hash, each file's command and hash, the bindings, and the `msl` block (the Metal language, the sizes buffer, the kernels) |

The MSL emitter writes `noise.metal`, not naga's command line, because the command line cannot bind it: it writes
placeholder bindings (`[[user(fake0)]]`) no host can bind, where the emitter gives each binding its own buffer slot.

## The entry points

`sample_points_3d`, `sample_points_2d`, `sample_grid`, `warp_points_3d`, `warp_points_2d`. Each is
`@workgroup_size(64)`, one invocation per point.

**Dispatch.** `ceil(n / 64)` workgroups along x. Past 65,535 (the most one dimension allows), dispatch 65,535 along x and
`ceil(groups / 65535)` along y: the shader's point index is `gid.x + gid.y * 65535 * 64`, and an invocation past the
output's end returns at once.

**Octaves.** The wgpu rung refuses more than 32 octaves (`octaves` and `perturb_octaves`, `gpu.MAX_OCTAVES`): a shader loop that long can stall the device until the driver resets it. A host should refuse them too.

**Output** (binding 5): one float per point from the `sample_` entry points; three per point (x, y, z) from
`warp_points_3d` and two (x, y) from `warp_points_2d`, the warped coordinates. `sample_grid` writes its cells x-major:
point `i` is cell `(i / (ny * nz), (i / nz) % ny, i % nz)`.

## The bindings

All in group (descriptor set) 0. The table is `manifest.json`'s `bindings`, which the emitter reads from the files it
wrote, so a naga rename shows in the manifest's diff before it reaches a host.

| Binding | WGSL | Holds | HLSL register | GLSL variable | SPIR-V set, binding | MSL buffer | Read by |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | `P` | `Params` uniform (`gpu.pack_params`) | `b0` | `_group_0_binding_0_cs` | 0, 0 | `[[buffer(0)]]` | every one |
| 1 | `T` | the tables, 2,048 `f32` (`shaders.tables()`) | `t1` | `_group_0_binding_1_cs` | 0, 1 | `[[buffer(1)]]` | every one |
| 2 | `XS` | x per point, `f32` | `t2` | `_group_0_binding_2_cs` | 0, 2 | `[[buffer(2)]]` | `sample_points_3d`, `sample_points_2d`, `warp_points_3d`, `warp_points_2d` |
| 3 | `YS` | y per point, `f32` | `t3` | `_group_0_binding_3_cs` | 0, 3 | `[[buffer(3)]]` | `sample_points_3d`, `sample_points_2d`, `warp_points_3d`, `warp_points_2d` |
| 4 | `ZS` | z per point, `f32` | `t4` | `_group_0_binding_4_cs` | 0, 4 | `[[buffer(4)]]` | `sample_points_3d`, `warp_points_3d` |
| 5 | `OUT` | the output, `f32`, read-write | `u5` | `_group_0_binding_5_cs` | 0, 5 | `[[buffer(5)]]` | every one |
| 6 | `G` | `Grid` uniform (`gpu.pack_grid`) | `b6` | `_group_0_binding_6_cs` | 0, 6 | `[[buffer(6)]]` | `sample_grid` |

**HLSL binds by register,** in space 0, as the table says. The tables and coordinates are `ByteAddressBuffer`s and the
output a `RWByteAddressBuffer`, so their views are raw (`R32_TYPELESS`). The output's size bounds the dispatch: each
invocation compares its point index with `GetDimensions` on `OUT` and returns past the end, so `OUT`'s view covers
exactly the output, `n` points times the entry point's floats per point. On D3D12 that means a descriptor table for
`u5`, not a root descriptor, which is a bare address with no size. A D3D12 constant buffer view is a multiple of 256
bytes, so `Params` (112 bytes) and `Grid` (48) are padded with zeros.

**GLSL binds by name.** naga writes no `binding =` qualifier, so a GLSL host binds each block by its name, and the
names differ per entry point: the variable is the one member of a block naga names, such as
`layout(std140) uniform Params_block_0Compute { Params _group_0_binding_0_cs; };`, and an entry point that does not read
a binding has no block for it. `manifest.json` records every block under `bindings[n].glsl.blocks`, by entry point.
A GL host in a process that also uses `wgpu` makes its own context current before each build and call: wgpu's
OpenGL back end can leave its own context current, and the next program then fails to build. It reads anything it
reports about the context (the renderer, the version) with the context current too. Between the dispatch and reading
binding 5 back, it calls `glMemoryBarrier(GL_BUFFER_UPDATE_BARRIER_BIT)`: storage-buffer writes are incoherent, and
`glFinish` waits for them without making them visible to the read.

**An entry point that does not read a binding.** HLSL and SPIR-V declare all seven in every entry point. The wgpu rung
binds a one-float buffer for an unused coordinate and 48 zero bytes for an unused `Grid`; a host can do the same.

## Metal

`noise.metal` binds by buffer slot. A host can bind and dispatch from this section alone:

- Every kernel takes the bindings it reads at `[[buffer(n)]]`, binding `n` at slot `n` (the table's *MSL buffer*), and
  the *sizes buffer* at `[[buffer(7)]]`.
- The sizes buffer is `manifest.json`'s `msl.sizes_buffer.fields`: each a `uint` holding the byte length of the buffer
  at the binding it names, bindings 2, 3, 4 and 5, in that order (`size2` to `size5`). It is in every kernel, and a
  kernel that does not read a binding ignores its entry, which a host fills with 0.
- A kernel does not carry its workgroup size: dispatch threadgroups of `(64, 1, 1)`, counted as *Dispatch* says.
- The function name for each entry point is `manifest.json`'s `msl.entry_points`.

## Filling the uniforms

The two uniforms are packed in Python by the functions the wgpu rung uses, which need no `wgpu`:

- `hog_noise.gpu.pack_params(params)`: the `Params` uniform for a `NoiseParams`, 112 bytes, the seed wrapped to a
  signed 32-bit integer. It is 28 four-byte fields in `NoiseParams.kernel_args()` order; the 28th, `slope_damping`
  (an `f32`), is the slope-damped fractal's `k`.
- `hog_noise.gpu.pack_grid(start, shape, scales)`: the `Grid` uniform for `sample_grid`, 48 bytes: the start cell
  (three `i32`), the shape (three `u32`) and the per-axis scales (three `f32`), padded.

A host with no Python reads the layouts from the `Params` and `Grid` structs at the top of `noise.wgsl`, and binding 1
from `tables.f32`.

**The slope-damped fractal (`fractal_type` 8) is not on the GPU until stage 5** of the
[derivatives design](https://github.com/HogJonny-AMZN/HogNoise/blob/main/Docs/design/2026-11-28-analytic-derivatives.md):
the shaders carry its `slope_damping` field but have no branch for the type. `pack_params` refuses it with a
`NotImplementedError`, as the wgpu rung does; a host that packs the uniform itself and sends type 8 gets PingPong,
because the shaders' fractal loops end in a bare `else` that runs it. The numba and numpy rungs have the type.

## What is proven, and what is not

Proven on every push: each file is what the pinned naga, or the MSL emitter built from it, writes from the current
`noise.wgsl`, and each compiles or validates in its own language's tools. naga's three and `noise.metal` also run, each in a host
written from this page alone (`hog_noise_tools.hosts` in `apps/hog-noise-tools`), and pass every hog case of the
[reference vectors](https://github.com/HogJonny-AMZN/HogNoise/tree/main/vectors) within the wgpu rung's tolerance,
`vectors/tolerance/wgpu.json`, unmodified, but the slope-damped cases, which every GPU run leaves out until stage 5
(above):

| File | Host | Adapters, on every push |
| --- | --- | --- |
| `noise.spv` | wgpu's SPIR-V front end: naga reads the file back, so no driver consumes it | WARP (D3D12), llvmpipe (Vulkan, and OpenGL beside the GLSL), Apple's paravirtual GPU (Metal) |
| `noise.spv` | a Vulkan driver, given the bytes: `vkCreateShaderModule`, one compute pipeline per entry point, in a C++ harness | Mesa lavapipe, Vulkan's CPU device |
| `noise.<entry_point>.comp` | moderngl, OpenGL 4.3 | Mesa llvmpipe through EGL |
| `noise.hlsl` | FXC `cs_5_0` on D3D11, and DXC `cs_6_0` on D3D12, in a C++ harness | WARP |
| `noise.metal` | Apple's `metal` and `metallib`, loaded with `newLibraryWithData`, in an Objective-C++ harness | Apple's paravirtual GPU |

On D3D12, Vulkan and OpenGL, `noise.spv` through naga gives the wgpu rung's output bit for bit. On Metal it does not:
`sample_points_3d` differs by up to 3.58e-7 (2026-11-23), within the tolerance.

**A Vulkan host** binds as the table says: bindings 0 and 6 as uniform buffers, 1 to 5 as storage buffers, `OUT`'s
range exactly the output (the shader bounds every invocation by `arrayLength` on it). `noise.spv` is SPIR-V 1.0 and
uses `SPV_KHR_storage_buffer_storage_class`, core in Vulkan 1.1. Between the dispatch and reading binding 5 on the
host, a pipeline barrier from the shader's writes to the host's read makes them visible.

Not proven on a hardware GPU: the HLSL harness opens WARP alone, the Vulkan harness a CPU device alone, the Metal
harness the runner's paravirtual device alone, and the hosts'
claims rest on CI's software adapters.
