# Drop-in shims for the old bindings: change one import, keep the script

**Section:** icebox
**Owner:** none
**State:** Draft: Iceboxed
**Cost:** 1.5 d (pyfastnoisesimd about 1 d, pyfastnoiselite about 0.5 d, each after its API is listed call by call)
**Verdict:** Good, cheap, and worth it before PyPI: "change one import" is the strongest thing HogNoise can say to the people the README speaks to first
**Raised:** [the session journal, 2026-11-28](../../journal/2026-11/2026-11-28-HogJonny-AMZN-0006.md): the owner, *"Should we consider a API wrapper that would make it a drop in replacement compatible without requiring some to re-write their code?"*, then *"Yes"* to this row

HogNoise matches FastNoiseLite's output, not its bindings' calls: a `NoiseParams` record and `make_sampler`, where the
bindings have a mutable object with setters or properties. A script written for a binding is rewritten at its
configure and sample calls. A shim in HogNoise, with the binding's own classes, names, shapes and dtypes over a
sampler, lets the script run unchanged but for its import:

```python
# import pyfastnoisesimd as fns
import hog_noise.compat.pyfastnoisesimd as fns
```

Not even that line would need to change only if HogNoise installed a module under the binding's own name, which would
clash with the real package and pass HogNoise off as it. So: one import, never zero.

1. **pyfastnoisesimd first.** The binding stuck on Python 3.9, the one the README addresses first and the one HogNoise
   replaced for its author. Its nested settings (fractal, perturb, cellular), its grid and coordinate calls, and its
   grid's axis order are all to be matched. It no longer installs on 3.11 and later, so its calls and outputs are
   recorded once on 3.9 and the shim is checked against that record.
2. **pyfastnoiselite.** HogNoise already runs it as its reference rung, so a test runs one script through the binding
   and through the shim and compares the two.

The first step of each is to read the binding's real API and list every call; the names here are from memory.

**The catch.** FastNoiseSIMD's Perlin, value and cellular hash differently in HogNoise (the README), so through the
shim those three run unchanged and look different. The shim says so in one log line naming the noise type, and its
documentation lists the three: a script whose look changes without a word is worse than one that fails.
