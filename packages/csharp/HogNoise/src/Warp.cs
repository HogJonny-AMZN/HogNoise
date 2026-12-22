// The domain warp (scalar.py's *domain warp* section): FastNoiseLite's DomainWarp, applied to the raw coordinates
// before the frequency, in its three types and its three fractals. The tables are float32, widened where they meet the
// arithmetic, as scalar.py's _rv2/3 and its mixed float64 * float32 products do; every integer step an extreme
// coordinate can reach is inside unchecked.
namespace HogNoise
{
    /// <summary>The domain warp.</summary>
    internal static class Warp
    {
        /// <remarks>scalar.py: WARP_SINGLE</remarks>
        private const long WarpSingle = 0;

        /// <remarks>scalar.py: WARP_PROGRESSIVE</remarks>
        private const long WarpProgressive = 1;

        /// <summary>A 2D random vector's component, the table value widened before the lerp.</summary>
        /// <remarks>scalar.py: _rv2</remarks>
        private static double RandVecIn2D(long i) => Tables.RandVecs2D[i];

        /// <summary>A 3D random vector's component, widened.</summary>
        /// <remarks>scalar.py: _rv3</remarks>
        private static double RandVecIn3D(long i) => Tables.RandVecs3D[i];

        /// <summary>The value-noise warp: each component of the lattice's random vectors lerped.</summary>
        /// <remarks>scalar.py: _warp_basic_grid2</remarks>
        internal static (double X, double Y) BasicGridIn2D(long seed, double amp, double freq, double x, double y)
        {
            double xf = x * freq;
            double yf = y * freq;
            long x0 = Hash.FastFloor(xf);
            long y0 = Hash.FastFloor(yf);
            double xs = Hash.InterpHermite(xf - x0);
            double ys = Hash.InterpHermite(yf - y0);
            x0 = Hash.Wrap32(unchecked(x0 * Hash.PrimeX));
            y0 = Hash.Wrap32(unchecked(y0 * Hash.PrimeY));
            long x1 = Hash.Wrap32(x0 + Hash.PrimeX);
            long y1 = Hash.Wrap32(y0 + Hash.PrimeY);

            long h0 = Hash.Hash2(seed, x0, y0) & (255 << 1);
            long h1 = Hash.Hash2(seed, x1, y0) & (255 << 1);
            double lx0x = Hash.Lerp(RandVecIn2D(h0), RandVecIn2D(h1), xs);
            double ly0x = Hash.Lerp(RandVecIn2D(h0 | 1), RandVecIn2D(h1 | 1), xs);
            h0 = Hash.Hash2(seed, x0, y1) & (255 << 1);
            h1 = Hash.Hash2(seed, x1, y1) & (255 << 1);
            double lx1x = Hash.Lerp(RandVecIn2D(h0), RandVecIn2D(h1), xs);
            double ly1x = Hash.Lerp(RandVecIn2D(h0 | 1), RandVecIn2D(h1 | 1), xs);
            return (Hash.Lerp(lx0x, lx1x, ys) * amp, Hash.Lerp(ly0x, ly1x, ys) * amp);
        }

        /// <summary>One z plane of <c>_warp_basic_grid3</c>: its four lerps along x, then along y.</summary>
        private static (double X, double Y, double Z) BasicGridPlane(
            long seed, long x0, long x1, long y0, long y1, long z, double xs, double ys)
        {
            long h0 = Hash.Hash3(seed, x0, y0, z) & (255 << 2);
            long h1 = Hash.Hash3(seed, x1, y0, z) & (255 << 2);
            double lx0x = Hash.Lerp(RandVecIn3D(h0), RandVecIn3D(h1), xs);
            double ly0x = Hash.Lerp(RandVecIn3D(h0 | 1), RandVecIn3D(h1 | 1), xs);
            double lz0x = Hash.Lerp(RandVecIn3D(h0 | 2), RandVecIn3D(h1 | 2), xs);
            h0 = Hash.Hash3(seed, x0, y1, z) & (255 << 2);
            h1 = Hash.Hash3(seed, x1, y1, z) & (255 << 2);
            double lx1x = Hash.Lerp(RandVecIn3D(h0), RandVecIn3D(h1), xs);
            double ly1x = Hash.Lerp(RandVecIn3D(h0 | 1), RandVecIn3D(h1 | 1), xs);
            double lz1x = Hash.Lerp(RandVecIn3D(h0 | 2), RandVecIn3D(h1 | 2), xs);
            return (Hash.Lerp(lx0x, lx1x, ys), Hash.Lerp(ly0x, ly1x, ys), Hash.Lerp(lz0x, lz1x, ys));
        }

        /// <summary>The 3D value-noise warp.</summary>
        /// <remarks>scalar.py: _warp_basic_grid3</remarks>
        internal static (double X, double Y, double Z) BasicGridIn3D(
            long seed, double amp, double freq, double x, double y, double z)
        {
            double xf = x * freq;
            double yf = y * freq;
            double zf = z * freq;
            long x0 = Hash.FastFloor(xf);
            long y0 = Hash.FastFloor(yf);
            long z0 = Hash.FastFloor(zf);
            double xs = Hash.InterpHermite(xf - x0);
            double ys = Hash.InterpHermite(yf - y0);
            double zs = Hash.InterpHermite(zf - z0);
            x0 = Hash.Wrap32(unchecked(x0 * Hash.PrimeX));
            y0 = Hash.Wrap32(unchecked(y0 * Hash.PrimeY));
            z0 = Hash.Wrap32(unchecked(z0 * Hash.PrimeZ));
            long x1 = Hash.Wrap32(x0 + Hash.PrimeX);
            long y1 = Hash.Wrap32(y0 + Hash.PrimeY);
            long z1 = Hash.Wrap32(z0 + Hash.PrimeZ);
            (double lx0y, double ly0y, double lz0y) = BasicGridPlane(seed, x0, x1, y0, y1, z0, xs, ys);
            (double lx1y, double ly1y, double lz1y) = BasicGridPlane(seed, x0, x1, y0, y1, z1, xs, ys);
            return (Hash.Lerp(lx0y, lx1y, zs) * amp, Hash.Lerp(ly0y, ly1y, zs) * amp, Hash.Lerp(lz0y, lz1y, zs) * amp);
        }

        /// <summary>The Reduced warp's vector: a 2D random vector, the table's float32 values widened.</summary>
        /// <remarks>scalar.py: _grad_out2</remarks>
        internal static (double X, double Y) GradOutIn2D(long seed, long xp, long yp)
        {
            long h = Hash.Hash2(seed, xp, yp) & (255 << 1);
            return (Tables.RandVecs2D[h], Tables.RandVecs2D[h | 1]);
        }

        /// <summary>The Reduced warp's 3D vector.</summary>
        /// <remarks>scalar.py: _grad_out3</remarks>
        internal static (double X, double Y, double Z) GradOutIn3D(long seed, long xp, long yp, long zp)
        {
            long h = Hash.Hash3(seed, xp, yp, zp) & (255 << 2);
            return (Tables.RandVecs3D[h], Tables.RandVecs3D[h | 1], Tables.RandVecs3D[h | 2]);
        }

        /// <summary>The full warp's vector: a gradient's dot product with the offset, times a random vector.</summary>
        /// <remarks>scalar.py: _grad_dual2</remarks>
        internal static (double X, double Y) GradDualIn2D(long seed, long xp, long yp, double xd, double yd)
        {
            long h = Hash.Hash2(seed, xp, yp);
            long i1 = h & (127 << 1);
            long i2 = (h >> 7) & (255 << 1);
            double v = (xd * Tables.Gradients2D[i1]) + (yd * Tables.Gradients2D[i1 | 1]);
            return (v * Tables.RandVecs2D[i2], v * Tables.RandVecs2D[i2 | 1]);
        }

        /// <summary>The full warp's 3D vector.</summary>
        /// <remarks>scalar.py: _grad_dual3</remarks>
        internal static (double X, double Y, double Z) GradDualIn3D(
            long seed, long xp, long yp, long zp, double xd, double yd, double zd)
        {
            long h = Hash.Hash3(seed, xp, yp, zp);
            long i1 = h & (63 << 2);
            long i2 = (h >> 6) & (255 << 2);
            double v = (xd * Tables.Gradients3D[i1]) + (yd * Tables.Gradients3D[i1 | 1]) + (zd * Tables.Gradients3D[i1 | 2]);
            return (v * Tables.RandVecs3D[i2], v * Tables.RandVecs3D[i2 | 1], v * Tables.RandVecs3D[i2 | 2]);
        }

        /// <summary>A corner's vector: <see cref="GradOutIn2D"/> for the Reduced warp, else <see cref="GradDualIn2D"/>.</summary>
        private static (double X, double Y) GradIn2D(bool gradOnly, long seed, long ip, long jp, double xd, double yd) =>
            gradOnly ? GradOutIn2D(seed, ip, jp) : GradDualIn2D(seed, ip, jp, xd, yd);

        /// <summary>A corner's 3D vector, as <see cref="GradIn2D"/>.</summary>
        private static (double X, double Y, double Z) GradIn3D(
            bool gradOnly, long seed, long ip, long jp, long kp, double xd, double yd, double zd) =>
            gradOnly ? GradOutIn3D(seed, ip, jp, kp) : GradDualIn3D(seed, ip, jp, kp, xd, yd, zd);

        /// <summary>The OpenSimplex2 gradient warp: <paramref name="x"/>, <paramref name="y"/> skewed already;
        /// <paramref name="gradOnly"/> is the Reduced variant.</summary>
        /// <remarks>scalar.py: _warp_simplex_grad2</remarks>
        internal static (double X, double Y) SimplexGradIn2D(
            long seed, double amp, double freq, double x, double y, bool gradOnly)
        {
            x *= freq;
            y *= freq;
            long i = Hash.FastFloor(x);
            long j = Hash.FastFloor(y);
            double xi = x - i;
            double yi = y - j;
            double t = (xi + yi) * Hash.G2;
            double x0 = xi - t;
            double y0 = yi - t;
            i = Hash.Wrap32(unchecked(i * Hash.PrimeX));
            j = Hash.Wrap32(unchecked(j * Hash.PrimeY));

            double vx = 0.0;
            double vy = 0.0;
            double xo;
            double yo;
            double a = 0.5 - (x0 * x0) - (y0 * y0);
            if (a > 0.0)
            {
                double aaaa = a * a * (a * a);
                (xo, yo) = GradIn2D(gradOnly, seed, i, j, x0, y0);
                vx += aaaa * xo;
                vy += aaaa * yo;
            }

            double c = (2.0 * (1.0 - (2.0 * Hash.G2)) * ((1.0 / Hash.G2) - 2.0) * t)
                + ((-2.0 * (1.0 - (2.0 * Hash.G2)) * (1.0 - (2.0 * Hash.G2))) + a);
            if (c > 0.0)
            {
                double x2 = x0 + ((2.0 * Hash.G2) - 1.0);
                double y2 = y0 + ((2.0 * Hash.G2) - 1.0);
                double cccc = c * c * (c * c);
                (xo, yo) = GradIn2D(gradOnly, seed, Hash.Wrap32(i + Hash.PrimeX), Hash.Wrap32(j + Hash.PrimeY), x2, y2);
                vx += cccc * xo;
                vy += cccc * yo;
            }

            double x1;
            double y1;
            long ip;
            long jp;
            if (y0 > x0)
            {
                x1 = x0 + Hash.G2;
                y1 = y0 + (Hash.G2 - 1.0);
                ip = i;
                jp = Hash.Wrap32(j + Hash.PrimeY);
            }
            else
            {
                x1 = x0 + (Hash.G2 - 1.0);
                y1 = y0 + Hash.G2;
                ip = Hash.Wrap32(i + Hash.PrimeX);
                jp = j;
            }
            double b = 0.5 - (x1 * x1) - (y1 * y1);
            if (b > 0.0)
            {
                double bbbb = b * b * (b * b);
                (xo, yo) = GradIn2D(gradOnly, seed, ip, jp, x1, y1);
                vx += bbbb * xo;
                vy += bbbb * yo;
            }

            return (vx * amp, vy * amp);
        }

        /// <summary>The 3D OpenSimplex2 gradient warp: the point rotated already. <c>int()</c> truncates toward zero,
        /// as an unchecked <c>(long)</c> does.</summary>
        /// <remarks>scalar.py: _warp_simplex_grad3</remarks>
        internal static (double X, double Y, double Z) SimplexGradIn3D(
            long seed, double amp, double freq, double x, double y, double z, bool gradOnly)
        {
            x *= freq;
            y *= freq;
            z *= freq;
            long i = Hash.FastRound(x);
            long j = Hash.FastRound(y);
            long k = Hash.FastRound(z);
            double x0 = x - i;
            double y0 = y - j;
            double z0 = z - k;

            long xNSign = unchecked((long)(-x0 - 1.0)) | 1;
            long yNSign = unchecked((long)(-y0 - 1.0)) | 1;
            long zNSign = unchecked((long)(-z0 - 1.0)) | 1;

            double ax0 = xNSign * -x0;
            double ay0 = yNSign * -y0;
            double az0 = zNSign * -z0;

            i = Hash.Wrap32(unchecked(i * Hash.PrimeX));
            j = Hash.Wrap32(unchecked(j * Hash.PrimeY));
            k = Hash.Wrap32(unchecked(k * Hash.PrimeZ));

            double vx = 0.0;
            double vy = 0.0;
            double vz = 0.0;
            double xo;
            double yo;
            double zo;
            double a = (0.6 - (x0 * x0)) - ((y0 * y0) + (z0 * z0));
            for (int step = 0; step < 2; step++)
            {
                if (a > 0.0)
                {
                    double aaaa = a * a * (a * a);
                    (xo, yo, zo) = GradIn3D(gradOnly, seed, i, j, k, x0, y0, z0);
                    vx += aaaa * xo;
                    vy += aaaa * yo;
                    vz += aaaa * zo;
                }

                double b = a + 1.0;
                long i1 = i;
                long j1 = j;
                long k1 = k;
                double x1 = x0;
                double y1 = y0;
                double z1 = z0;
                if (ax0 >= ay0 && ax0 >= az0)
                {
                    x1 += xNSign;
                    b -= xNSign * 2.0 * x1;
                    i1 = Hash.Wrap32(unchecked(i1 - (xNSign * Hash.PrimeX)));
                }
                else if (ay0 > ax0 && ay0 >= az0)
                {
                    y1 += yNSign;
                    b -= yNSign * 2.0 * y1;
                    j1 = Hash.Wrap32(unchecked(j1 - (yNSign * Hash.PrimeY)));
                }
                else
                {
                    z1 += zNSign;
                    b -= zNSign * 2.0 * z1;
                    k1 = Hash.Wrap32(unchecked(k1 - (zNSign * Hash.PrimeZ)));
                }

                if (b > 0.0)
                {
                    double bbbb = b * b * (b * b);
                    (xo, yo, zo) = GradIn3D(gradOnly, seed, i1, j1, k1, x1, y1, z1);
                    vx += bbbb * xo;
                    vy += bbbb * yo;
                    vz += bbbb * zo;
                }

                if (step == 1)
                {
                    break;
                }

                ax0 = 0.5 - ax0;
                ay0 = 0.5 - ay0;
                az0 = 0.5 - az0;
                x0 = xNSign * ax0;
                y0 = yNSign * ay0;
                z0 = zNSign * az0;
                a += (0.75 - ax0) - (ay0 + az0);
                i = Hash.Wrap32(i + ((xNSign >> 1) & Hash.PrimeX));
                j = Hash.Wrap32(j + ((yNSign >> 1) & Hash.PrimeY));
                k = Hash.Wrap32(k + ((zNSign >> 1) & Hash.PrimeZ));
                xNSign = unchecked(-xNSign);
                yNSign = unchecked(-yNSign);
                zNSign = unchecked(-zNSign);
                seed = Hash.Wrap32(seed + 1293373);
            }

            return (vx * amp, vy * amp, vz * amp);
        }

        /// <summary>One octave's displacement: BasicGrid for <c>BasicGrid</c>, and for <c>None</c>, which
        /// <see cref="In2D"/> never passes.</summary>
        /// <remarks>scalar.py: _do_warp2</remarks>
        internal static (double X, double Y) DoWarpIn2D(
            DomainWarpType warpType, long seed, double amp, double freq, double x, double y)
        {
            switch (warpType)
            {
                case DomainWarpType.OpenSimplex2:
                    return SimplexGradIn2D(seed, amp * 38.283687591552734375, freq, x, y, false);
                case DomainWarpType.OpenSimplex2Reduced:
                    return SimplexGradIn2D(seed, amp * 16.0, freq, x, y, true);
                default:
                    return BasicGridIn2D(seed, amp, freq, x, y);
            }
        }

        /// <summary>One octave's displacement, as <see cref="DoWarpIn2D"/>.</summary>
        /// <remarks>scalar.py: _do_warp3</remarks>
        internal static (double X, double Y, double Z) DoWarpIn3D(
            DomainWarpType warpType, long seed, double amp, double freq, double x, double y, double z)
        {
            switch (warpType)
            {
                case DomainWarpType.OpenSimplex2:
                    return SimplexGradIn3D(seed, amp * 32.69428253173828125, freq, x, y, z, false);
                case DomainWarpType.OpenSimplex2Reduced:
                    return SimplexGradIn3D(seed, amp * 7.71604938271605, freq, x, y, z, true);
                default:
                    return BasicGridIn3D(seed, amp, freq, x, y, z);
            }
        }

        /// <summary>The OpenSimplex2 warps' skew; the identity for BasicGrid.</summary>
        /// <remarks>scalar.py: _warp_transform2</remarks>
        internal static (double X, double Y) TransformIn2D(DomainWarpType warpType, double x, double y)
        {
            if (warpType == DomainWarpType.OpenSimplex2 || warpType == DomainWarpType.OpenSimplex2Reduced)
            {
                double t = (x + y) * Hash.F2;
                return (x + t, y + t);
            }
            return (x, y);
        }

        /// <summary>The raw point <paramref name="x"/>, <paramref name="y"/>, warped. <c>None</c> returns it unchanged,
        /// not BasicGrid's fallback; a single warp takes the first octave's seed, amplitude and frequency; progressive
        /// re-transforms the running warped point each octave; independent transforms the original once.</summary>
        /// <remarks>scalar.py: warp2</remarks>
        internal static (double X, double Y) In2D(in Kernel k, long seed, double x, double y)
        {
            if (k.WarpType == DomainWarpType.None)
            {
                return (x, y);
            }
            double xs;
            double ys;
            double dx;
            double dy;
            if (k.WarpFractal == WarpSingle)
            {
                (xs, ys) = TransformIn2D(k.WarpType, x, y);
                (dx, dy) = DoWarpIn2D(k.WarpType, seed, k.WarpAmp, k.Frequency, xs, ys);
                return (x + dx, y + dy);
            }
            double amp = k.WarpAmp;
            double freq = k.Frequency;
            if (k.WarpFractal == WarpProgressive)
            {
                for (long octave = 0; octave < k.Octaves; octave++)
                {
                    (xs, ys) = TransformIn2D(k.WarpType, x, y);
                    (dx, dy) = DoWarpIn2D(k.WarpType, seed, amp, freq, xs, ys);
                    x += dx;
                    y += dy;
                    seed = Hash.Wrap32(seed + 1);
                    amp *= k.Gain;
                    freq *= k.Lacunarity;
                }
                return (x, y);
            }
            (xs, ys) = TransformIn2D(k.WarpType, x, y);
            for (long octave = 0; octave < k.Octaves; octave++)
            {
                (dx, dy) = DoWarpIn2D(k.WarpType, seed, amp, freq, xs, ys);
                x += dx;
                y += dy;
                seed = Hash.Wrap32(seed + 1);
                amp *= k.Gain;
                freq *= k.Lacunarity;
            }
            return (x, y);
        }

        /// <summary>The raw point warped, with the warp's own 3D transform, as <see cref="In2D"/>.</summary>
        /// <remarks>scalar.py: warp3</remarks>
        internal static (double X, double Y, double Z) In3D(in Kernel k, long seed, double x, double y, double z)
        {
            if (k.WarpType == DomainWarpType.None)
            {
                return (x, y, z);
            }
            double xs;
            double ys;
            double zs;
            double dx;
            double dy;
            double dz;
            if (k.WarpFractal == WarpSingle)
            {
                (xs, ys, zs) = Transforms.Apply3D(k.WarpTransform, x, y, z);
                (dx, dy, dz) = DoWarpIn3D(k.WarpType, seed, k.WarpAmp, k.Frequency, xs, ys, zs);
                return (x + dx, y + dy, z + dz);
            }
            double amp = k.WarpAmp;
            double freq = k.Frequency;
            if (k.WarpFractal == WarpProgressive)
            {
                for (long octave = 0; octave < k.Octaves; octave++)
                {
                    (xs, ys, zs) = Transforms.Apply3D(k.WarpTransform, x, y, z);
                    (dx, dy, dz) = DoWarpIn3D(k.WarpType, seed, amp, freq, xs, ys, zs);
                    x += dx;
                    y += dy;
                    z += dz;
                    seed = Hash.Wrap32(seed + 1);
                    amp *= k.Gain;
                    freq *= k.Lacunarity;
                }
                return (x, y, z);
            }
            (xs, ys, zs) = Transforms.Apply3D(k.WarpTransform, x, y, z);
            for (long octave = 0; octave < k.Octaves; octave++)
            {
                (dx, dy, dz) = DoWarpIn3D(k.WarpType, seed, amp, freq, xs, ys, zs);
                x += dx;
                y += dy;
                z += dz;
                seed = Hash.Wrap32(seed + 1);
                amp *= k.Gain;
                freq *= k.Lacunarity;
            }
            return (x, y, z);
        }
    }
}
