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

        /// <remarks>scalar.py: _fns_hash</remarks>
        internal static long FnsHash(long seed, long xp, long yp, long zp)
        {
            long h = Mixed(seed, xp, yp, zp);
            return (h >> 13) ^ h;
        }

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
