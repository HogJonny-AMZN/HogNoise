// The sampler: a validated record and its calls (the spec's *The interface*). A capability this build has not ported
// yet is refused at new Sampler, as Unsupported, by the names the tests' pending list uses: noise:<NAME>,
// fractal:<NAME>, warp and perturb.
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
        };

        /// <summary>The fractal types this build has ported, beside <c>None</c>.</summary>
        private static readonly FractalType[] FractalsPorted = { FractalType.Fbm, FractalType.Ridged, FractalType.PingPong };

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
        /// fractal, <c>warp</c>, <c>perturb</c>; empty when <c>new Sampler</c> accepts it.</summary>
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
            if (p.DomainWarp != DomainWarpType.None)
            {
                missing.Add("warp");
            }
            if (p.Perturb != PerturbType.None)
            {
                missing.Add("perturb");
            }
            return missing;
        }

        /// <summary>The noise at one 3D point, unrounded: the point is rounded to float32 first, as every
        /// <c>hog_noise</c> driver's is.</summary>
        public double Sample(double x, double y, double z = 0.0) => Point3D((float)x, (float)y, (float)z);

        /// <summary>The noise at each 3D point, rounded to float32 into <paramref name="output"/>.</summary>
        public void SamplePoints(ReadOnlySpan<float> xs, ReadOnlySpan<float> ys, ReadOnlySpan<float> zs, Span<float> output)
        {
            for (int i = 0; i < output.Length; i++)
            {
                output[i] = (float)Point3D(xs[i], ys[i], zs[i]);
            }
        }

        /// <summary>The noise at each 3D point, rounded to float32 into <paramref name="output"/>.</summary>
        public void SamplePoints(float[] xs, float[] ys, float[] zs, float[] output) =>
            SamplePoints(xs.AsSpan(), ys.AsSpan(), zs.AsSpan(), output.AsSpan());

        /// <summary>The noise at each 2D point, rounded to float32 into <paramref name="output"/>.</summary>
        public void SamplePoints2D(ReadOnlySpan<float> xs, ReadOnlySpan<float> ys, Span<float> output)
        {
            for (int i = 0; i < output.Length; i++)
            {
                output[i] = (float)Point2D(xs[i], ys[i]);
            }
        }

        /// <summary>The noise at each 2D point, rounded to float32 into <paramref name="output"/>.</summary>
        public void SamplePoints2D(float[] xs, float[] ys, float[] output) =>
            SamplePoints2D(xs.AsSpan(), ys.AsSpan(), output.AsSpan());

        /// <summary>The noise on a grid into <paramref name="output"/>, C order (<c>x</c> outermost): cell
        /// <c>[ix, iy, iz]</c> at <c>(float)((start + i) * scale)</c> on each axis.</summary>
        /// <remarks>scalar.py: sample_grid</remarks>
        public void SampleGrid(
            (long X, long Y, long Z) start,
            (int X, int Y, int Z) shape,
            (double X, double Y, double Z) scales,
            Span<float> output)
        {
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
        public float[] SampleGrid((long X, long Y, long Z) start, (int X, int Y, int Z) shape, (double X, double Y, double Z) scales)
        {
            var output = new float[(long)shape.X * shape.Y * shape.Z];
            SampleGrid(start, shape, scales, output);
            return output;
        }

        /// <summary><c>sample_2d</c>'s body for one point, before its rounding to float32.</summary>
        /// <remarks>scalar.py: sample_2d</remarks>
        private double Point2D(float x, float y)
        {
            double fx = (float)(x * _frequency);
            double fy = (float)(y * _frequency);
            (fx, fy) = Transforms.Apply2D(_kernel.NoiseType, fx, fy);
            return Fractal.In2D(_kernel, _seed, fx, fy);
        }

        /// <summary><c>sample_one_3d</c> (and <c>sample_3d</c>'s body for one point), before its rounding to float32.</summary>
        /// <remarks>scalar.py: sample_one_3d</remarks>
        private double Point3D(float x, float y, float z)
        {
            double fx = (float)(x * _frequency);
            double fy = (float)(y * _frequency);
            double fz = (float)(z * _frequency);
            (fx, fy, fz) = Transforms.Apply3D(_transform3D, fx, fy, fz);
            return Fractal.In3D(_kernel, _seed, fx, fy, fz);
        }
    }
}
