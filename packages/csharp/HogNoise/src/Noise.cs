// The single-octave noises' dispatch (scalar.py's noise_single2 and noise_single3), cellular's lookup (its
// _lookup_single2 and _lookup_single3), and the lattice noises: Value and Perlin.
using System;

namespace HogNoise
{
    /// <summary>The dispatch to one noise at one point, and the lattice noises.</summary>
    internal static partial class Noise
    {
        /// <summary>One 2D noise at one point, unrounded.</summary>
        /// <remarks>scalar.py: noise_single2</remarks>
        internal static double SingleIn2D(
            NoiseType noiseType,
            long seed,
            double x,
            double y,
            CellularDistance cellularDistance,
            CellularReturn cellularReturn,
            double cellularJitter,
            NoiseType lookupType,
            double lookupFrequency) =>
            noiseType == NoiseType.Cellular
                ? CellularIn2D(seed, x, y, cellularDistance, cellularReturn, cellularJitter, lookupType, lookupFrequency)
                : SmoothIn2D(noiseType, seed, x, y);

        /// <summary>The noise a NoiseLookup cell samples, transformed by its own type first.</summary>
        /// <remarks>scalar.py: _lookup_single2</remarks>
        internal static double LookupIn2D(NoiseType noiseType, long seed, double x, double y)
        {
            (x, y) = Transforms.Apply2D(noiseType, x, y);
            return SmoothIn2D(noiseType, seed, x, y);
        }

        /// <summary>The noise a NoiseLookup cell samples: the OpenSimplex2 types take the OpenSimplex2 default
        /// transform first, the rest none.</summary>
        /// <remarks>scalar.py: _lookup_single3</remarks>
        internal static double LookupIn3D(NoiseType noiseType, long seed, double x, double y, double z)
        {
            if (noiseType == NoiseType.OpenSimplex2 || noiseType == NoiseType.OpenSimplex2S)
            {
                (x, y, z) = Transforms.Apply3D(Transform3D.DefaultOpenSimplex2, x, y, z);
            }
            return SmoothIn3D(noiseType, seed, x, y, z);
        }

        /// <summary>Every 2D noise but cellular, which gives 0.0: <c>noise_single2</c>'s other branches, and
        /// <c>_lookup_single2</c>'s.</summary>
        /// <exception cref="InvalidOperationException">For a value no member of the enum has: <c>new Sampler</c> refuses
        /// it first, so this is an invariant, not a refusal.</exception>
        private static double SmoothIn2D(NoiseType noiseType, long seed, double x, double y)
        {
            switch (noiseType)
            {
                case NoiseType.OpenSimplex2:
                    return OpenSimplex2In2D(seed, x, y);
                case NoiseType.OpenSimplex2S:
                    return OpenSimplex2SIn2D(seed, x, y);
                case NoiseType.Perlin:
                    return PerlinIn2D(seed, x, y);
                case NoiseType.ValueCubic:
                    return ValueCubicIn2D(seed, x, y);
                case NoiseType.Value:
                    return ValueIn2D(seed, x, y);
                case NoiseType.WhiteNoise:
                    return Fns.WhiteNoiseIn2D(seed, x, y);
                case NoiseType.SimplexClassic:
                    return Fns.SimplexClassicIn2D(seed, x, y);
                case NoiseType.Cellular:
                    return 0.0;
                default:
                    throw new InvalidOperationException($"the noise {(int)noiseType} is no noise type: new Sampler refuses it");
            }
        }

        /// <summary>Every 3D noise but cellular, which gives 0.0: <c>noise_single3</c>'s other branches, and
        /// <c>_lookup_single3</c>'s.</summary>
        /// <exception cref="InvalidOperationException">For a value no member of the enum has: <c>new Sampler</c> refuses
        /// it first, so this is an invariant, not a refusal.</exception>
        private static double SmoothIn3D(NoiseType noiseType, long seed, double x, double y, double z)
        {
            switch (noiseType)
            {
                case NoiseType.OpenSimplex2:
                    return OpenSimplex2In3D(seed, x, y, z);
                case NoiseType.OpenSimplex2S:
                    return OpenSimplex2SIn3D(seed, x, y, z);
                case NoiseType.Perlin:
                    return PerlinIn3D(seed, x, y, z);
                case NoiseType.ValueCubic:
                    return ValueCubicIn3D(seed, x, y, z);
                case NoiseType.Value:
                    return ValueIn3D(seed, x, y, z);
                case NoiseType.WhiteNoise:
                    return Fns.WhiteNoiseIn3D(seed, x, y, z);
                case NoiseType.SimplexClassic:
                    return Fns.SimplexClassicIn3D(seed, x, y, z);
                case NoiseType.Cellular:
                    return 0.0;
                default:
                    throw new InvalidOperationException($"the noise {(int)noiseType} is no noise type: new Sampler refuses it");
            }
        }

        /// <summary>One 3D noise at one point, unrounded.</summary>
        /// <remarks>scalar.py: noise_single3</remarks>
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
            double lookupFrequency) =>
            noiseType == NoiseType.Cellular
                ? CellularIn3D(seed, x, y, z, cellularDistance, cellularReturn, cellularJitter, lookupType, lookupFrequency)
                : SmoothIn3D(noiseType, seed, x, y, z);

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

        /// <remarks>scalar.py: value_cubic2</remarks>
        internal static double ValueCubicIn2D(long seed, double x, double y)
        {
            long x1 = Hash.FastFloor(x);
            long y1 = Hash.FastFloor(y);
            double xs = x - x1;
            double ys = y - y1;
            x1 = Hash.Wrap32(unchecked(x1 * Hash.PrimeX));
            y1 = Hash.Wrap32(unchecked(y1 * Hash.PrimeY));
            long x0 = Hash.Wrap32(x1 - Hash.PrimeX);
            long y0 = Hash.Wrap32(y1 - Hash.PrimeY);
            long x2 = Hash.Wrap32(x1 + Hash.PrimeX);
            long y2 = Hash.Wrap32(y1 + Hash.PrimeY);
            long x3 = Hash.Wrap32(x1 + Hash.Wrap32(Hash.PrimeX << 1));
            long y3 = Hash.Wrap32(y1 + Hash.Wrap32(Hash.PrimeY << 1));
            return Hash.CubicLerp(
                ValueCubicRow2(seed, x0, x1, x2, x3, y0, xs),
                ValueCubicRow2(seed, x0, x1, x2, x3, y1, xs),
                ValueCubicRow2(seed, x0, x1, x2, x3, y2, xs),
                ValueCubicRow2(seed, x0, x1, x2, x3, y3, xs),
                ys) * (1.0 / (1.5 * 1.5));
        }

        /// <summary>One row of <c>value_cubic2</c>'s sixteen corners, as its inner <c>_cubic_lerp</c> calls.</summary>
        private static double ValueCubicRow2(long seed, long x0, long x1, long x2, long x3, long yp, double xs) =>
            Hash.CubicLerp(
                Hash.ValCoord2(seed, x0, yp),
                Hash.ValCoord2(seed, x1, yp),
                Hash.ValCoord2(seed, x2, yp),
                Hash.ValCoord2(seed, x3, yp),
                xs);

        /// <remarks>scalar.py: value_cubic3</remarks>
        internal static double ValueCubicIn3D(long seed, double x, double y, double z)
        {
            long x1 = Hash.FastFloor(x);
            long y1 = Hash.FastFloor(y);
            long z1 = Hash.FastFloor(z);
            double xs = x - x1;
            double ys = y - y1;
            double zs = z - z1;
            x1 = Hash.Wrap32(unchecked(x1 * Hash.PrimeX));
            y1 = Hash.Wrap32(unchecked(y1 * Hash.PrimeY));
            z1 = Hash.Wrap32(unchecked(z1 * Hash.PrimeZ));
            long x0 = Hash.Wrap32(x1 - Hash.PrimeX);
            long y0 = Hash.Wrap32(y1 - Hash.PrimeY);
            long z0 = Hash.Wrap32(z1 - Hash.PrimeZ);
            long x2 = Hash.Wrap32(x1 + Hash.PrimeX);
            long y2 = Hash.Wrap32(y1 + Hash.PrimeY);
            long z2 = Hash.Wrap32(z1 + Hash.PrimeZ);
            long x3 = Hash.Wrap32(x1 + Hash.Wrap32(Hash.PrimeX << 1));
            long y3 = Hash.Wrap32(y1 + Hash.Wrap32(Hash.PrimeY << 1));
            long z3 = Hash.Wrap32(z1 + Hash.Wrap32(Hash.PrimeZ << 1));
            return Hash.CubicLerp(
                ValueCubicPlane3(seed, x0, x1, x2, x3, y0, y1, y2, y3, z0, xs, ys),
                ValueCubicPlane3(seed, x0, x1, x2, x3, y0, y1, y2, y3, z1, xs, ys),
                ValueCubicPlane3(seed, x0, x1, x2, x3, y0, y1, y2, y3, z2, xs, ys),
                ValueCubicPlane3(seed, x0, x1, x2, x3, y0, y1, y2, y3, z3, xs, ys),
                zs) * (1.0 / (1.5 * 1.5 * 1.5));
        }

        /// <remarks>scalar.py: _value_cubic3_row</remarks>
        private static double ValueCubicRow3(long seed, long x0, long x1, long x2, long x3, long yp, long zp, double xs) =>
            Hash.CubicLerp(
                Hash.ValCoord3(seed, x0, yp, zp),
                Hash.ValCoord3(seed, x1, yp, zp),
                Hash.ValCoord3(seed, x2, yp, zp),
                Hash.ValCoord3(seed, x3, yp, zp),
                xs);

        /// <remarks>scalar.py: _value_cubic3_plane</remarks>
        private static double ValueCubicPlane3(
            long seed,
            long x0,
            long x1,
            long x2,
            long x3,
            long y0,
            long y1,
            long y2,
            long y3,
            long zp,
            double xs,
            double ys) =>
            Hash.CubicLerp(
                ValueCubicRow3(seed, x0, x1, x2, x3, y0, zp, xs),
                ValueCubicRow3(seed, x0, x1, x2, x3, y1, zp, xs),
                ValueCubicRow3(seed, x0, x1, x2, x3, y2, zp, xs),
                ValueCubicRow3(seed, x0, x1, x2, x3, y3, zp, xs),
                ys);
    }
}
