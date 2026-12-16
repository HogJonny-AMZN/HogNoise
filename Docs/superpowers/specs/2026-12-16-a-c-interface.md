# Spec: the C interface and the C++ wrapper, over the Rust crate

**Status:** Accepted 2026-12-16 by the owner's merge of [PR #117](https://github.com/HogJonny-AMZN/HogNoise/pull/117)
(`9dbb7a0`, 16:10 UTC), S1 to S12 as recommended. Written from [the C interface's design](../../design/2026-12-16-a-c-interface.md),
Accepted 2026-12-16 by the owner with CI1 to CI12, and [the Rust port's spec](2026-12-12-rust-port.md), whose crate
this wraps. Its plan: [2026-12-16-a-c-interface](../plans/2026-12-16-a-c-interface.md).
**Board:** [`2026-12-11-a-c-interface`](../../plan/board/2026-12-11-a-c-interface.md)

What gets built, exactly enough that the plan is a list of tasks and a reviewer can check the result against this page.
The design says why; this page says what the crate exports, how it is proven, and what else changes. One increment, one
pull request.

## Facts this rests on

Read from the code at `f774ebe` (origin/main after [PR #115](https://github.com/HogJonny-AMZN/HogNoise/pull/115)):

- **The Rust interface wrapped** is `hog_noise::Sampler` (`packages/rust/hog-noise/src/sampler.rs`): `new(&NoiseParams)
  -> Result<Sampler, ParamsError>` (174), `sample(f64, f64, f64) -> f64` (230), `sample_points` and `_2d` (239, 263),
  `sample_points_with_gradient` and `_2d` (284, 324), which refuse a configuration with no gradient before checking
  lengths, `sample_grid(start: [i64; 3], shape: [usize; 3], scales: [f64; 3]) -> Vec<f32>` (364), and `warp_points`
  and `_2d` returning `Result<Vec<f32>, LengthError>` (385, 400). A `Sampler` holds plain data and is `Send + Sync`
  by its fields; no test asserts it today. `tests/sampler.rs` 143-144 pins `warp_points`' `LengthError` to its three
  inputs.
- **The record** is read by `NoiseParams::from_fields(&[(&str, ParamValue)])` (`params.rs` 557): it refuses an unknown
  key first, with no field, then sets each pair in order and runs `new()`. An integer field refuses a `Float`
  (`read_int`, 486-498); a float field takes an `Int` or a `Float` (`read_float`, 500-509). An enum takes its member
  name exactly, upper case (`"PERLIN"`, `"OPEN_SIMPLEX2"`; 37-42, 62-72), and refuses an alias. `FIELD_ORDER` is
  public (306). `ParamsError`'s `Display` is `"{field}: {message}"`, or the message alone when there is no field
  (294-301).
- **The vectors**: 456 hog cases, whose parameter values are only integers, floats and strings. Their outputs are 3D
  points (239), 2D points (122), grids (4, every one C order), 3D warps (18), 2D warps (9), and 3D and 2D gradients
  (34, 30). No 3D point set has `ys == zs`. The Rust crate's harness reads them in
  `packages/rust/hog-noise/tests/common/mod.rs`, and compares a gradient case's gradient alone (407-420).
- **The record cases** (`spec/params.cases.json`): 41 accepted and 15 refused. Two refused cases are unusual:
  `unknown_field` (2924) names no field, and `bool_for_int` (2960) gives a boolean. A case's `nonfinite` list names the
  fields whose string is a non-finite float.
- **The gate** runs `cargo fmt --check`, `cargo clippy --all-targets --locked -- -D warnings`, `cargo test --locked` and
  `cargo test --release --locked` from the workspace root (`tests/test_rust_crate.py` 22-27), so a new member is
  covered. The rest of that file checks `packages/rust/hog-noise` alone (72). CI's `check` job runs the stages one by
  one and then `pytest` (`.github/workflows/ci.yml`); it does not run `make check`.
- **Dependencies**: the root has no `[workspace.dependencies]`. `hog-noise`'s dev-dependencies are `serde_json`
  1.0.157 with `float_roundtrip`, and `sha2` 0.11.3.
- **The root README** names the Rust crate among the ways a port checks itself (`README.md` 126).
- **Trials run for this spec** (2026-12-16, rustc 1.98.1, MSVC 14.44, cbindgen 0.29.4, cc 1.14.0):
  - `cbindgen`, called from a test, reads `#[unsafe(no_mangle)] pub unsafe extern "C" fn` and writes C with
    `cpp_compat` guards, the doc comments as `/** */`. A non-`repr(C)` struct renamed by `[export.rename]` becomes an
    opaque `typedef struct hog_noise_params hog_noise_params;`. Rust variants `HogNoiseOk`... with `[enum]
    rename_variants = "ScreamingSnakeCase"` and `prefix_with_name = false` give `HOG_NOISE_OK`. `usize_is_size_t =
    true` gives `size_t`. A by-value array parameter is refused by `improper_ctypes_definitions`, and cbindgen then
    drops the function silently; `*const i64` gives `const int64_t *`.
  - `cargo rustc -p <crate> --lib --crate-type staticlib -- --print native-static-libs` works inside a workspace and
    from inside `cargo test` with its own `CARGO_TARGET_DIR`, and prints `native-static-libs:` again on a cached build:
    on MSVC, `kernel32.lib ntdll.lib userenv.lib ws2_32.lib dbghelp.lib /defaultlib:msvcrt`.
  - At test run time `TARGET`, `HOST` and `OPT_LEVEL` are unset; the `cc` crate finds MSVC without `PATH` once they are
    given. `cl` has no version flag. `cc::Tool::env()` is deprecated (use `get_envs()`).
  - MSVC compiles, links (`/MD`, with `/defaultlib:msvcrt` after `/link`) and runs a C driver at `/std:c11 /W4 /WX`,
    and C++ drivers using `<string>`, `<utility>` and, in C++20, `<span>` at `/W4 /WX /EHs-c- /GR-
    /D_HAS_EXCEPTIONS=0`.
  - The gate's fast stages pass with a `.h`, `.hpp`, `.c` and `.cpp` file staged under `packages/rust/hog-noise-c/`.

## What gets built

### The files

```text
Cargo.toml                              members gains "packages/rust/hog-noise-c"
.gitattributes                          *.h *.hpp *.c *.cpp text eol=lf
packages/rust/hog-noise/src/sampler.rs  gains sample_grid_into, warp_points_into, warp_points_2d_into (S2)
packages/rust/hog-noise-c/
  Cargo.toml                            name "hog-noise-c", version "0.1.0", a description, edition 2024,
                                        publish = false, license "MIT",
                                        [lib] crate-type = ["staticlib", "cdylib", "rlib"],
                                        [dependencies] hog-noise = { path = "../hog-noise" },
                                        [dev-dependencies] cbindgen 0.29.4 (default-features = false), cc 1.14.0,
                                        serde_json 1.0.157 with float_roundtrip, sha2 0.11.3; the lints (S6)
  build.rs                              forwards TARGET and HOST to the tests (S7)
  cbindgen.toml                         S5
  README.md                             what it is, how to build and link it, pointing at the drivers as examples
  LICENSE, NOTICE                       copies of the repository's, byte for byte
  include/hog_noise.h                   generated (S5), checked in
  include/hog_noise.hpp                 the C++ wrapper (S3), by hand
  src/lib.rs                            the exports, re-exported
  src/params.rs, src/sampler.rs         the exports over each
  src/error.rs                          the status, the thread-local message, the guards
  tests/common/mod.rs                   the manifest reader with its sha256 checks, the batch writer (S8)
  tests/header.rs                       S5's drift test
  tests/drivers.rs                      the hog set through the C driver and the C++ driver's two builds (S7, S8)
  tests/records.rs                      the record cases through the exports (S9)
  tests/edges.rs                        the edges, the message and the threads (S9)
  tests/drivers/driver.c                the C driver
  tests/drivers/driver.cpp              the C++ driver
```

### S1. The C interface

The header declares these names, with these types and parameters in this order. The order of declarations in the
file, and whether a type is written with its tag, are `cbindgen`'s (`style = "type"`, S5). Each export's doc in the
Rust source becomes the header's, with its `# Safety`.

```c
typedef enum { HOG_NOISE_OK = 0, HOG_NOISE_INVALID = 1, HOG_NOISE_UNSUPPORTED = 2, HOG_NOISE_NO_GRADIENT = 3,
               HOG_NOISE_NULL_ARGUMENT = 4, HOG_NOISE_BAD_LENGTH = 5, HOG_NOISE_PANIC = 6 } hog_noise_status;
typedef struct hog_noise_params hog_noise_params;
typedef struct hog_noise_sampler hog_noise_sampler;

hog_noise_status hog_noise_params_new(hog_noise_params **out);
void hog_noise_params_free(hog_noise_params *params);
hog_noise_status hog_noise_params_set_int(hog_noise_params *params, const char *name, int64_t value);
hog_noise_status hog_noise_params_set_float(hog_noise_params *params, const char *name, double value);
hog_noise_status hog_noise_params_set_str(hog_noise_params *params, const char *name, const char *value);

hog_noise_status hog_noise_sampler_new(const hog_noise_params *params, hog_noise_sampler **out);
void hog_noise_sampler_free(hog_noise_sampler *sampler);

hog_noise_status hog_noise_sample(const hog_noise_sampler *sampler, double x, double y, double z, double *out);
hog_noise_status hog_noise_sample_points(const hog_noise_sampler *sampler, const float *xs, const float *ys,
                                         const float *zs, size_t n, float *out);
hog_noise_status hog_noise_sample_points_2d(const hog_noise_sampler *sampler, const float *xs, const float *ys,
                                            size_t n, float *out);
hog_noise_status hog_noise_sample_points_with_gradient(const hog_noise_sampler *sampler, const float *xs,
                                                       const float *ys, const float *zs, size_t n, float *out,
                                                       float *out_gradient);
hog_noise_status hog_noise_sample_points_with_gradient_2d(const hog_noise_sampler *sampler, const float *xs,
                                                          const float *ys, size_t n, float *out,
                                                          float *out_gradient);
/* start, shape and scales each point at three elements */
hog_noise_status hog_noise_sample_grid(const hog_noise_sampler *sampler, const int64_t *start, const size_t *shape,
                                       const double *scales, float *out, size_t out_len);
hog_noise_status hog_noise_warp_points(const hog_noise_sampler *sampler, const float *xs, const float *ys,
                                       const float *zs, size_t n, float *out);
hog_noise_status hog_noise_warp_points_2d(const hog_noise_sampler *sampler, const float *xs, const float *ys,
                                          size_t n, float *out);

const char *hog_noise_last_error(void);
const char *hog_noise_version(void);
```

**The rules every status-returning call keeps**, checked in this order:

1. **Null.** A null `params` or `sampler` handle, `name`, `value`, `out` handle pointer (`**out`, `*out` for
   `hog_noise_sample`), a null `start`, `shape` or `scales` (always three elements), and a null buffer whose length
   is not 0, is `HOG_NOISE_NULL_ARGUMENT`. A buffer of length 0 is never read or written, null or not: the export uses
   an empty slice and never calls `from_raw_parts` on it.
2. **Lengths.** A point call's buffers are `n` long, a gradient `3n` (`2n` in 2D) and a warp's output `3n` (`2n`). The
   grid's count is `shape[0] * shape[1] * shape[2]`, and `out_len` must equal it. Each of these is
   `HOG_NOISE_BAD_LENGTH`: a count whose product overflows `size_t`; a buffer whose byte size passes `isize::MAX` (the
   bound `from_raw_parts` needs); an `out_len` that differs; a `shape[a]` past `i64::MAX`; and a grid with
   `shape[a] >= 1` whose `start[a] + (shape[a] - 1)` passes `i64::MAX` (an axis with `shape[a] == 0` has no points and
   is not checked).
3. **Then the Rust call**, whose own refusals map: `ParamsError` by its `kind` to `_INVALID` or `_UNSUPPORTED`;
   `GradientError::NoGradient` to `_NO_GRADIENT`. A gradient call on a configuration with none is `_NO_GRADIENT` even
   when `n` is 0. A `LengthError` cannot happen after rule 2; if it does, it is `_BAD_LENGTH`.
4. **Nothing is written on a refusal**, to an output buffer or through an out pointer, for every status but
   `HOG_NOISE_PANIC`, after which an output buffer's contents are unspecified.

**The setters** check, after rule 1: `name` is UTF-8 and in `FIELD_ORDER`, and `set_str`'s `value` is UTF-8. A failure
is `HOG_NOISE_INVALID` and records nothing, with the message `"<name>: unknown field"` or `"<name>: not UTF-8"` (the
name lossily decoded). A record keeps its pairs in first-set order; a name set again replaces its value in place.
`hog_noise_sampler_new` gives the pairs to `from_fields` and then `Sampler::new`; the sampler owns a copy, so the record
may change or be freed after.

**The message** (`src/error.rs`) is a thread-local `RefCell<CString>`. Every status-returning call sets it: on a
refusal to the refusal's text, on success to `""`. The texts are `ParamsError`'s `Display`; a `GradientError`'s
`Display`; for rule 1 `"<C function>: <argument> is null"`; for rule 2 `"<C function>: <argument>: <what is wrong>"`
(for example `"hog_noise_sample_grid: out_len is 16384, the shape needs 16385"`); and for a panic `"<C function>:
panicked: <payload>"`. An interior NUL is replaced by U+FFFD, so the `CString` always builds. The pointer
`hog_noise_last_error()` returns is valid until this thread's next status-returning call.

**The other calls.** `hog_noise_last_error()` and `hog_noise_version()` never set the message; `hog_noise_version()`
returns `hog-noise-c`'s `CARGO_PKG_VERSION`, NUL-terminated and static. `_free(NULL)` does nothing; `_free` on a
handle frees it.

**The guards.** Each status-returning export runs its body in `guard(c_name, || ...) -> hog_noise_status`, under
`catch_unwind(AssertUnwindSafe(...))`, which returns `HOG_NOISE_PANIC` and sets the message on a panic. `_free` runs in
`guard_void`, which swallows a panic and sets the message. The two string calls run in `guard_str`, which returns a
static `""` on a panic and sets nothing. A panic never crosses into C.

**Threads.** `hog_noise_sampler` wraps `hog_noise::Sampler` and is `Send + Sync`; `hog_noise_params` is `Send`.

### S2. What `hog-noise` gains

Three calls in `Sampler`:

- `sample_grid_into(&self, start: [i64; 3], shape: [usize; 3], scales: [f64; 3], out: &mut [f32]) -> Result<(),
  LengthError>`, refusing an `out` whose length is not the shape's product, its `LengthError` listing `("cells",
  product)` and `("out", out.len())`.
- `warp_points_into(&self, xs, ys, zs, out: &mut [f32]) -> Result<(), LengthError>`, with `out` `3 * xs.len()`, its
  `LengthError` listing the inputs and then `("out", out.len())`.
- `warp_points_2d_into(&self, xs, ys, out: &mut [f32]) -> Result<(), LengthError>`, likewise with `2 * xs.len()`.

Each `Vec` version and its `_into` call share one private function that fills a slice and cannot fail, so neither
`unwrap`s; the `Vec` versions keep their own length checks first, so their `LengthError`s are unchanged
(`tests/sampler.rs` 143-144). Each `_into` call has unit tests of its bits against its `Vec` version and of its refusal.
The Rust crate's hog-set test is unchanged and still passes. Nothing else in `hog-noise` changes, and it keeps
`forbid(unsafe_code)`.

### S3. The C++ wrapper (`hog_noise.hpp`)

C++17, `namespace hog_noise`. It includes `hog_noise.h`, `<cstddef>`, `<cstdint>`, `<string>`, `<utility>`, and, under
`__has_include(<version>)`, `<version>`, then `<span>` only under `__cpp_lib_span`. No exception is thrown or caught,
`dynamic_cast` and `typeid` are not used, and nothing it calls throws on the paths it takes.

```cpp
namespace hog_noise {
enum class Status : int { Ok = HOG_NOISE_OK, Invalid = HOG_NOISE_INVALID, /* ... one per C status */ };
struct Error { Status status = Status::Ok; std::string message; };

class Params {                     // move-only; frees its handle
 public:
  Params();                        // empty (operator bool false) only if hog_noise_params_new fails
  explicit operator bool() const;
  Status set_int(const char* name, std::int64_t value, Error* error = nullptr);
  Status set_float(const char* name, double value, Error* error = nullptr);
  Status set_str(const char* name, const char* value, Error* error = nullptr);
  const hog_noise_params* get() const;
};

class Sampler {                    // move-only; frees its handle; safe to read from many threads
 public:
  static Sampler create(const Params& params, Error* error = nullptr);  // empty on a refusal
  explicit operator bool() const;
  Status sample(double x, double y, double z, double& out, Error* error = nullptr) const;
  Status sample_points(const float* xs, const float* ys, const float* zs, std::size_t n, float* out,
                       Error* error = nullptr) const;
  // ... one method per C call, the same arguments, in the same order; the grid takes std::int64_t start[3],
  // std::size_t shape[3] and double scales[3] as const references to arrays
#ifdef __cpp_lib_span
  Status sample_points(std::span<const float> xs, std::span<const float> ys, std::span<const float> zs,
                       std::span<float> out, Error* error = nullptr) const;
  // ... a span overload per point, gradient, warp and grid call
#endif
};

const char* version();
}
```

Every method that calls C returns the C call's status, and when `error` is not null fills it with the status and, on a
failure, `hog_noise_last_error()`'s text. A method on an empty `Params` or `Sampler` passes its null handle to the C
call, so C refuses it and writes the message. A span overload whose sizes disagree calls nothing, and returns
`Status::BadLength` with its own message, `"<method>: sizes differ: xs 4, ys 4, zs 3, out 4"`, never C's last text.
Integer and float setters are named apart, so `set_int("octaves", 3)` never resolves to the float setter.

### S4. The C++ wrapper's tests

The C++ driver (S8) is the wrapper's test. It uses `hog_noise.hpp` and never calls a `hog_noise_` function directly,
and is built twice: C++17 with the pointer overloads, and C++20 with the span overloads for every call it makes. The
C++20 build defines `HOG_NOISE_DRIVER_SPANS`, under which the driver begins `#ifndef __cpp_lib_span` / `#error`, so a
build without the span overloads fails rather than quietly using pointers. Both builds have exceptions and RTTI off and
warnings as errors (S7).

### S5. The header and its drift test

`cbindgen.toml`: `language = "C"`, `style = "type"`, `cpp_compat = true`, `usize_is_size_t = true`, include guard
`HOG_NOISE_H`, `[enum] rename_variants = "ScreamingSnakeCase"` and `prefix_with_name = false` over Rust variants named
`HogNoiseOk`..., and `[export.rename]` from the Rust type names to `hog_noise_status`, `hog_noise_params` and
`hog_noise_sampler`.

`tests/header.rs` builds the header in memory with `cbindgen::Builder` and `cbindgen.toml`, reads
`include/hog_noise.h`, and fails when they differ, printing the first differing line of each and how to rewrite it:
`HOG_NOISE_WRITE_HEADER=1 cargo test -p hog-noise-c --test header`. Under that variable the test writes the file and
then **fails**, saying it wrote it and to run again without the variable, so it can never pass in CI by rewriting.
The comparison is byte for byte; `.gitattributes`' `eol=lf` makes the checked-in file LF on every checkout. The drift
test holds the header to the source; S1's names are held by the C driver, which calls every function in S1 at least
once (S8), so a name that differs fails its compile.

### S6. The crate's lints and rust.md

`hog-noise-c`'s `[lints]` are `hog-noise`'s table with these differences: `unsafe_code` is not set; `[lints.rust]
unsafe_op_in_unsafe_fn = "deny"`; `[lints.clippy] undocumented_unsafe_blocks = "warn"` and `missing_safety_doc =
"warn"`, both failures under `-D warnings`. No inner `#![...]` lint attribute in `src/`. Every export is `pub unsafe
extern "C" fn` with `#[unsafe(no_mangle)]` and a `# Safety` doc; every `unsafe` block has a `// SAFETY:` comment.

rust.md gains, under *Structure*, one line naming `hog-noise-c` as the crate that allows `unsafe` and holds the one
interior-mutable `static`, the thread-local message, with a link to the design's CI5 and CI6.

### S7. Building the drivers (`tests/drivers.rs`)

1. **Which compilers.** `build.rs` forwards `TARGET` and `HOST` to the crate's tests with `cargo:rustc-env`
   (`HOG_NOISE_C_TARGET`, `HOG_NOISE_C_HOST`). The test makes a `cc::Build` with those, `opt_level(0)`, `out_dir` under
   the drivers' folder, `cargo_metadata(false)`, and `cpp(false)` then `cpp(true)`, and takes each compiler with
   `try_get_compiler()`, using the `Tool`'s path, args and `get_envs()`.
2. **The probe.** Each compiler compiles an empty translation unit (`int hog_noise_probe;`) to an object. A compiler
   not found, not runnable, or failing that compile fails the test with a message naming it and how to install it
   (CI11). Only after both probes pass does any driver compile, so a driver's compile error is always the header's, the
   wrapper's or the driver's. The probe is a function with its own unit test, given a compiler path that does not
   exist, which must fail with the naming message.
3. **The static library.** The test runs `$CARGO rustc -p hog-noise-c --lib --crate-type staticlib --locked --color
   never [--release] -- --print native-static-libs` (`$CARGO` from the environment, else `cargo`), with `--release`
   when `cfg!(debug_assertions)` is false and `CARGO_TARGET_DIR` set to `<target>/c-drivers`, where `<target>` is the
   parent of `env!("CARGO_TARGET_TMPDIR")`. It takes the library from that folder's profile directory and the native
   libraries from the `native-static-libs:` line.
4. **The flags.** The C driver: `-std=c99 -pedantic-errors -Wall -Wextra -Werror` on gcc, `/std:c11 /W4 /WX` on MSVC
   (which has no C99 mode). The C++ driver: `-std=c++17` and `-std=c++20` with `-fno-exceptions -fno-rtti -Wall -Wextra
   -Werror` on g++; `/std:c++17` and `/std:c++20` with `/Zc:__cplusplus /EHs-c- /GR- /D_HAS_EXCEPTIONS=0 /W4 /WX` on
   MSVC. Each has `include/` on its include path, is compiled `/MD` on MSVC (the `Tool`'s own args), and is linked to
   the static library and the native libraries, on MSVC with the linker options after `/link`. The three executables go
   in `<target>/c-drivers/bin/`.

### S8. The hog set through the drivers

*The build calls the batch file below the **case list** (`<build>.cases`), since **Batch** is the glossary's word for
several tickets on one branch; the grammar is unchanged (*What the build found*).*

1. **The cases.** The test checks every hog grid is C order, and fails naming any that is not (no F-order hog grid
   exists, so no reorder is written). It writes one batch file of every hog case and a raw `f32` file of each point
   set, under `<target>/c-drivers/cases/`, and asserts no path it writes has whitespace.
2. **The batch file** is lines of space-separated words, one case per block:

   ```text
   case <id> <kind> <count> <output path>
   field <name> int <decimal>
   field <name> float <the f64's 16 lowercase hex digits>
   field <name> str <member name>
   points <path>
   grid <start0> <start1> <start2> <shape0> <shape1> <shape2> <scale0> <scale1> <scale2>
   end
   ```

   `<kind>` is `points3`, `points2`, `grad3`, `grad2`, `grid`, `warp3` or `warp2`. A `points` file holds the axes one
   after another, `<count>` `f32`s each, little-endian; a grid's scales are hex `f64`. Floats never cross as decimal
   text. A gradient case's output is the gradient alone.
3. **Each driver** reads the batch, and for each case builds a record with the setters, a sampler, calls the one
   function its kind names, and writes the output as raw little-endian `f32`. On any status but OK it writes the case
   id, the status and the message to stderr and exits 2. It frees everything it made. Before the cases, it calls
   `hog_noise_version()`, `hog_noise_sample()` at one point, `hog_noise_last_error()` and both `_free(NULL)`s, so every
   name in S1 is used.
4. **The comparison.** The test compares each output file's bits with the case's vector file, and fails naming each
   case that differs, by driver build, and each driver that exited nonzero, with its stderr.

`tests/common/mod.rs` reads `vectors/manifest.json` and checks each file's sha256 as the Rust crate's harness does,
rewritten here, not imported (rust.md: a crate never reaches into another member's files).

### S9. The other tests

- **`tests/records.rs`**: every record case of `spec/params.cases.json` through `hog_noise_params_new`, the setters
  and `hog_noise_sampler_new`, called from Rust. A JSON integer goes through `set_int`, a JSON number that is not an
  integer through `set_float`, a field the case's `nonfinite` list names through `set_float` with its decoded value,
  and any other string through `set_str`.
  - An accepted case: every setter and `_sampler_new` return `HOG_NOISE_OK`. With no getters, only the status is
    compared; the normalised values stay the Rust crate's test.
  - A refused case: `_sampler_new` returns its kind's status, and the message starts with `"<field>: "` when the case
    names a field.
  - `unknown_field`: the setter returns `HOG_NOISE_INVALID`, the message `"<name>: unknown field"`.
  - Not expressible in C: a case with a value that is not an integer, a number or a string. The test keeps a list of
    such cases, today `bool_for_int` alone, skips each by name with that reason printed, and fails if the list names a
    case not in the file, or the file has such a case the list does not name.
- **`tests/edges.rs`**, each against S1's rules, with output buffers filled with a sentinel first and checked unchanged
  after every refusal but a panic:
  - every null argument of every call: `HOG_NOISE_NULL_ARGUMENT`;
  - `n` of 0 with null buffers, on each point, gradient and warp call: `HOG_NOISE_OK`, nothing read;
  - an `n` whose `3n` overflows `size_t`, on the 3D gradient and the 3D warp, and an `n` whose byte size passes
    `isize::MAX` on `hog_noise_sample_points`: `HOG_NOISE_BAD_LENGTH`;
  - a grid `out_len` one short and one long, a shape whose product overflows, and `start[0] = i64::MAX` with
    `shape[0] = 2`: `HOG_NOISE_BAD_LENGTH`; and `start[0] = i64::MAX` with `shape[0] = 1`: `HOG_NOISE_OK`;
  - a gradient on a configuration with none, at `n` of 3 and of 0: `HOG_NOISE_NO_GRADIENT`;
  - a field set twice: the sampler's bits equal those of a sampler built from the second value alone;
  - `hog_noise_sample` equal to `Sampler::sample`; `_free(NULL)`; `hog_noise_version()` equal to the crate's version;
  - the message: set by a refusal, `""` after a success, unchanged by `last_error` and `version`, and unchanged on this
    thread while another thread is refused and then succeeds;
  - one sampler read from eight threads at once over the same points, each giving the single-threaded bits, and a
    compile-time assertion that `hog_noise_sampler` is `Send + Sync`.
- **The guards**: unit tests in `src/error.rs` run `guard`, `guard_void` and `guard_str` over closures that panic, and
  get `HOG_NOISE_PANIC` and a message naming the function, a swallowed panic with the message set, and a static `""`.
- **`tests/test_rust_crate.py`** runs its crate checks over both crates: each has its README, `LICENSE` and `NOTICE`
  byte for byte the repository's, and `publish = false`; no inner `#![allow]` in either's `src/`. Its lint-table check
  holds `hog-noise-c` to S6's table, and its no-runtime-dependency check applies to `hog-noise` alone, `hog-noise-c`'s
  one dependency being `hog-noise` by path.
- **A mutation**, shown once in the pull request: `hog_noise_sample_points` passing `ys` where `zs` goes fails all 239
  `points3` cases through all three driver builds.

### The documents

- The crate's README; `README.md` 126 gains the C interface beside the Rust crate.
- rust.md (S6), and `Docs/standards/testing-project.md` gains one line: the Rust tests need a C and a C++ compiler
  where they run (CI11).
- The ticket, the journal and the handoff, as every pull request.

### What the build found

*Amended by the build (2026-12-16, [PR #119](https://github.com/HogJonny-AMZN/HogNoise/pull/119)):*

- **The gcc and g++ flags held as written.** CI's `ubuntu-latest` leg, their first run anywhere, built all three
  drivers at S7.4's flags with no change, and they matched the 456 hog cases there as on MSVC.
- **Rule 2's message has no second colon.** Its grammar says `"<C function>: <argument>: <what>"` and its own example
  says `"hog_noise_sample_grid: out_len is <given>, the shape needs <product>"`; the build follows the example,
  `"<C function>: <argument> <what>"`.
- **An axis past `INT64_MAX` needed its own check.** The first build refused only an axis whose last point passed
  `INT64_MAX` from its start, so `shape[a] = 2^63` with `start[a] <= 0` was accepted, and walked its outer loop for
  nothing in a debug build. The deliberate review found it; the grid now refuses `shape[a]` past `INT64_MAX` first,
  as rule 2 says, and `hog-noise`'s grid fill returns at once when it has no cells.
- **"The batch file" is the case list.** **Batch** is the glossary's word for several tickets on one branch, so the
  drivers' input is called the case list (`<build>.cases`) in the code, with S8.2's grammar unchanged. A case's points
  are one file, `cases/<n>.f32`, its axes in turn, for S8.2's single `points` line, not the plan's P5 file per axis.
- **The drivers exit 4 on a case list they cannot read**, besides S8.3's 2 and S4's 3: a line outside a case, a case
  cut off, a number out of range, a short points file. The test runs each build on each.

## Acceptance

1. `make check` passes locally, unpiped, and CI's two `check` legs pass, with `tests/drivers.rs` running all 456 hog
   cases through the C driver and both C++ builds, bit for bit, in both profiles.
2. `tests/records.rs` passes every record case but `bool_for_int`, which it names.
3. `tests/edges.rs` and the guards' unit tests pass, each at S1's expected result.
4. The drift test passes on a fresh Windows checkout and on Linux.
5. The mutation fails the 239 `points3` cases in all three builds, shown in the pull request.
6. `hog-noise`'s own tests pass unchanged, and its `forbid(unsafe_code)` stands.
7. `tests/test_rust_crate.py` holds both crates.
8. CI's `Time against the limit` step on the pull request is quoted in it. If it warns (80% of 25 minutes), the pull
   request says so and boards a ticket to split the leg.

## Not in this

The design's *Out of scope*: an Unreal plugin, prebuilt libraries and publishing, getters, in-place sampling, threads
or SIMD inside a call, the GPU, and a Python rung.

## Decisions

Each a two-way door, recommended; the owner's acceptance of this spec accepts them.

| # | Decision | Why |
| --- | --- | --- |
| S1 | The names, types and parameter order above, the order of checks, the messages; arrays as pointers to three elements; `style = "type"` | What a C caller sees. `cbindgen` cannot write `const int64_t start[3]`, nor a tagged typedef with bare names in signatures (trial) |
| S2 | The three `_into` calls in `hog-noise`, sharing an infallible fill with the `Vec` versions | One code path, no `unwrap`, the existing errors unchanged |
| S3 | `Error*` out-parameters and empty objects in the wrapper; the null handle passed to C; span size checks with their own message | Nothing that can throw, no hand-written `Result`, and never a stale message |
| S4 | C++17 with pointers, C++20 with spans and an `#error` without them | Both overload sets run against the hog set, and a missing span build cannot pass |
| S5 | `HOG_NOISE_WRITE_HEADER=1` writes and then fails; the driver's calls hold S1's names | One command to fix the drift, which can never pass in CI |
| S6 | The lint table and the rust.md line | The design's CI5 and CI6, made exact |
| S7 | `build.rs` forwarding the target; probes by compiling an empty unit; `cargo rustc --crate-type staticlib` into its own folder | The test has no target of its own; `cl` has no version flag; `cargo test` builds no static library, and a shared target folder would contend for its lock |
| S8 | One batch file per driver, floats as hex and raw `f32` | Exact bits, one process per driver build |
| S9 | The record cases and edges from Rust, through an `rlib` crate type the tests link; skipped record cases listed by name | They compare no floats, so the drivers add nothing but time; nothing is skipped silently |
| S10 | A setter's null record or name is `HOG_NOISE_NULL_ARGUMENT`, and `unknown_field`'s message is `"<name>: unknown field"` | The design's CI1 and its proof disagreed; the design now says this too |
| S11 | `cbindgen` without its default features | Its command line is not needed, and its dependencies would be |
| S12 | The C driver at `/std:c11` on MSVC | MSVC has no C99 mode; C99 is proven on Linux |

## Open risks

- **Time.** Each profile adds a nested `hog-noise` build and `cbindgen`'s parser to the Rust tests. Acceptance 8 makes
  the build's pull request measure it.
- **gcc and g++ are not tried here.** The trials ran on MSVC only; the Linux flags are the documented ones, and CI's
  Linux leg is the first run. A flag that fails there is fixed in the build's pull request and said in it.

## Cost

As the design: 1 to 2 days, and about half a day for the C++ wrapper. One pull request, built test first.

## Terms introduced

**Case list**, added by the build: the drivers' input, `<build>.cases`, with S8.2's grammar (the glossary). No other beyond the design's **C interface** and **C++ wrapper**.
