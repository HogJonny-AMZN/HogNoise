// The simplex-family noises: OpenSimplex2 and OpenSimplex2S, 2D and 3D (scalar.py's simplex2, simplex2s,
// opensimplex2_3 and opensimplex2s_3). Each takes its point already skewed or rotated by Transforms. An extreme
// coordinate makes its lattice integers huge, so each (long) of a double and each product of one is unchecked.
namespace HogNoise
{
    internal static partial class Noise
    {
        private const double G2 = Hash.G2;
        private const long PrimeX = Hash.PrimeX;
        private const long PrimeY = Hash.PrimeY;
        private const long PrimeZ = Hash.PrimeZ;

        /// <remarks>scalar.py: simplex2</remarks>
        internal static double OpenSimplex2In2D(long seed, double x, double y)
        {
            long i = Hash.FastFloor(x);
            long j = Hash.FastFloor(y);
            double xi = x - i;
            double yi = y - j;
            double t = (xi + yi) * G2;
            double x0 = xi - t;
            double y0 = yi - t;
            i = Hash.Wrap32(unchecked(i * PrimeX));
            j = Hash.Wrap32(unchecked(j * PrimeY));

            double n0;
            double a = 0.5 - (x0 * x0) - (y0 * y0);
            if (a <= 0.0)
            {
                n0 = 0.0;
            }
            else
            {
                n0 = (a * a) * (a * a) * Hash.GradCoord2(seed, i, j, x0, y0);
            }

            double n2;
            double c = ((2.0 * (1.0 - (2.0 * G2)) * ((1.0 / G2) - 2.0)) * t)
                + ((-2.0 * (1.0 - (2.0 * G2)) * (1.0 - (2.0 * G2))) + a);
            if (c <= 0.0)
            {
                n2 = 0.0;
            }
            else
            {
                double x2 = x0 + ((2.0 * G2) - 1.0);
                double y2 = y0 + ((2.0 * G2) - 1.0);
                n2 = (c * c) * (c * c) * Hash.GradCoord2(seed, Hash.Wrap32(i + PrimeX), Hash.Wrap32(j + PrimeY), x2, y2);
            }

            double n1;
            if (y0 > x0)
            {
                double x1 = x0 + G2;
                double y1 = y0 + (G2 - 1.0);
                double b = 0.5 - (x1 * x1) - (y1 * y1);
                n1 = b <= 0.0 ? 0.0 : (b * b) * (b * b) * Hash.GradCoord2(seed, i, Hash.Wrap32(j + PrimeY), x1, y1);
            }
            else
            {
                double x1 = x0 + (G2 - 1.0);
                double y1 = y0 + G2;
                double b = 0.5 - (x1 * x1) - (y1 * y1);
                n1 = b <= 0.0 ? 0.0 : (b * b) * (b * b) * Hash.GradCoord2(seed, Hash.Wrap32(i + PrimeX), j, x1, y1);
            }

            return (n0 + n1 + n2) * 99.83685446303647;
        }

        /// <remarks>scalar.py: simplex2s</remarks>
        internal static double OpenSimplex2SIn2D(long seed, double x, double y)
        {
            long i = Hash.FastFloor(x);
            long j = Hash.FastFloor(y);
            double xi = x - i;
            double yi = y - j;

            i = Hash.Wrap32(unchecked(i * PrimeX));
            j = Hash.Wrap32(unchecked(j * PrimeY));
            long i1 = Hash.Wrap32(i + PrimeX);
            long j1 = Hash.Wrap32(j + PrimeY);

            double t = (xi + yi) * G2;
            double x0 = xi - t;
            double y0 = yi - t;

            double a0 = (2.0 / 3.0) - (x0 * x0) - (y0 * y0);
            double value = (a0 * a0) * (a0 * a0) * Hash.GradCoord2(seed, i, j, x0, y0);

            double a1 = ((2.0 * (1.0 - (2.0 * G2)) * ((1.0 / G2) - 2.0)) * t)
                + ((-2.0 * (1.0 - (2.0 * G2)) * (1.0 - (2.0 * G2))) + a0);
            double x1 = x0 - (1.0 - (2.0 * G2));
            double y1 = y0 - (1.0 - (2.0 * G2));
            value += (a1 * a1) * (a1 * a1) * Hash.GradCoord2(seed, i1, j1, x1, y1);

            double xmyi = xi - yi;
            if (t > G2)
            {
                if (xi + xmyi > 1.0)
                {
                    double x2 = x0 + ((3.0 * G2) - 2.0);
                    double y2 = y0 + ((3.0 * G2) - 1.0);
                    double a2 = (2.0 / 3.0) - (x2 * x2) - (y2 * y2);
                    if (a2 > 0.0)
                    {
                        value += (a2 * a2) * (a2 * a2) * Hash.GradCoord2(seed, Hash.Wrap32(i + (PrimeX << 1)), j1, x2, y2);
                    }
                }
                else
                {
                    double x2 = x0 + G2;
                    double y2 = y0 + (G2 - 1.0);
                    double a2 = (2.0 / 3.0) - (x2 * x2) - (y2 * y2);
                    if (a2 > 0.0)
                    {
                        value += (a2 * a2) * (a2 * a2) * Hash.GradCoord2(seed, i, j1, x2, y2);
                    }
                }

                if (yi - xmyi > 1.0)
                {
                    double x3 = x0 + ((3.0 * G2) - 1.0);
                    double y3 = y0 + ((3.0 * G2) - 2.0);
                    double a3 = (2.0 / 3.0) - (x3 * x3) - (y3 * y3);
                    if (a3 > 0.0)
                    {
                        value += (a3 * a3) * (a3 * a3) * Hash.GradCoord2(seed, i1, Hash.Wrap32(j + (PrimeY << 1)), x3, y3);
                    }
                }
                else
                {
                    double x3 = x0 + (G2 - 1.0);
                    double y3 = y0 + G2;
                    double a3 = (2.0 / 3.0) - (x3 * x3) - (y3 * y3);
                    if (a3 > 0.0)
                    {
                        value += (a3 * a3) * (a3 * a3) * Hash.GradCoord2(seed, i1, j, x3, y3);
                    }
                }
            }
            else
            {
                if (xi + xmyi < 0.0)
                {
                    double x2 = x0 + (1.0 - G2);
                    double y2 = y0 - G2;
                    double a2 = (2.0 / 3.0) - (x2 * x2) - (y2 * y2);
                    if (a2 > 0.0)
                    {
                        value += (a2 * a2) * (a2 * a2) * Hash.GradCoord2(seed, Hash.Wrap32(i - PrimeX), j, x2, y2);
                    }
                }
                else
                {
                    double x2 = x0 + (G2 - 1.0);
                    double y2 = y0 + G2;
                    double a2 = (2.0 / 3.0) - (x2 * x2) - (y2 * y2);
                    if (a2 > 0.0)
                    {
                        value += (a2 * a2) * (a2 * a2) * Hash.GradCoord2(seed, i1, j, x2, y2);
                    }
                }

                if (yi < xmyi)
                {
                    double x3 = x0 - G2;
                    double y3 = y0 - (G2 - 1.0);
                    double a3 = (2.0 / 3.0) - (x3 * x3) - (y3 * y3);
                    if (a3 > 0.0)
                    {
                        value += (a3 * a3) * (a3 * a3) * Hash.GradCoord2(seed, i, Hash.Wrap32(j - PrimeY), x3, y3);
                    }
                }
                else
                {
                    double x3 = x0 + G2;
                    double y3 = y0 + (G2 - 1.0);
                    double a3 = (2.0 / 3.0) - (x3 * x3) - (y3 * y3);
                    if (a3 > 0.0)
                    {
                        value += (a3 * a3) * (a3 * a3) * Hash.GradCoord2(seed, i, j1, x3, y3);
                    }
                }
            }

            return value * 18.24196194486065;
        }

        /// <summary>3D OpenSimplex2: two lattices, the second at <c>~seed</c>.</summary>
        /// <remarks>scalar.py: opensimplex2_3</remarks>
        internal static double OpenSimplex2In3D(long seed, double x, double y, double z)
        {
            long i = Hash.FastRound(x);
            long j = Hash.FastRound(y);
            long k = Hash.FastRound(z);
            double x0 = x - i;
            double y0 = y - j;
            double z0 = z - k;

            long xNSign = unchecked((long)(-1.0 - x0)) | 1;
            long yNSign = unchecked((long)(-1.0 - y0)) | 1;
            long zNSign = unchecked((long)(-1.0 - z0)) | 1;

            double ax0 = xNSign * -x0;
            double ay0 = yNSign * -y0;
            double az0 = zNSign * -z0;

            i = Hash.Wrap32(unchecked(i * PrimeX));
            j = Hash.Wrap32(unchecked(j * PrimeY));
            k = Hash.Wrap32(unchecked(k * PrimeZ));

            double value = 0.0;
            double a = (0.6 - (x0 * x0)) - ((y0 * y0) + (z0 * z0));
            for (int step = 0; step < 2; step++)
            {
                if (a > 0.0)
                {
                    value += (a * a) * (a * a) * Hash.GradCoord3(seed, i, j, k, x0, y0, z0);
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
                    i1 = Hash.Wrap32(unchecked(i1 - (xNSign * PrimeX)));
                }
                else if (ay0 > ax0 && ay0 >= az0)
                {
                    y1 += yNSign;
                    b -= yNSign * 2.0 * y1;
                    j1 = Hash.Wrap32(unchecked(j1 - (yNSign * PrimeY)));
                }
                else
                {
                    z1 += zNSign;
                    b -= zNSign * 2.0 * z1;
                    k1 = Hash.Wrap32(unchecked(k1 - (zNSign * PrimeZ)));
                }

                if (b > 0.0)
                {
                    value += (b * b) * (b * b) * Hash.GradCoord3(seed, i1, j1, k1, x1, y1, z1);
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
                i = Hash.Wrap32(i + ((xNSign >> 1) & PrimeX));
                j = Hash.Wrap32(j + ((yNSign >> 1) & PrimeY));
                k = Hash.Wrap32(k + ((zNSign >> 1) & PrimeZ));
                xNSign = unchecked(-xNSign);
                yNSign = unchecked(-yNSign);
                zNSign = unchecked(-zNSign);
                seed = ~seed;
            }

            return value * 32.69428253173828125;
        }

        /// <summary>3D OpenSimplex2S: two offset rotated cube grids, the second at <c>seed + 1293373</c>.</summary>
        /// <remarks>scalar.py: opensimplex2s_3</remarks>
        internal static double OpenSimplex2SIn3D(long seed, double x, double y, double z)
        {
            long i = Hash.FastFloor(x);
            long j = Hash.FastFloor(y);
            long k = Hash.FastFloor(z);
            double xi = x - i;
            double yi = y - j;
            double zi = z - k;

            i = Hash.Wrap32(unchecked(i * PrimeX));
            j = Hash.Wrap32(unchecked(j * PrimeY));
            k = Hash.Wrap32(unchecked(k * PrimeZ));
            long seed2 = Hash.Wrap32(unchecked(seed + 1293373));

            // 0 or -1 per axis: which half of the cell the point sits in (truncation toward zero)
            long xNMask = unchecked((long)(-0.5 - xi));
            long yNMask = unchecked((long)(-0.5 - yi));
            long zNMask = unchecked((long)(-0.5 - zi));

            double x0 = xi + xNMask;
            double y0 = yi + yNMask;
            double z0 = zi + zNMask;
            double a0 = 0.75 - (x0 * x0) - (y0 * y0) - (z0 * z0);
            double value = (a0 * a0) * (a0 * a0) * Hash.GradCoord3(
                seed,
                Hash.Wrap32(i + (xNMask & PrimeX)),
                Hash.Wrap32(j + (yNMask & PrimeY)),
                Hash.Wrap32(k + (zNMask & PrimeZ)),
                x0,
                y0,
                z0);

            double x1 = xi - 0.5;
            double y1 = yi - 0.5;
            double z1 = zi - 0.5;
            double a1 = 0.75 - (x1 * x1) - (y1 * y1) - (z1 * z1);
            value += (a1 * a1) * (a1 * a1) * Hash.GradCoord3(
                seed2, Hash.Wrap32(i + PrimeX), Hash.Wrap32(j + PrimeY), Hash.Wrap32(k + PrimeZ), x1, y1, z1);

            double xFlip0 = ((xNMask | 1) << 1) * x1;
            double yFlip0 = ((yNMask | 1) << 1) * y1;
            double zFlip0 = ((zNMask | 1) << 1) * z1;
            double xFlip1 = (unchecked(-2 - (xNMask << 2)) * x1) - 1.0;
            double yFlip1 = (unchecked(-2 - (yNMask << 2)) * y1) - 1.0;
            double zFlip1 = (unchecked(-2 - (zNMask << 2)) * z1) - 1.0;

            bool skip5 = false;
            double a2 = xFlip0 + a0;
            if (a2 > 0.0)
            {
                double x2 = x0 - (xNMask | 1);
                value += (a2 * a2) * (a2 * a2) * Hash.GradCoord3(
                    seed,
                    Hash.Wrap32(i + (~xNMask & PrimeX)),
                    Hash.Wrap32(j + (yNMask & PrimeY)),
                    Hash.Wrap32(k + (zNMask & PrimeZ)),
                    x2,
                    y0,
                    z0);
            }
            else
            {
                double a3 = yFlip0 + zFlip0 + a0;
                if (a3 > 0.0)
                {
                    double y3 = y0 - (yNMask | 1);
                    double z3 = z0 - (zNMask | 1);
                    value += (a3 * a3) * (a3 * a3) * Hash.GradCoord3(
                        seed,
                        Hash.Wrap32(i + (xNMask & PrimeX)),
                        Hash.Wrap32(j + (~yNMask & PrimeY)),
                        Hash.Wrap32(k + (~zNMask & PrimeZ)),
                        x0,
                        y3,
                        z3);
                }

                double a4 = xFlip1 + a1;
                if (a4 > 0.0)
                {
                    double x4 = (xNMask | 1) + x1;
                    value += (a4 * a4) * (a4 * a4) * Hash.GradCoord3(
                        seed2,
                        Hash.Wrap32(i + (xNMask & (PrimeX * 2))),
                        Hash.Wrap32(j + PrimeY),
                        Hash.Wrap32(k + PrimeZ),
                        x4,
                        y1,
                        z1);
                    skip5 = true;
                }
            }

            bool skip9 = false;
            double a6 = yFlip0 + a0;
            if (a6 > 0.0)
            {
                double y6 = y0 - (yNMask | 1);
                value += (a6 * a6) * (a6 * a6) * Hash.GradCoord3(
                    seed,
                    Hash.Wrap32(i + (xNMask & PrimeX)),
                    Hash.Wrap32(j + (~yNMask & PrimeY)),
                    Hash.Wrap32(k + (zNMask & PrimeZ)),
                    x0,
                    y6,
                    z0);
            }
            else
            {
                double a7 = xFlip0 + zFlip0 + a0;
                if (a7 > 0.0)
                {
                    double x7 = x0 - (xNMask | 1);
                    double z7 = z0 - (zNMask | 1);
                    value += (a7 * a7) * (a7 * a7) * Hash.GradCoord3(
                        seed,
                        Hash.Wrap32(i + (~xNMask & PrimeX)),
                        Hash.Wrap32(j + (yNMask & PrimeY)),
                        Hash.Wrap32(k + (~zNMask & PrimeZ)),
                        x7,
                        y0,
                        z7);
                }

                double a8 = yFlip1 + a1;
                if (a8 > 0.0)
                {
                    double y8 = (yNMask | 1) + y1;
                    value += (a8 * a8) * (a8 * a8) * Hash.GradCoord3(
                        seed2,
                        Hash.Wrap32(i + PrimeX),
                        Hash.Wrap32(j + (yNMask & Hash.Wrap32(PrimeY << 1))),
                        Hash.Wrap32(k + PrimeZ),
                        x1,
                        y8,
                        z1);
                    skip9 = true;
                }
            }

            bool skipD = false;
            double aa = zFlip0 + a0;
            if (aa > 0.0)
            {
                double za = z0 - (zNMask | 1);
                value += (aa * aa) * (aa * aa) * Hash.GradCoord3(
                    seed,
                    Hash.Wrap32(i + (xNMask & PrimeX)),
                    Hash.Wrap32(j + (yNMask & PrimeY)),
                    Hash.Wrap32(k + (~zNMask & PrimeZ)),
                    x0,
                    y0,
                    za);
            }
            else
            {
                double ab = xFlip0 + yFlip0 + a0;
                if (ab > 0.0)
                {
                    double xb = x0 - (xNMask | 1);
                    double yb = y0 - (yNMask | 1);
                    value += (ab * ab) * (ab * ab) * Hash.GradCoord3(
                        seed,
                        Hash.Wrap32(i + (~xNMask & PrimeX)),
                        Hash.Wrap32(j + (~yNMask & PrimeY)),
                        Hash.Wrap32(k + (zNMask & PrimeZ)),
                        xb,
                        yb,
                        z0);
                }

                double ac = zFlip1 + a1;
                if (ac > 0.0)
                {
                    double zc = (zNMask | 1) + z1;
                    value += (ac * ac) * (ac * ac) * Hash.GradCoord3(
                        seed2,
                        Hash.Wrap32(i + PrimeX),
                        Hash.Wrap32(j + PrimeY),
                        Hash.Wrap32(k + (zNMask & Hash.Wrap32(PrimeZ << 1))),
                        x1,
                        y1,
                        zc);
                    skipD = true;
                }
            }

            if (!skip5)
            {
                double a5 = yFlip1 + zFlip1 + a1;
                if (a5 > 0.0)
                {
                    double y5 = (yNMask | 1) + y1;
                    double z5 = (zNMask | 1) + z1;
                    value += (a5 * a5) * (a5 * a5) * Hash.GradCoord3(
                        seed2,
                        Hash.Wrap32(i + PrimeX),
                        Hash.Wrap32(j + (yNMask & Hash.Wrap32(PrimeY << 1))),
                        Hash.Wrap32(k + (zNMask & Hash.Wrap32(PrimeZ << 1))),
                        x1,
                        y5,
                        z5);
                }
            }

            if (!skip9)
            {
                double a9 = xFlip1 + zFlip1 + a1;
                if (a9 > 0.0)
                {
                    double x9 = (xNMask | 1) + x1;
                    double z9 = (zNMask | 1) + z1;
                    value += (a9 * a9) * (a9 * a9) * Hash.GradCoord3(
                        seed2,
                        Hash.Wrap32(i + (xNMask & (PrimeX * 2))),
                        Hash.Wrap32(j + PrimeY),
                        Hash.Wrap32(k + (zNMask & Hash.Wrap32(PrimeZ << 1))),
                        x9,
                        y1,
                        z9);
                }
            }

            if (!skipD)
            {
                double ad = xFlip1 + yFlip1 + a1;
                if (ad > 0.0)
                {
                    double xd = (xNMask | 1) + x1;
                    double yd = (yNMask | 1) + y1;
                    value += (ad * ad) * (ad * ad) * Hash.GradCoord3(
                        seed2,
                        Hash.Wrap32(i + (xNMask & Hash.Wrap32(PrimeX << 1))),
                        Hash.Wrap32(j + (yNMask & Hash.Wrap32(PrimeY << 1))),
                        Hash.Wrap32(k + PrimeZ),
                        xd,
                        yd,
                        z1);
                }
            }

            return value * 9.046026385208288;
        }
    }
}
