// The reference's 32-bit integer emulation, hashes and interpolation helpers (scalar.py's first section).
//
// Integers are long and reduced with Wrap32 at the places scalar.py reduces them; every step that may wrap, and every
// (long) of a double that may be out of range, is written inside unchecked, since Debug builds check overflow; >> on
// long is arithmetic, as numba's is on int64. Floats are double, in scalar.py's order of operations, with no fused
// multiply-add; a table value is a float widened where it is read.
namespace HogNoise
{
    /// <summary>The 32-bit integer emulation and the helpers every noise uses.</summary>
    internal static class Hash
    {
        internal const long PrimeX = 501125321;
        internal const long PrimeY = 1136930381;
        internal const long PrimeZ = 1720413743;
        internal const long HashMul = 0x27D4EB2D;
        internal const double Sqrt3 = 1.7320508075688772935274463415059;
        internal const double F2 = 0.5 * (Sqrt3 - 1.0);
        internal const double G2 = (3.0 - Sqrt3) / 6.0;
        internal const double R3 = 2.0 / 3.0;

        /// <summary>Reduce a <c>long</c> to the <c>int</c> the reference would hold, two's complement.</summary>
        /// <remarks>scalar.py: _wrap32</remarks>
        internal static long Wrap32(long v) => unchecked((int)v);

        /// <remarks>scalar.py: _hash2</remarks>
        internal static long Hash2(long seed, long xp, long yp) => Wrap32(unchecked(Wrap32(seed ^ xp ^ yp) * HashMul));

        /// <remarks>scalar.py: _hash3</remarks>
        internal static long Hash3(long seed, long xp, long yp, long zp) =>
            Wrap32(unchecked(Wrap32(seed ^ xp ^ yp ^ zp) * HashMul));

        /// <remarks>scalar.py: _val_coord2</remarks>
        internal static double ValCoord2(long seed, long xp, long yp) => ValFromHash(Hash2(seed, xp, yp));

        /// <remarks>scalar.py: _val_coord3</remarks>
        internal static double ValCoord3(long seed, long xp, long yp, long zp) => ValFromHash(Hash3(seed, xp, yp, zp));

        /// <summary><c>_val_coord2</c>'s and <c>_val_coord3</c>'s shared tail.</summary>
        private static double ValFromHash(long h)
        {
            h = Wrap32(unchecked(h * h));
            h = Wrap32(h ^ Wrap32(unchecked(h << 19)));
            return h * (1.0 / 2147483648.0);
        }

        /// <remarks>scalar.py: _grad_coord2</remarks>
        internal static double GradCoord2(long seed, long xp, long yp, double xd, double yd)
        {
            long h = Hash2(seed, xp, yp);
            h ^= h >> 15;
            h &= 127 << 1;
            return (xd * Tables.Gradients2D[h]) + (yd * Tables.Gradients2D[h | 1]);
        }

        /// <remarks>scalar.py: _grad_coord3</remarks>
        internal static double GradCoord3(long seed, long xp, long yp, long zp, double xd, double yd, double zd)
        {
            long h = Hash3(seed, xp, yp, zp);
            h ^= h >> 15;
            h &= 63 << 2;
            return (xd * Tables.Gradients3D[h]) + (yd * Tables.Gradients3D[h | 1]) + (zd * Tables.Gradients3D[h | 2]);
        }

        /// <summary>The reference's floor, kept for parity: <c>(long)f - 1</c> for any negative <c>f</c>, integral or
        /// not.</summary>
        /// <remarks>scalar.py: _fast_floor</remarks>
        internal static long FastFloor(double f)
        {
            long i = unchecked((long)f);
            if (f < 0)
            {
                i = unchecked(i - 1);
            }
            return i;
        }

        /// <remarks>scalar.py: _fast_round</remarks>
        internal static long FastRound(double f) => f >= 0 ? unchecked((long)(f + 0.5)) : unchecked((long)(f - 0.5));

        /// <remarks>scalar.py: _lerp</remarks>
        internal static double Lerp(double a, double b, double t) => a + (t * (b - a));

        /// <remarks>scalar.py: _interp_hermite</remarks>
        internal static double InterpHermite(double t) => t * t * (3.0 - (2.0 * t));

        /// <remarks>scalar.py: _interp_quintic</remarks>
        internal static double InterpQuintic(double t) => t * t * t * ((t * ((t * 6.0) - 15.0)) + 10.0);

        /// <remarks>scalar.py: _cubic_lerp</remarks>
        internal static double CubicLerp(double a, double b, double c, double d, double t)
        {
            double p = (d - c) - (a - b);
            return (t * t * t * p) + (t * t * ((a - b) - p)) + (t * (c - a)) + b;
        }

        /// <remarks>scalar.py: _ping_pong</remarks>
        internal static double PingPong(double t)
        {
            t -= unchecked((long)(t * 0.5) * 2);
            return t < 1.0 ? t : 2.0 - t;
        }

        /// <summary>Python's <c>min(a, b)</c>: <paramref name="b"/> only when it is less, so a NaN first is kept.</summary>
        internal static double PyMin(double a, double b) => b < a ? b : a;

        /// <summary>Python's <c>max(a, b)</c>: <paramref name="b"/> only when it is greater, so a NaN first is kept.</summary>
        internal static double PyMax(double a, double b) => b > a ? b : a;
    }
}
