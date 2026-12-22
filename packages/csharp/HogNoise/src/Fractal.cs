// The fractals over the single-octave noises (scalar.py's fractal2 and fractal3), for the types this build has ported.
using System;

namespace HogNoise
{
    /// <summary>The scalars of a record's kernel arguments the fractal and the noise take, read once by
    /// <see cref="Sampler"/>.</summary>
    internal readonly struct Kernel
    {
        internal Kernel(NoiseParams p)
        {
            NoiseType = p.NoiseType;
            Fractal = p.NoiseFractalType();
            Octaves = p.Octaves;
            Lacunarity = p.Lacunarity;
            Gain = p.Gain;
            Weighted = p.WeightedStrength;
            PingPong = p.PingPongStrength;
            Bounding = p.FractalBounding();
            CellularDistance = p.CellularDistance;
            CellularReturn = p.CellularReturn;
            CellularJitter = p.CellularJitter;
            LookupType = p.CellularLookupType;
            LookupFrequency = p.CellularLookupFrequency;
            WarpType = p.DomainWarp;
            Frequency = (float)p.Frequency;
            WarpAmp = p.DomainWarpAmp * p.FractalBounding();
            WarpFractal = p.WarpFractal();
            WarpTransform = p.WarpTransform3D();
            PerturbType = p.Perturb;
            PerturbAmp = p.PerturbAmp;
            PerturbFrequency = p.PerturbFrequency;
            PerturbOctaves = p.PerturbOctaves;
            PerturbLacunarity = p.PerturbLacunarity;
            PerturbGain = p.PerturbGain;
            PerturbNormalise = p.PerturbNormaliseLength * Frequency;
        }

        internal NoiseType NoiseType { get; }
        internal FractalType Fractal { get; }
        internal long Octaves { get; }
        internal double Lacunarity { get; }
        internal double Gain { get; }
        internal double Weighted { get; }
        internal double PingPong { get; }
        internal double Bounding { get; }
        internal CellularDistance CellularDistance { get; }
        internal CellularReturn CellularReturn { get; }
        internal double CellularJitter { get; }
        internal NoiseType LookupType { get; }
        internal double LookupFrequency { get; }

        /// <summary><c>domain_warp</c>: <c>None</c> leaves a point where it is.</summary>
        internal DomainWarpType WarpType { get; }

        /// <summary>The frequency as float32, widened: the warp's <c>freq</c>, and the warped point's scale.</summary>
        internal double Frequency { get; }

        /// <summary><c>domain_warp_amp * fractal_bounding</c>, <c>kernel_args</c>' <c>warp_amp</c>.</summary>
        internal double WarpAmp { get; }

        /// <summary><c>warp_fractal()</c>: 0 single, 1 progressive, 2 independent.</summary>
        internal long WarpFractal { get; }

        /// <summary><c>warp_transform_3d()</c>, the warp's own 3D transform.</summary>
        internal Transform3D WarpTransform { get; }

        /// <summary><c>perturb</c>: <c>None</c> leaves a point where it is.</summary>
        internal PerturbType PerturbType { get; }

        internal double PerturbAmp { get; }
        internal double PerturbFrequency { get; }
        internal long PerturbOctaves { get; }
        internal double PerturbLacunarity { get; }
        internal double PerturbGain { get; }

        /// <summary><c>perturb_normalise_length</c> times <see cref="Frequency"/>: the length a normalising perturb
        /// scales a point to.</summary>
        internal double PerturbNormalise { get; }
    }

    /// <summary>The fractal sum over a noise's octaves.</summary>
    internal static class Fractal
    {
        /// <summary>The 2D fractal at one point, unrounded.</summary>
        /// <remarks>scalar.py: fractal2</remarks>
        /// <exception cref="InvalidOperationException">For a fractal this build has not ported: <c>new Sampler</c>
        /// refuses it first.</exception>
        internal static double In2D(in Kernel k, long seed, double x, double y)
        {
            if (k.Fractal == FractalType.None)
            {
                return Noise.SingleIn2D(
                    k.NoiseType, seed, x, y, k.CellularDistance, k.CellularReturn, k.CellularJitter, k.LookupType,
                    k.LookupFrequency);
            }
            double total = 0.0;
            double amp = FirstAmp(k);
            for (long octave = 0; octave < k.Octaves; octave++)
            {
                double n = Noise.SingleIn2D(
                    k.NoiseType, seed, x, y, k.CellularDistance, k.CellularReturn, k.CellularJitter, k.LookupType,
                    k.LookupFrequency);
                seed++;
                // scalar.py's 2D FBm clamps n + 1 to 2 (line 1773); its 3D FBm does not (line 1840)
                (double term, double? weight) = Octave(k, octave, n, amp, Hash.PyMin(n + 1.0, 2.0));
                total += term;
                if (weight is double w)
                {
                    amp *= w;
                }
                x *= k.Lacunarity;
                y *= k.Lacunarity;
                amp *= k.Gain;
            }
            return total;
        }

        /// <summary>The amplitude the first octave takes: RigidMulti's is 1.0, every other fractal's the bounding.</summary>
        private static double FirstAmp(in Kernel k) => k.Fractal == FractalType.RigidMulti ? 1.0 : k.Bounding;

        /// <summary>One octave's term of the total, and the weight its amplitude takes, from its noise
        /// <paramref name="n"/>, octave <paramref name="octave"/>'s; no weight for RigidMulti, whose amplitude moves by
        /// gain alone. <paramref name="fbmWeight"/> is the FBm weight's argument, <c>n + 1</c> clamped in 2D
        /// and not in 3D.</summary>
        private static (double Term, double? Weight) Octave(in Kernel k, long octave, double n, double amp, double fbmWeight)
        {
            switch (k.Fractal)
            {
                case FractalType.Fbm:
                    return (n * amp, Hash.Lerp(1.0, fbmWeight * 0.5, k.Weighted));
                case FractalType.Ridged:
                    {
                        double r = Math.Abs(n);
                        return (((r * -2.0) + 1.0) * amp, Hash.Lerp(1.0, 1.0 - r, k.Weighted));
                    }
                case FractalType.PingPong:
                    {
                        double p = Hash.PingPong((n + 1.0) * k.PingPong);
                        return ((p - 0.5) * 2.0 * amp, Hash.Lerp(1.0, p, k.Weighted));
                    }
                case FractalType.Billow:
                    {
                        // FastNoiseSIMD: |n| * 2 - 1, weighted by (n + 1) * 0.5 unclamped, in both dimensions
                        double b = (Math.Abs(n) * 2.0) - 1.0;
                        return (b * amp, Hash.Lerp(1.0, (b + 1.0) * 0.5, k.Weighted));
                    }
                case FractalType.RigidMulti:
                    {
                        // FastNoiseSIMD: 1 - |n|, the first octave added and the rest subtracted, its amplitude moved
                        // by gain alone
                        double r = 1.0 - Math.Abs(n);
                        return (octave == 0 ? r * amp : -r * amp, null);
                    }
                default:
                    throw new InvalidOperationException($"the fractal {k.Fractal.Name()} is not ported: new Sampler refuses it");
            }
        }

        /// <summary>The 3D fractal at one point, unrounded.</summary>
        /// <remarks>scalar.py: fractal3</remarks>
        /// <exception cref="InvalidOperationException">For a fractal this build has not ported: <c>new Sampler</c>
        /// refuses it first.</exception>
        internal static double In3D(in Kernel k, long seed, double x, double y, double z)
        {
            if (k.Fractal == FractalType.None)
            {
                return Noise.SingleIn3D(
                    k.NoiseType, seed, x, y, z, k.CellularDistance, k.CellularReturn, k.CellularJitter, k.LookupType,
                    k.LookupFrequency);
            }
            double total = 0.0;
            double amp = FirstAmp(k);
            for (long octave = 0; octave < k.Octaves; octave++)
            {
                double n = Noise.SingleIn3D(
                    k.NoiseType, seed, x, y, z, k.CellularDistance, k.CellularReturn, k.CellularJitter, k.LookupType,
                    k.LookupFrequency);
                seed++;
                (double term, double? weight) = Octave(k, octave, n, amp, n + 1.0);
                total += term;
                if (weight is double w)
                {
                    amp *= w;
                }
                x *= k.Lacunarity;
                y *= k.Lacunarity;
                z *= k.Lacunarity;
                amp *= k.Gain;
            }
            return total;
        }
    }
}
