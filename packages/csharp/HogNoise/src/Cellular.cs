// Cellular (Worley) noise (scalar.py's *cellular* section): every distance and return, FastNoiseSIMD's NoiseLookup and
// Cave among them. A cell index comes from FastRound, an unchecked (long) at an extreme coordinate, so the 3 x 3
// (x 3) scan adds three constant offsets to it inside unchecked, and each product with a prime wraps.
using System;

namespace HogNoise
{
    /// <summary>Cellular noise.</summary>
    internal static partial class Noise
    {
        /// <summary>What a 2D scan finds: the two nearest distances, the nearest cell's hash and its jittered
        /// point.</summary>
        internal readonly struct Nearest2D
        {
            internal Nearest2D(double distance0, double distance1, long closestHash, double cellX, double cellY)
            {
                Distance0 = distance0;
                Distance1 = distance1;
                ClosestHash = closestHash;
                CellX = cellX;
                CellY = cellY;
            }

            internal double Distance0 { get; }
            internal double Distance1 { get; }
            internal long ClosestHash { get; }
            internal double CellX { get; }
            internal double CellY { get; }
        }

        /// <summary>What a 3D scan finds, as <see cref="Nearest2D"/>.</summary>
        internal readonly struct Nearest3D
        {
            internal Nearest3D(double distance0, double distance1, long closestHash, double cellX, double cellY, double cellZ)
            {
                Distance0 = distance0;
                Distance1 = distance1;
                ClosestHash = closestHash;
                CellX = cellX;
                CellY = cellY;
                CellZ = cellZ;
            }

            internal double Distance0 { get; }
            internal double Distance1 { get; }
            internal long ClosestHash { get; }
            internal double CellX { get; }
            internal double CellY { get; }
            internal double CellZ { get; }
        }

        /// <summary>One candidate's 2D distance by the metric; Euclidean and EuclideanSq are both the square, the root
        /// taken at the finish.</summary>
        private static double Distance2D(CellularDistance metric, double vx, double vy)
        {
            switch (metric)
            {
                case CellularDistance.Manhattan:
                    return Math.Abs(vx) + Math.Abs(vy);
                case CellularDistance.Hybrid:
                    return (Math.Abs(vx) + Math.Abs(vy)) + ((vx * vx) + (vy * vy));
                case CellularDistance.Natural:
                    return (Math.Abs(vx) + Math.Abs(vy)) * ((vx * vx) + (vy * vy));
                default:
                    return (vx * vx) + (vy * vy);
            }
        }

        /// <summary>One candidate's 3D distance by the metric, as <see cref="Distance2D"/>.</summary>
        private static double Distance3D(CellularDistance metric, double vx, double vy, double vz)
        {
            switch (metric)
            {
                case CellularDistance.Manhattan:
                    return Math.Abs(vx) + Math.Abs(vy) + Math.Abs(vz);
                case CellularDistance.Hybrid:
                    return (Math.Abs(vx) + Math.Abs(vy) + Math.Abs(vz)) + ((vx * vx) + (vy * vy) + (vz * vz));
                case CellularDistance.Natural:
                    return (Math.Abs(vx) + Math.Abs(vy) + Math.Abs(vz)) * ((vx * vx) + (vy * vy) + (vz * vz));
                default:
                    return (vx * vx) + (vy * vy) + (vz * vz);
            }
        }

        /// <summary>A scan's first primed coordinate, <c>Wrap32((r - 1) * prime)</c>, wrapping where <paramref name="r"/>
        /// is an extreme's.</summary>
        private static long FirstPrimed(long r, long prime) => Hash.Wrap32(unchecked((r - 1) * prime));

        /// <summary>The 3 x 3 scan.</summary>
        /// <remarks>scalar.py: _cellular2_scan</remarks>
        internal static Nearest2D ScanIn2D(long seed, double x, double y, CellularDistance metric, double jitterMod)
        {
            long xr = Hash.FastRound(x);
            long yr = Hash.FastRound(y);
            double distance0 = 1e10;
            double distance1 = 1e10;
            long closestHash = 0;
            double cellX = 0.0;
            double cellY = 0.0;
            double jitter = 0.43701595 * jitterMod;
            long xPrimed = FirstPrimed(xr, Hash.PrimeX);
            long yPrimedBase = FirstPrimed(yr, Hash.PrimeY);
            for (long dx = -1; dx <= 1; dx++)
            {
                double xi = unchecked(xr + dx);
                long yPrimed = yPrimedBase;
                for (long dy = -1; dy <= 1; dy++)
                {
                    double yi = unchecked(yr + dy);
                    long h = Hash.Hash2(seed, xPrimed, yPrimed);
                    long idx = h & (255 << 1);
                    double rx = Tables.RandVecs2D[idx] * jitter;
                    double ry = Tables.RandVecs2D[idx | 1] * jitter;
                    double newDistance = Distance2D(metric, (xi - x) + rx, (yi - y) + ry);
                    distance1 = Hash.PyMax(Hash.PyMin(distance1, newDistance), distance0);
                    if (newDistance < distance0)
                    {
                        distance0 = newDistance;
                        closestHash = h;
                        cellX = xi + rx;
                        cellY = yi + ry;
                    }
                    yPrimed = Hash.Wrap32(yPrimed + Hash.PrimeY);
                }
                xPrimed = Hash.Wrap32(xPrimed + Hash.PrimeX);
            }
            return new Nearest2D(distance0, distance1, closestHash, cellX, cellY);
        }

        /// <summary>The 3 x 3 x 3 scan.</summary>
        /// <remarks>scalar.py: _cellular3_scan</remarks>
        internal static Nearest3D ScanIn3D(long seed, double x, double y, double z, CellularDistance metric, double jitterMod)
        {
            long xr = Hash.FastRound(x);
            long yr = Hash.FastRound(y);
            long zr = Hash.FastRound(z);
            double distance0 = 1e10;
            double distance1 = 1e10;
            long closestHash = 0;
            double cellX = 0.0;
            double cellY = 0.0;
            double cellZ = 0.0;
            double jitter = 0.39614353 * jitterMod;
            long xPrimed = FirstPrimed(xr, Hash.PrimeX);
            long yPrimedBase = FirstPrimed(yr, Hash.PrimeY);
            long zPrimedBase = FirstPrimed(zr, Hash.PrimeZ);
            for (long dx = -1; dx <= 1; dx++)
            {
                double xi = unchecked(xr + dx);
                long yPrimed = yPrimedBase;
                for (long dy = -1; dy <= 1; dy++)
                {
                    double yi = unchecked(yr + dy);
                    long zPrimed = zPrimedBase;
                    for (long dz = -1; dz <= 1; dz++)
                    {
                        double zi = unchecked(zr + dz);
                        long h = Hash.Hash3(seed, xPrimed, yPrimed, zPrimed);
                        long idx = h & (255 << 2);
                        double rx = Tables.RandVecs3D[idx] * jitter;
                        double ry = Tables.RandVecs3D[idx | 1] * jitter;
                        double rz = Tables.RandVecs3D[idx | 2] * jitter;
                        double newDistance = Distance3D(metric, (xi - x) + rx, (yi - y) + ry, (zi - z) + rz);
                        distance1 = Hash.PyMax(Hash.PyMin(distance1, newDistance), distance0);
                        if (newDistance < distance0)
                        {
                            distance0 = newDistance;
                            closestHash = h;
                            cellX = xi + rx;
                            cellY = yi + ry;
                            cellZ = zi + rz;
                        }
                        zPrimed = Hash.Wrap32(zPrimed + Hash.PrimeZ);
                    }
                    yPrimed = Hash.Wrap32(yPrimed + Hash.PrimeY);
                }
                xPrimed = Hash.Wrap32(xPrimed + Hash.PrimeX);
            }
            return new Nearest3D(distance0, distance1, closestHash, cellX, cellY, cellZ);
        }

        /// <summary><c>_cellular_finish</c>'s first step: under Euclidean, the square root of the first distance for a
        /// return of <c>DISTANCE</c> or more, and of the second too for <c>DISTANCE2</c> or more, compared by the enum's
        /// value, as scalar.py compares them, never by its order.</summary>
        /// <remarks>scalar.py: _cellular_finish</remarks>
        internal static (double D0, double D1) FinishDistances(
            CellularDistance metric, CellularReturn ret, double distance0, double distance1)
        {
            if (metric == CellularDistance.Euclidean && (int)ret >= (int)CellularReturn.Distance)
            {
                distance0 = Math.Sqrt(distance0);
                if ((int)ret >= (int)CellularReturn.Distance2)
                {
                    distance1 = Math.Sqrt(distance1);
                }
            }
            return (distance0, distance1);
        }

        /// <summary>A scan's result by the return type; NoiseLookup and Cave, which have no branch here, give 0.0, as
        /// scalar.py's last line does.</summary>
        /// <remarks>scalar.py: _cellular_finish</remarks>
        internal static double Finish(
            CellularDistance metric, CellularReturn ret, double distance0, double distance1, long closestHash)
        {
            (distance0, distance1) = FinishDistances(metric, ret, distance0, distance1);
            switch (ret)
            {
                case CellularReturn.CellValue:
                    return closestHash * (1.0 / 2147483648.0);
                case CellularReturn.Distance:
                    return distance0 - 1.0;
                case CellularReturn.Distance2:
                    return distance1 - 1.0;
                case CellularReturn.Distance2Add:
                    return ((distance1 + distance0) * 0.5) - 1.0;
                case CellularReturn.Distance2Sub:
                    return distance1 - distance0 - 1.0;
                case CellularReturn.Distance2Mul:
                    return (distance1 * distance0 * 0.5) - 1.0;
                case CellularReturn.Distance2Div:
                    return (distance0 / distance1) - 1.0;
                default:
                    return 0.0;
            }
        }

        /// <remarks>scalar.py: cellular2</remarks>
        internal static double CellularIn2D(
            long seed,
            double x,
            double y,
            CellularDistance metric,
            CellularReturn ret,
            double jitter,
            NoiseType lookupType,
            double lookupFrequency)
        {
            if (ret == CellularReturn.Distance2Cave)
            {
                // FastNoiseSIMD: the lesser of two Distance2Div fields, the second half a cell over and one seed on
                Nearest2D c = ScanIn2D(seed, x, y, metric, jitter);
                double c0 = Finish(metric, CellularReturn.Distance2Div, c.Distance0, c.Distance1, c.ClosestHash);
                c = ScanIn2D(Hash.Wrap32(seed + 1), x + 0.5, y + 0.5, metric, jitter);
                double c1 = Finish(metric, CellularReturn.Distance2Div, c.Distance0, c.Distance1, c.ClosestHash);
                return Hash.PyMin(c0, c1);
            }
            Nearest2D n = ScanIn2D(seed, x, y, metric, jitter);
            if (ret == CellularReturn.NoiseLookup)
            {
                // FastNoiseSIMD: the lookup noise at the nearest cell point, at its own frequency and the same seed
                return LookupIn2D(lookupType, seed, n.CellX * lookupFrequency, n.CellY * lookupFrequency);
            }
            return Finish(metric, ret, n.Distance0, n.Distance1, n.ClosestHash);
        }

        /// <remarks>scalar.py: cellular3</remarks>
        internal static double CellularIn3D(
            long seed,
            double x,
            double y,
            double z,
            CellularDistance metric,
            CellularReturn ret,
            double jitter,
            NoiseType lookupType,
            double lookupFrequency)
        {
            if (ret == CellularReturn.Distance2Cave)
            {
                Nearest3D c = ScanIn3D(seed, x, y, z, metric, jitter);
                double c0 = Finish(metric, CellularReturn.Distance2Div, c.Distance0, c.Distance1, c.ClosestHash);
                c = ScanIn3D(Hash.Wrap32(seed + 1), x + 0.5, y + 0.5, z + 0.5, metric, jitter);
                double c1 = Finish(metric, CellularReturn.Distance2Div, c.Distance0, c.Distance1, c.ClosestHash);
                return Hash.PyMin(c0, c1);
            }
            Nearest3D n = ScanIn3D(seed, x, y, z, metric, jitter);
            if (ret == CellularReturn.NoiseLookup)
            {
                return LookupIn3D(
                    lookupType, seed, n.CellX * lookupFrequency, n.CellY * lookupFrequency, n.CellZ * lookupFrequency);
            }
            return Finish(metric, ret, n.Distance0, n.Distance1, n.ClosestHash);
        }
    }
}
