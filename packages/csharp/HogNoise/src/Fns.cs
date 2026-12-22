// FastNoiseSIMD's hash and the noises that are its and not FastNoiseLite's (scalar.py's *white noise* and *classic
// simplex* sections): white noise, and the hashes classic Simplex and the perturbs share. The hashes are long
// arithmetic reduced by Wrap32 at the places scalar.py reduces, inside unchecked, as Hash.cs's are.
using System;

namespace HogNoise
{
    /// <summary>FastNoiseSIMD's hashes, white noise and classic Simplex.</summary>
    internal static class Fns
    {
        internal const long FnsPrimeX = 1619;
        internal const long FnsPrimeY = 31337;
        internal const long FnsPrimeZ = 6971;
        internal const long FnsHashMul = 60493;
        internal const double FnsHashToFloat = 1.0 / 2147483648.0;

        /// <summary>The mixed hash <c>_fns_val_coord</c>, <c>_fns_hash</c> and <c>_fns_grad_vec</c> share:
        /// <c>h = seed ^ xp ^ yp ^ zp</c>, then <c>h * h * MUL * h</c>, wrapped after each product.</summary>
        private static long Mixed(long seed, long xp, long yp, long zp)
        {
            long h = Hash.Wrap32(seed ^ xp ^ yp ^ zp);
            return Hash.Wrap32(unchecked(Hash.Wrap32(unchecked(Hash.Wrap32(unchecked(h * h)) * FnsHashMul)) * h));
        }

        /// <remarks>scalar.py: _fns_val_coord</remarks>
        internal static double FnsValCoord(long seed, long xp, long yp, long zp) => Mixed(seed, xp, yp, zp) * FnsHashToFloat;

        /// <summary><paramref name="v"/>'s bits as float32, read as an int, mixed as <c>b ^ (b &gt;&gt; 16)</c>, an
        /// arithmetic shift.</summary>
        /// <remarks>scalar.py: _fns_bits</remarks>
        internal static long FnsBits(double v)
        {
            long b = BitConverter.SingleToInt32Bits((float)v);
            return b ^ (b >> 16);
        }

        /// <summary>The perturb's random vector at a lattice point: FastNoiseSIMD's <c>HashHB</c>, with no shift-xor,
        /// ten bits per axis, each centred on zero (±511.5).</summary>
        /// <remarks>scalar.py: _fns_grad_vec</remarks>
        internal static (double X, double Y, double Z) FnsGradVec(long seed, long xp, long yp, long zp)
        {
            long h = Hash.Wrap32(seed ^ xp ^ yp ^ zp);
            h = Hash.Wrap32(unchecked(Hash.Wrap32(unchecked(Hash.Wrap32(unchecked(h * h)) * FnsHashMul)) * h));
            return ((h & 1023) - 511.5, ((h >> 10) & 1023) - 511.5, ((h >> 20) & 1023) - 511.5);
        }

        /// <remarks>scalar.py: _fns_hash</remarks>
        internal static long FnsHash(long seed, long xp, long yp, long zp)
        {
            long h = Mixed(seed, xp, yp, zp);
            return (h >> 13) ^ h;
        }

        internal const double FnsF3 = 1.0 / 3.0;
        internal const double FnsG3 = 1.0 / 6.0;
        internal const double FnsG33 = (3.0 / 6.0) - 1.0;

        /// <summary>One of twelve edge vectors, by the hash, dotted with the offset.</summary>
        /// <remarks>scalar.py: _fns_grad_coord</remarks>
        internal static double FnsGradCoord(long seed, long xp, long yp, long zp, double x, double y, double z)
        {
            long h = FnsHash(seed, xp, yp, zp);
            long a = h & 13;
            double u = a < 8 ? x : y;
            double v = a < 2 ? y : (a == 12 ? x : z);
            if ((h & 1) != 0)
            {
                u = -u;
            }
            if ((h & 2) != 0)
            {
                v = -v;
            }
            return u + v;
        }

        /// <summary><c>x - 1.0</c> when <paramref name="step"/>, else <paramref name="x"/>.</summary>
        private static double LessOne(double x, bool step) => step ? x - 1.0 : x;

        /// <summary><c>Wrap32(i + prime)</c> when <paramref name="step"/>, else <paramref name="i"/>.</summary>
        private static long PlusPrime(long i, long prime, bool step) => step ? Hash.Wrap32(i + prime) : i;

        /// <summary>One corner's term, added to <paramref name="total"/> when its <c>t</c> is not negative.</summary>
        private static double Corner(double total, long seed, long i, long j, long k, double x, double y, double z)
        {
            double t = ((0.6 - (x * x)) - (y * y)) - (z * z);
            if (t >= 0.0)
            {
                t *= t;
                total += t * t * FnsGradCoord(seed, i, j, k, x, y, z);
            }
            return total;
        }

        /// <summary>FastNoiseSIMD's <c>SimplexSingle</c>: <c>int()</c> of numpy's floor is an unchecked
        /// <c>(long)</c>, and its product with a prime wraps.</summary>
        /// <remarks>scalar.py: simplex_classic3</remarks>
        internal static double SimplexClassicIn3D(long seed, double x, double y, double z)
        {
            double f = FnsF3 * ((x + y) + z);
            double xf = Math.Floor(x + f);
            double yf = Math.Floor(y + f);
            double zf = Math.Floor(z + f);
            long i = Hash.Wrap32(unchecked((long)xf * FnsPrimeX));
            long j = Hash.Wrap32(unchecked((long)yf * FnsPrimeY));
            long k = Hash.Wrap32(unchecked((long)zf * FnsPrimeZ));
            double g = FnsG3 * ((xf + yf) + zf);
            double x0 = x - (xf - g);
            double y0 = y - (yf - g);
            double z0 = z - (zf - g);

            bool xGeY = x0 >= y0;
            bool yGeZ = y0 >= z0;
            bool xGeZ = x0 >= z0;
            bool i1 = xGeY && xGeZ;
            bool j1 = !xGeY && yGeZ;
            bool k1 = !xGeZ && !yGeZ;
            bool i2 = xGeY || xGeZ;
            bool j2 = !xGeY || yGeZ;
            bool k2 = !(xGeZ && yGeZ);

            double x1 = LessOne(x0, i1) + FnsG3;
            double y1 = LessOne(y0, j1) + FnsG3;
            double z1 = LessOne(z0, k1) + FnsG3;
            double x2 = LessOne(x0, i2) + FnsF3;
            double y2 = LessOne(y0, j2) + FnsF3;
            double z2 = LessOne(z0, k2) + FnsF3;
            double x3 = x0 + FnsG33;
            double y3 = y0 + FnsG33;
            double z3 = z0 + FnsG33;

            // Summed in scalar.py's order: the far corner first, the origin's last
            double total = 0.0;
            total = Corner(
                total, seed, Hash.Wrap32(i + FnsPrimeX), Hash.Wrap32(j + FnsPrimeY), Hash.Wrap32(k + FnsPrimeZ), x3, y3, z3);
            total = Corner(
                total, seed, PlusPrime(i, FnsPrimeX, i2), PlusPrime(j, FnsPrimeY, j2), PlusPrime(k, FnsPrimeZ, k2), x2, y2, z2);
            total = Corner(
                total, seed, PlusPrime(i, FnsPrimeX, i1), PlusPrime(j, FnsPrimeY, j1), PlusPrime(k, FnsPrimeZ, k1), x1, y1, z1);
            total = Corner(total, seed, i, j, k, x0, y0, z0);
            return 32.0 * total;
        }

        /// <summary>The 3D classic Simplex at z = 0: the retired library was 3D only.</summary>
        /// <remarks>scalar.py: simplex_classic2</remarks>
        internal static double SimplexClassicIn2D(long seed, double x, double y) => SimplexClassicIn3D(seed, x, y, 0.0);

        /// <summary>White noise: <paramref name="x"/>, <paramref name="y"/> and <paramref name="z"/> frequency-scaled;
        /// their float32 bits are hashed.</summary>
        /// <remarks>scalar.py: white_noise3</remarks>
        internal static double WhiteNoiseIn3D(long seed, double x, double y, double z) =>
            FnsValCoord(
                seed,
                Hash.Wrap32(unchecked(FnsBits(x) * FnsPrimeX)),
                Hash.Wrap32(unchecked(FnsBits(y) * FnsPrimeY)),
                Hash.Wrap32(unchecked(FnsBits(z) * FnsPrimeZ)));

        /// <summary>The 3D white noise at z = 0, whose mixed bits are 0.</summary>
        /// <remarks>scalar.py: white_noise2</remarks>
        internal static double WhiteNoiseIn2D(long seed, double x, double y) =>
            FnsValCoord(seed, Hash.Wrap32(unchecked(FnsBits(x) * FnsPrimeX)), Hash.Wrap32(unchecked(FnsBits(y) * FnsPrimeY)), 0);
    }
}
