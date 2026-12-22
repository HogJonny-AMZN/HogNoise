// The sampler: a validated record and its calls (the spec's *The interface*). A capability this build has not ported
// yet is refused at new Sampler, as Unsupported, by the names the tests' pending list uses: noise:<NAME>,
// fractal:<NAME>.
using System;
using System.Collections.Generic;

namespace HogNoise
{
    /// <summary>A validated parameter record and the noise it makes. Safe to share between threads: it holds nothing a
    /// call changes. No output may overlap an input; nothing checks it.</summary>
    public sealed class Sampler
    {
        /// <summary>The noise types this build has ported.</summary>
        private static readonly NoiseType[] NoisesPorted =
        {
            NoiseType.OpenSimplex2, NoiseType.OpenSimplex2S, NoiseType.Perlin, NoiseType.ValueCubic, NoiseType.Value,
            NoiseType.WhiteNoise, NoiseType.SimplexClassic, NoiseType.Cellular,
        };

        /// <summary>The fractal types this build has ported, beside <c>None</c>.</summary>
        private static readonly FractalType[] FractalsPorted =
        {
            FractalType.Fbm, FractalType.Ridged, FractalType.PingPong, FractalType.Billow, FractalType.RigidMulti,
            FractalType.DomainWarpProgressive, FractalType.DomainWarpIndependent,
        };

        private readonly NoiseParams _params;
        private readonly Kernel _kernel;
        private readonly long _seed;
        private readonly float _frequency;
        private readonly Transform3D _transform3D;

        /// <summary>A sampler of <paramref name="p"/>, validated: <see cref="NoiseParams.Validated"/>'s copy is kept,
        /// and the record given is not.</summary>
        /// <exception cref="NoiseParamsException">For a record <see cref="NoiseParams.Validated"/> refuses, and, as
        /// <see cref="ParamsErrorKind.Unsupported"/>, for one needing what this build has not ported.</exception>
        public Sampler(NoiseParams p)
        {
            if (p == null)
            {
                throw new ArgumentNullException(nameof(p));
            }
            NoiseParams validated = p.Validated();
            List<string> missing = Unported(validated);
            if (missing.Count > 0)
            {
                throw new NoiseParamsException(
                    ParamsErrorKind.Unsupported,
                    null,
                    $"not ported to C# yet: {string.Join(", ", missing)}, by the C# port's spec",
                    missing);
            }
            _params = validated;
            _kernel = new Kernel(validated);
            _seed = Hash.Wrap32(validated.Seed);
            _frequency = (float)validated.Frequency;
            _transform3D = validated.NoiseTransform3D();
        }

        /// <summary>A copy of the record this sampler samples: changing it changes nothing here.</summary>
        public NoiseParams Params => _params.Clone();

        /// <summary>Every capability <paramref name="p"/> needs that this build has not ported, in the order noise,
        /// fractal; empty when <c>new Sampler</c> accepts it.</summary>
        private static List<string> Unported(NoiseParams p)
        {
            var missing = new List<string>();
            if (Array.IndexOf(NoisesPorted, p.NoiseType) < 0)
            {
                missing.Add($"noise:{p.NoiseType.Name()}");
            }
            if (p.FractalType != FractalType.None && Array.IndexOf(FractalsPorted, p.FractalType) < 0)
            {
                missing.Add($"fractal:{p.FractalType.Name()}");
            }
            return missing;
        }

        /// <summary>The noise at one 3D point, unrounded: the point is rounded to float32 first, as every
        /// <c>hog_noise</c> driver's is.</summary>
        public double Sample(double x, double y, double z = 0.0) => Point3D((float)x, (float)y, (float)z);

        /// <summary>Refuse <paramref name="name"/>'s length when it is not <paramref name="n"/>, <c>xs</c>'s.</summary>
        private static void SameLength(string name, int length, int n)
        {
            if (length != n)
            {
                throw new ArgumentException($"{name} has {length} values, and xs has {n}: each must have one a point", name);
            }
        }

        /// <summary>The noise at each 3D point, rounded to float32 into <paramref name="output"/>.</summary>
        /// <exception cref="ArgumentException">Naming the argument whose length is not <paramref name="xs"/>'s, before
        /// anything is written.</exception>
        public void SamplePoints(ReadOnlySpan<float> xs, ReadOnlySpan<float> ys, ReadOnlySpan<float> zs, Span<float> output)
        {
            SameLength(nameof(ys), ys.Length, xs.Length);
            SameLength(nameof(zs), zs.Length, xs.Length);
            SameLength(nameof(output), output.Length, xs.Length);
            for (int i = 0; i < output.Length; i++)
            {
                output[i] = (float)Point3D(xs[i], ys[i], zs[i]);
            }
        }

        /// <summary>The noise at each 3D point, rounded to float32 into <paramref name="output"/>.</summary>
        /// <exception cref="ArgumentNullException">Naming the first argument that is null, before anything is
        /// written.</exception>
        /// <exception cref="ArgumentException">Naming the argument whose length is not <paramref name="xs"/>'s, before
        /// anything is written.</exception>
        public void SamplePoints(float[] xs, float[] ys, float[] zs, float[] output)
        {
            NotNull(xs, nameof(xs));
            NotNull(ys, nameof(ys));
            NotNull(zs, nameof(zs));
            NotNull(output, nameof(output));
            SamplePoints(xs.AsSpan(), ys.AsSpan(), zs.AsSpan(), output.AsSpan());
        }

        /// <summary>The noise at each 2D point, rounded to float32 into <paramref name="output"/>.</summary>
        /// <exception cref="ArgumentException">Naming the argument whose length is not <paramref name="xs"/>'s, before
        /// anything is written.</exception>
        public void SamplePoints2D(ReadOnlySpan<float> xs, ReadOnlySpan<float> ys, Span<float> output)
        {
            SameLength(nameof(ys), ys.Length, xs.Length);
            SameLength(nameof(output), output.Length, xs.Length);
            for (int i = 0; i < output.Length; i++)
            {
                output[i] = (float)Point2D(xs[i], ys[i]);
            }
        }

        /// <summary>The noise at each 2D point, rounded to float32 into <paramref name="output"/>.</summary>
        /// <exception cref="ArgumentNullException">Naming the first argument that is null, before anything is
        /// written.</exception>
        /// <exception cref="ArgumentException">Naming the argument whose length is not <paramref name="xs"/>'s, before
        /// anything is written.</exception>
        public void SamplePoints2D(float[] xs, float[] ys, float[] output)
        {
            NotNull(xs, nameof(xs));
            NotNull(ys, nameof(ys));
            NotNull(output, nameof(output));
            SamplePoints2D(xs.AsSpan(), ys.AsSpan(), output.AsSpan());
        }

        /// <summary>Refuse <paramref name="name"/>'s length when it is not <paramref name="width"/> values for each of
        /// <paramref name="n"/> points.</summary>
        internal static void Width(string name, int length, int n, int width)
        {
            if (length != (long)n * width)
            {
                throw new ArgumentException(
                    $"{name} has {length} values, and xs has {n}: each point has {width}", name);
            }
        }

        /// <summary>The domain warp alone at each 3D point: the warped raw coordinates into <paramref name="output"/>,
        /// three a point, row-major, each rounded to float32.</summary>
        /// <remarks>scalar.py: warp_3d</remarks>
        /// <exception cref="ArgumentException">Naming the argument whose length is not <paramref name="xs"/>'s, or
        /// <paramref name="output"/> when it is not three times that, before anything is written.</exception>
        public void WarpPoints(ReadOnlySpan<float> xs, ReadOnlySpan<float> ys, ReadOnlySpan<float> zs, Span<float> output)
        {
            SameLength(nameof(ys), ys.Length, xs.Length);
            SameLength(nameof(zs), zs.Length, xs.Length);
            Width(nameof(output), output.Length, xs.Length, 3);
            for (int i = 0; i < xs.Length; i++)
            {
                (double x, double y, double z) = Warp3D(xs[i], ys[i], zs[i]);
                output[3 * i] = (float)x;
                output[(3 * i) + 1] = (float)y;
                output[(3 * i) + 2] = (float)z;
            }
        }

        /// <summary>The domain warp alone at each 3D point, into <paramref name="output"/>, three a point.</summary>
        /// <remarks>scalar.py: warp_3d</remarks>
        /// <exception cref="ArgumentNullException">Naming the first argument that is null, before anything is
        /// written.</exception>
        /// <exception cref="ArgumentException">As the span form's, before anything is written.</exception>
        public void WarpPoints(float[] xs, float[] ys, float[] zs, float[] output)
        {
            NotNull(xs, nameof(xs));
            NotNull(ys, nameof(ys));
            NotNull(zs, nameof(zs));
            NotNull(output, nameof(output));
            WarpPoints(xs.AsSpan(), ys.AsSpan(), zs.AsSpan(), output.AsSpan());
        }

        /// <summary>The domain warp alone at each 3D point, in a new array, three a point.</summary>
        /// <remarks>scalar.py: warp_3d</remarks>
        /// <exception cref="ArgumentNullException">Naming the first argument that is null.</exception>
        /// <exception cref="ArgumentException">Naming the argument whose length is not <paramref name="xs"/>'s.</exception>
        /// <exception cref="ArgumentOutOfRangeException">For more points than an array of three a point holds. Each
        /// before anything is allocated.</exception>
        public float[] WarpPoints(float[] xs, float[] ys, float[] zs)
        {
            NotNull(xs, nameof(xs));
            NotNull(ys, nameof(ys));
            NotNull(zs, nameof(zs));
            SameLength(nameof(ys), ys.Length, xs.Length);
            SameLength(nameof(zs), zs.Length, xs.Length);
            var output = new float[Values(nameof(xs), xs.Length, 3)];
            WarpPoints(xs.AsSpan(), ys.AsSpan(), zs.AsSpan(), output.AsSpan());
            return output;
        }

        /// <summary>The domain warp alone at each 2D point: the warped raw coordinates into <paramref name="output"/>,
        /// two a point, row-major, each rounded to float32.</summary>
        /// <remarks>scalar.py: warp_2d</remarks>
        /// <exception cref="ArgumentException">Naming the argument whose length is not <paramref name="xs"/>'s, or
        /// <paramref name="output"/> when it is not twice that, before anything is written.</exception>
        public void WarpPoints2D(ReadOnlySpan<float> xs, ReadOnlySpan<float> ys, Span<float> output)
        {
            SameLength(nameof(ys), ys.Length, xs.Length);
            Width(nameof(output), output.Length, xs.Length, 2);
            for (int i = 0; i < xs.Length; i++)
            {
                (double x, double y) = Warp2D(xs[i], ys[i]);
                output[2 * i] = (float)x;
                output[(2 * i) + 1] = (float)y;
            }
        }

        /// <summary>The domain warp alone at each 2D point, into <paramref name="output"/>, two a point.</summary>
        /// <remarks>scalar.py: warp_2d</remarks>
        /// <exception cref="ArgumentNullException">Naming the first argument that is null, before anything is
        /// written.</exception>
        /// <exception cref="ArgumentException">As the span form's, before anything is written.</exception>
        public void WarpPoints2D(float[] xs, float[] ys, float[] output)
        {
            NotNull(xs, nameof(xs));
            NotNull(ys, nameof(ys));
            NotNull(output, nameof(output));
            WarpPoints2D(xs.AsSpan(), ys.AsSpan(), output.AsSpan());
        }

        /// <summary>The domain warp alone at each 2D point, in a new array, two a point.</summary>
        /// <remarks>scalar.py: warp_2d</remarks>
        /// <exception cref="ArgumentNullException">Naming the first argument that is null.</exception>
        /// <exception cref="ArgumentException">Naming the argument whose length is not <paramref name="xs"/>'s.</exception>
        /// <exception cref="ArgumentOutOfRangeException">For more points than an array of two a point holds. Each
        /// before anything is allocated.</exception>
        public float[] WarpPoints2D(float[] xs, float[] ys)
        {
            NotNull(xs, nameof(xs));
            NotNull(ys, nameof(ys));
            SameLength(nameof(ys), ys.Length, xs.Length);
            var output = new float[Values(nameof(xs), xs.Length, 2)];
            WarpPoints2D(xs.AsSpan(), ys.AsSpan(), output.AsSpan());
            return output;
        }

        /// <summary><paramref name="width"/> values for each of <paramref name="n"/> points, refused past
        /// <c>int.MaxValue</c>.</summary>
        internal static int Values(string name, int n, int width)
        {
            long values = (long)n * width;
            if (values > int.MaxValue)
            {
                throw new ArgumentOutOfRangeException(
                    name, $"{name} has {n} points, and {width} values a point is more than an array holds");
            }
            return (int)values;
        }

        /// <summary>An array argument refused when null: <c>AsSpan</c> would read it as empty.</summary>
        private static void NotNull(float[] array, string name)
        {
            if (array == null)
            {
                throw new ArgumentNullException(name);
            }
        }

        /// <summary>The noise on a grid into <paramref name="output"/>, C order (<c>x</c> outermost): cell
        /// <c>[ix, iy, iz]</c> at <c>(float)((start + i) * scale)</c> on each axis.</summary>
        /// <remarks>scalar.py: sample_grid</remarks>
        /// <exception cref="ArgumentOutOfRangeException">For a negative axis of <paramref name="shape"/>, a product
        /// past <c>int.MaxValue</c>, or a <paramref name="start"/> whose last cell overflows <c>long</c>.</exception>
        /// <exception cref="ArgumentException">For an <paramref name="output"/> that is not the shape's product long.
        /// Each before anything is written.</exception>
        public void SampleGrid(
            (long X, long Y, long Z) start,
            (int X, int Y, int Z) shape,
            (double X, double Y, double Z) scales,
            Span<float> output)
        {
            int cells = Cells(start, shape);
            if (output.Length != cells)
            {
                throw new ArgumentException(
                    $"output has {output.Length} values, and the shape ({shape.X}, {shape.Y}, {shape.Z}) {cells} cells",
                    nameof(output));
            }
            int cell = 0;
            for (int ix = 0; ix < shape.X; ix++)
            {
                float x = (float)((start.X + ix) * scales.X);
                for (int iy = 0; iy < shape.Y; iy++)
                {
                    float y = (float)((start.Y + iy) * scales.Y);
                    for (int iz = 0; iz < shape.Z; iz++)
                    {
                        float z = (float)((start.Z + iz) * scales.Z);
                        output[cell++] = (float)Point3D(x, y, z);
                    }
                }
            }
        }

        /// <summary>The noise on a grid, C order (<c>x</c> outermost), in a new array.</summary>
        /// <remarks>scalar.py: sample_grid</remarks>
        /// <exception cref="ArgumentOutOfRangeException">For a negative axis of <paramref name="shape"/>, a product
        /// past <c>int.MaxValue</c>, or a <paramref name="start"/> whose last cell overflows <c>long</c>, before
        /// anything is allocated.</exception>
        public float[] SampleGrid((long X, long Y, long Z) start, (int X, int Y, int Z) shape, (double X, double Y, double Z) scales)
        {
            var output = new float[Cells(start, shape)];
            SampleGrid(start, shape, scales, output);
            return output;
        }

        /// <summary>The number of cells of a grid, after its shape and start are checked.</summary>
        private static int Cells((long X, long Y, long Z) start, (int X, int Y, int Z) shape)
        {
            if (shape.X < 0 || shape.Y < 0 || shape.Z < 0)
            {
                throw new ArgumentOutOfRangeException(
                    nameof(shape), $"shape ({shape.X}, {shape.Y}, {shape.Z}) has a negative axis");
            }
            long product = (long)shape.X * shape.Y;
            product = product > int.MaxValue ? product : product * shape.Z;
            if (product > int.MaxValue)
            {
                throw new ArgumentOutOfRangeException(
                    nameof(shape), $"shape ({shape.X}, {shape.Y}, {shape.Z}) has more cells than an array holds");
            }
            if (LastCellOverflows(start.X, shape.X) || LastCellOverflows(start.Y, shape.Y) || LastCellOverflows(start.Z, shape.Z))
            {
                throw new ArgumentOutOfRangeException(
                    nameof(start), $"start ({start.X}, {start.Y}, {start.Z}) puts the grid's last cell past long.MaxValue");
            }
            return (int)product;
        }

        private static bool LastCellOverflows(long start, int count) => count > 0 && start > long.MaxValue - (count - 1);

        /// <summary><c>warp2</c> on a raw point widened, at the wrapped seed.</summary>
        /// <remarks>scalar.py: warp2</remarks>
        private (double X, double Y) Warp2D(float x, float y) => Warp.In2D(_kernel, _seed, x, y);

        /// <summary><c>warp3</c> on a raw point widened, at the wrapped seed.</summary>
        /// <remarks>scalar.py: warp3</remarks>
        private (double X, double Y, double Z) Warp3D(float x, float y, float z) => Warp.In3D(_kernel, _seed, x, y, z);

        /// <summary><c>sample_2d</c>'s body for one point, before its rounding to float32: the warp on the raw point,
        /// then the frequency, the noise's transform and the fractal. With no warp the frequency's product is rounded
        /// to float32; a warped point's is not (the spec's S5).</summary>
        /// <remarks>scalar.py: sample_2d</remarks>
        private double Point2D(float x, float y)
        {
            double fx;
            double fy;
            if (_kernel.WarpType == DomainWarpType.None)
            {
                fx = (float)(x * _frequency);
                fy = (float)(y * _frequency);
            }
            else
            {
                (double xw, double yw) = Warp2D(x, y);
                fx = xw * _kernel.Frequency;
                fy = yw * _kernel.Frequency;
            }
            if (_kernel.PerturbType != PerturbType.None)
            {
                (fx, fy) = Perturb.In2D(_kernel, _seed, fx, fy);
            }
            (fx, fy) = Transforms.Apply2D(_kernel.NoiseType, fx, fy);
            return Fractal.In2D(_kernel, _seed, fx, fy);
        }

        /// <summary><c>sample_one_3d</c> (and <c>sample_3d</c>'s body for one point), before its rounding to float32, as
        /// <see cref="Point2D"/>.</summary>
        /// <remarks>scalar.py: sample_one_3d</remarks>
        private double Point3D(float x, float y, float z)
        {
            double fx;
            double fy;
            double fz;
            if (_kernel.WarpType == DomainWarpType.None)
            {
                fx = (float)(x * _frequency);
                fy = (float)(y * _frequency);
                fz = (float)(z * _frequency);
            }
            else
            {
                (double xw, double yw, double zw) = Warp3D(x, y, z);
                fx = xw * _kernel.Frequency;
                fy = yw * _kernel.Frequency;
                fz = zw * _kernel.Frequency;
            }
            if (_kernel.PerturbType != PerturbType.None)
            {
                (fx, fy, fz) = Perturb.In3D(_kernel, _seed, fx, fy, fz);
            }
            (fx, fy, fz) = Transforms.Apply3D(_transform3D, fx, fy, fz);
            return Fractal.In3D(_kernel, _seed, fx, fy, fz);
        }
    }
}
