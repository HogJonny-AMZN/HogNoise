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
            throw new InvalidOperationException($"the fractal {k.Fractal.Name()} is not ported: new Sampler refuses it");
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
            throw new InvalidOperationException($"the fractal {k.Fractal.Name()} is not ported: new Sampler refuses it");
        }
    }
}
