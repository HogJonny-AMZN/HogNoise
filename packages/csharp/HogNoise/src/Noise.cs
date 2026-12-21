// The single-octave noises' dispatch (scalar.py's noise_single2 and noise_single3), with an arm per noise this build
// has ported, and the lattice noises: Value and Perlin.
using System;

namespace HogNoise
{
    /// <summary>The dispatch to one noise at one point, and the lattice noises.</summary>
    internal static partial class Noise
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
                case NoiseType.OpenSimplex2:
                    return OpenSimplex2In2D(seed, x, y);
                case NoiseType.OpenSimplex2S:
                    return OpenSimplex2SIn2D(seed, x, y);
                case NoiseType.Perlin:
                    return PerlinIn2D(seed, x, y);
                case NoiseType.Value:
                    return ValueIn2D(seed, x, y);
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
                case NoiseType.OpenSimplex2:
                    return OpenSimplex2In3D(seed, x, y, z);
                case NoiseType.OpenSimplex2S:
                    return OpenSimplex2SIn3D(seed, x, y, z);
                case NoiseType.Perlin:
                    return PerlinIn3D(seed, x, y, z);
                case NoiseType.Value:
                    return ValueIn3D(seed, x, y, z);
                default:
                    throw new InvalidOperationException($"the noise {noiseType.Name()} is not ported: new Sampler refuses it");
            }
        }

        /// <remarks>scalar.py: value2</remarks>
        internal static double ValueIn2D(long seed, double x, double y)
        {
            long x0 = Hash.FastFloor(x);
            long y0 = Hash.FastFloor(y);
            double xs = Hash.InterpHermite(x - x0);
            double ys = Hash.InterpHermite(y - y0);
            x0 = Hash.Wrap32(unchecked(x0 * Hash.PrimeX));
            y0 = Hash.Wrap32(unchecked(y0 * Hash.PrimeY));
            long x1 = Hash.Wrap32(x0 + Hash.PrimeX);
            long y1 = Hash.Wrap32(y0 + Hash.PrimeY);
            double xf0 = Hash.Lerp(Hash.ValCoord2(seed, x0, y0), Hash.ValCoord2(seed, x1, y0), xs);
            double xf1 = Hash.Lerp(Hash.ValCoord2(seed, x0, y1), Hash.ValCoord2(seed, x1, y1), xs);
            return Hash.Lerp(xf0, xf1, ys);
        }

        /// <remarks>scalar.py: value3</remarks>
        internal static double ValueIn3D(long seed, double x, double y, double z)
        {
            long x0 = Hash.FastFloor(x);
            long y0 = Hash.FastFloor(y);
            long z0 = Hash.FastFloor(z);
            double xs = Hash.InterpHermite(x - x0);
            double ys = Hash.InterpHermite(y - y0);
            double zs = Hash.InterpHermite(z - z0);
            x0 = Hash.Wrap32(unchecked(x0 * Hash.PrimeX));
            y0 = Hash.Wrap32(unchecked(y0 * Hash.PrimeY));
            z0 = Hash.Wrap32(unchecked(z0 * Hash.PrimeZ));
            long x1 = Hash.Wrap32(x0 + Hash.PrimeX);
            long y1 = Hash.Wrap32(y0 + Hash.PrimeY);
            long z1 = Hash.Wrap32(z0 + Hash.PrimeZ);
            double xf00 = Hash.Lerp(Hash.ValCoord3(seed, x0, y0, z0), Hash.ValCoord3(seed, x1, y0, z0), xs);
            double xf10 = Hash.Lerp(Hash.ValCoord3(seed, x0, y1, z0), Hash.ValCoord3(seed, x1, y1, z0), xs);
            double xf01 = Hash.Lerp(Hash.ValCoord3(seed, x0, y0, z1), Hash.ValCoord3(seed, x1, y0, z1), xs);
            double xf11 = Hash.Lerp(Hash.ValCoord3(seed, x0, y1, z1), Hash.ValCoord3(seed, x1, y1, z1), xs);
            double yf0 = Hash.Lerp(xf00, xf10, ys);
            double yf1 = Hash.Lerp(xf01, xf11, ys);
            return Hash.Lerp(yf0, yf1, zs);
        }

        /// <remarks>scalar.py: perlin2</remarks>
        internal static double PerlinIn2D(long seed, double x, double y)
        {
            long x0 = Hash.FastFloor(x);
            long y0 = Hash.FastFloor(y);
            double xd0 = x - x0;
            double yd0 = y - y0;
            double xd1 = xd0 - 1.0;
            double yd1 = yd0 - 1.0;
            double xs = Hash.InterpQuintic(xd0);
            double ys = Hash.InterpQuintic(yd0);
            x0 = Hash.Wrap32(unchecked(x0 * Hash.PrimeX));
            y0 = Hash.Wrap32(unchecked(y0 * Hash.PrimeY));
            long x1 = Hash.Wrap32(x0 + Hash.PrimeX);
            long y1 = Hash.Wrap32(y0 + Hash.PrimeY);
            double xf0 = Hash.Lerp(Hash.GradCoord2(seed, x0, y0, xd0, yd0), Hash.GradCoord2(seed, x1, y0, xd1, yd0), xs);
            double xf1 = Hash.Lerp(Hash.GradCoord2(seed, x0, y1, xd0, yd1), Hash.GradCoord2(seed, x1, y1, xd1, yd1), xs);
            return Hash.Lerp(xf0, xf1, ys) * 1.4247691104677813;
        }

        /// <remarks>scalar.py: perlin3</remarks>
        internal static double PerlinIn3D(long seed, double x, double y, double z)
        {
            long x0 = Hash.FastFloor(x);
            long y0 = Hash.FastFloor(y);
            long z0 = Hash.FastFloor(z);
            double xd0 = x - x0;
            double yd0 = y - y0;
            double zd0 = z - z0;
            double xd1 = xd0 - 1.0;
            double yd1 = yd0 - 1.0;
            double zd1 = zd0 - 1.0;
            double xs = Hash.InterpQuintic(xd0);
            double ys = Hash.InterpQuintic(yd0);
            double zs = Hash.InterpQuintic(zd0);
            x0 = Hash.Wrap32(unchecked(x0 * Hash.PrimeX));
            y0 = Hash.Wrap32(unchecked(y0 * Hash.PrimeY));
            z0 = Hash.Wrap32(unchecked(z0 * Hash.PrimeZ));
            long x1 = Hash.Wrap32(x0 + Hash.PrimeX);
            long y1 = Hash.Wrap32(y0 + Hash.PrimeY);
            long z1 = Hash.Wrap32(z0 + Hash.PrimeZ);
            double xf00 = Hash.Lerp(
                Hash.GradCoord3(seed, x0, y0, z0, xd0, yd0, zd0), Hash.GradCoord3(seed, x1, y0, z0, xd1, yd0, zd0), xs);
            double xf10 = Hash.Lerp(
                Hash.GradCoord3(seed, x0, y1, z0, xd0, yd1, zd0), Hash.GradCoord3(seed, x1, y1, z0, xd1, yd1, zd0), xs);
            double xf01 = Hash.Lerp(
                Hash.GradCoord3(seed, x0, y0, z1, xd0, yd0, zd1), Hash.GradCoord3(seed, x1, y0, z1, xd1, yd0, zd1), xs);
            double xf11 = Hash.Lerp(
                Hash.GradCoord3(seed, x0, y1, z1, xd0, yd1, zd1), Hash.GradCoord3(seed, x1, y1, z1, xd1, yd1, zd1), xs);
            double yf0 = Hash.Lerp(xf00, xf10, ys);
            double yf1 = Hash.Lerp(xf01, xf11, ys);
            return Hash.Lerp(yf0, yf1, zs) * 0.964921414852142333984375;
        }
    }
}
