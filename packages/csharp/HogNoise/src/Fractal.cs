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
            double amp = k.Bounding;
            for (long octave = 0; octave < k.Octaves; octave++)
            {
                double n = Noise.SingleIn2D(
                    k.NoiseType, seed, x, y, k.CellularDistance, k.CellularReturn, k.CellularJitter, k.LookupType,
                    k.LookupFrequency);
                seed++;
                // scalar.py's 2D FBm clamps n + 1 to 2 (line 1773); its 3D FBm does not (line 1840)
                (double term, double weight) = Octave(k, n, amp, Hash.PyMin(n + 1.0, 2.0));
                total += term;
                amp *= weight;
                x *= k.Lacunarity;
                y *= k.Lacunarity;
                amp *= k.Gain;
            }
            return total;
        }

        /// <summary>One octave's term of the total, and the weight its amplitude takes, from its noise
        /// <paramref name="n"/>; <paramref name="fbmWeight"/> is the FBm weight's argument, <c>n + 1</c> clamped in 2D
        /// and not in 3D.</summary>
        private static (double Term, double Weight) Octave(in Kernel k, double n, double amp, double fbmWeight)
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
            double amp = k.Bounding;
            for (long octave = 0; octave < k.Octaves; octave++)
            {
                double n = Noise.SingleIn3D(
                    k.NoiseType, seed, x, y, z, k.CellularDistance, k.CellularReturn, k.CellularJitter, k.LookupType,
                    k.LookupFrequency);
                seed++;
                (double term, double weight) = Octave(k, n, amp, n + 1.0);
                total += term;
                amp *= weight;
                x *= k.Lacunarity;
                y *= k.Lacunarity;
                z *= k.Lacunarity;
                amp *= k.Gain;
            }
            return total;
        }
    }
}
