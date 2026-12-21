// The single-octave noises' dispatch (scalar.py's noise_single2 and noise_single3), with an arm per noise this build
// has ported.
using System;

namespace HogNoise
{
    /// <summary>The dispatch to one noise at one point.</summary>
    internal static class Noise
    {
        /// <summary>One 2D noise at one point, unrounded.</summary>
        /// <remarks>scalar.py: noise_single2</remarks>
        /// <exception cref="InvalidOperationException">For a noise this build has not ported: <c>new Sampler</c> refuses
        /// it first, so this is an invariant, not a refusal.</exception>
        internal static double SingleIn2D(
            NoiseType noiseType,
            long seed,
            double x,
            double y,
            CellularDistance cellularDistance,
            CellularReturn cellularReturn,
            double cellularJitter,
            NoiseType lookupType,
            double lookupFrequency)
        {
            switch (noiseType)
            {
                default:
                    throw new InvalidOperationException($"the noise {noiseType.Name()} is not ported: new Sampler refuses it");
            }
        }

        /// <summary>One 3D noise at one point, unrounded.</summary>
        /// <remarks>scalar.py: noise_single3</remarks>
        /// <exception cref="InvalidOperationException">For a noise this build has not ported: <c>new Sampler</c> refuses
        /// it first, so this is an invariant, not a refusal.</exception>
        internal static double SingleIn3D(
            NoiseType noiseType,
            long seed,
            double x,
            double y,
            double z,
            CellularDistance cellularDistance,
            CellularReturn cellularReturn,
            double cellularJitter,
            NoiseType lookupType,
            double lookupFrequency)
        {
            switch (noiseType)
            {
                default:
                    throw new InvalidOperationException($"the noise {noiseType.Name()} is not ported: new Sampler refuses it");
            }
        }
    }
}
