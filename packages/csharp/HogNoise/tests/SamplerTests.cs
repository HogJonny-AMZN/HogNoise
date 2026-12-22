// The sampler's contract (the spec's *Lengths and refusals* and SamplerTests): lengths refused before anything is
// written, the call forms agreeing, the record kept apart, extreme coordinates, and threads sharing one sampler.
using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Linq;
using System.Threading;
using HogNoise.Tests.Common;
using NUnit.Framework;

namespace HogNoise.Tests
{
    public class SamplerTests
    {
        private const float Fill = 7.0f;

        private static readonly float[] Half = { 0.5f };

        private static readonly double[] Extremes =
        {
            double.PositiveInfinity, double.NegativeInfinity, double.NaN, 1e30, -1e30, 3e38,
        };

        private static readonly NoiseType[] Noises =
        {
            NoiseType.OpenSimplex2, NoiseType.OpenSimplex2S, NoiseType.Perlin, NoiseType.ValueCubic, NoiseType.Value,
            NoiseType.WhiteNoise, NoiseType.SimplexClassic, NoiseType.Cellular,
        };

        private static readonly FractalType[] Fractals =
        {
            FractalType.None, FractalType.Fbm, FractalType.Ridged, FractalType.PingPong, FractalType.Billow,
            FractalType.RigidMulti,
        };

        private static readonly Rotation3D[] Rotations =
        {
            Rotation3D.None, Rotation3D.ImproveXYPlanes, Rotation3D.ImproveXZPlanes,
        };

        /// <summary>The values given, as an array: what a test passes where a constant array would be (CA1861).</summary>
        private static T[] V<T>(params T[] values) => values;

        private static Sampler Fbm() => new Sampler(new NoiseParams { FractalType = FractalType.Fbm });

        private static float[] Filled(int n) => Enumerable.Repeat(Fill, n).ToArray();

        private static void Untouched(float[] output, string because) =>
            Assert.That(output.All(v => v == Fill), Is.True, $"{because}: the output was written before the refusal");

        private static void RefusedNaming<T>(string name, TestDelegate call, float[] output)
            where T : ArgumentException
        {
            T e = Assert.Throws<T>(call, name)!;
            Assert.That(e.ParamName, Is.EqualTo(name), e.Message);
            Untouched(output, name);
        }

        // xs sets the length, and the first argument that differs from it is named, as the Rust crate's same_lengths
        [TestCase("xs", "ys")]
        [TestCase("ys", "ys")]
        [TestCase("zs", "zs")]
        [TestCase("output", "output")]
        public void SamplePointsRefusesALengthThatIsNotXsNamingTheFirst(string wrong, string named)
        {
            Sampler s = Fbm();
            float[] xs = new float[wrong == "xs" ? 3 : 4];
            float[] ys = new float[wrong == "ys" ? 3 : 4];
            float[] zs = new float[wrong == "zs" ? 5 : 4];
            float[] output = Filled(wrong == "output" ? 5 : 4);
            RefusedNaming<ArgumentException>(named, () => s.SamplePoints(xs, ys, zs, output), output);
        }

        [TestCase("xs", "ys")]
        [TestCase("ys", "ys")]
        [TestCase("output", "output")]
        public void SamplePoints2DRefusesALengthThatIsNotXsNamingTheFirst(string wrong, string named)
        {
            Sampler s = Fbm();
            float[] xs = new float[wrong == "xs" ? 3 : 4];
            float[] ys = new float[wrong == "ys" ? 3 : 4];
            float[] output = Filled(wrong == "output" ? 5 : 4);
            RefusedNaming<ArgumentException>(named, () => s.SamplePoints2D(xs, ys, output), output);
        }

        // A warp output is three values a point (two in 2D), and a length is named as SamplePoints' are
        [TestCase("xs", "ys")]
        [TestCase("ys", "ys")]
        [TestCase("zs", "zs")]
        [TestCase("output", "output")]
        public void WarpPointsRefusesALengthThatIsNotXsNamingTheFirst(string wrong, string named)
        {
            Sampler s = Fbm();
            float[] xs = new float[wrong == "xs" ? 3 : 4];
            float[] ys = new float[wrong == "ys" ? 3 : 4];
            float[] zs = new float[wrong == "zs" ? 5 : 4];
            // One value a point, the noise's length, is the wrong one here
            float[] output = Filled(wrong == "output" ? 4 : 12);
            RefusedNaming<ArgumentException>(named, () => s.WarpPoints(xs, ys, zs, output), output);
            RefusedNaming<ArgumentException>(
                named, () => s.WarpPoints(xs.AsSpan(), ys.AsSpan(), zs.AsSpan(), output.AsSpan()), output);
            if (wrong != "output")
            {
                Assert.That(Assert.Throws<ArgumentException>(() => s.WarpPoints(xs, ys, zs))!.ParamName, Is.EqualTo(named));
            }
        }

        [TestCase("xs", "ys")]
        [TestCase("ys", "ys")]
        [TestCase("output", "output")]
        public void WarpPoints2DRefusesALengthThatIsNotXsNamingTheFirst(string wrong, string named)
        {
            Sampler s = Fbm();
            float[] xs = new float[wrong == "xs" ? 3 : 4];
            float[] ys = new float[wrong == "ys" ? 3 : 4];
            float[] output = Filled(wrong == "output" ? 12 : 8);
            RefusedNaming<ArgumentException>(named, () => s.WarpPoints2D(xs, ys, output), output);
            RefusedNaming<ArgumentException>(named, () => s.WarpPoints2D(xs.AsSpan(), ys.AsSpan(), output.AsSpan()), output);
            if (wrong != "output")
            {
                Assert.That(Assert.Throws<ArgumentException>(() => s.WarpPoints2D(xs, ys))!.ParamName, Is.EqualTo(named));
            }
        }

        [Test]
        public void SampleGridRefusesAnOutputThatIsNotTheShapesProduct()
        {
            Sampler s = Fbm();
            float[] output = Filled(5);
            RefusedNaming<ArgumentException>("output", () => s.SampleGrid((0, 0, 0), (2, 2, 1), (1.0, 1.0, 1.0), output), output);
        }

        [Test]
        public void SampleGridRefusesANegativeAxisAProductPastIntAndAStartThatOverflows()
        {
            Sampler s = Fbm();
            float[] output = Filled(4);
            RefusedNaming<ArgumentOutOfRangeException>(
                "shape", () => s.SampleGrid((0, 0, 0), (2, -2, -1), (1.0, 1.0, 1.0), output), output);
            RefusedNaming<ArgumentOutOfRangeException>(
                "shape", () => s.SampleGrid((0, 0, 0), (65536, 65536, 1), (1.0, 1.0, 1.0), output), output);
            RefusedNaming<ArgumentOutOfRangeException>(
                "start", () => s.SampleGrid((0, long.MaxValue, 0), (1, 2, 2), (1.0, 1.0, 1.0), output), output);
            // The array form checks before it allocates
            Assert.That(
                Assert.Throws<ArgumentOutOfRangeException>(() => s.SampleGrid((0, 0, 0), (65536, 65536, 1), (1.0, 1.0, 1.0)))!.ParamName,
                Is.EqualTo("shape"));
            Assert.That(
                Assert.Throws<ArgumentOutOfRangeException>(() => s.SampleGrid((long.MaxValue, 0, 0), (2, 1, 1), (1.0, 1.0, 1.0)))!.ParamName,
                Is.EqualTo("start"));
            // A last cell exactly at long.MaxValue is in range
            Assert.DoesNotThrow(() => s.SampleGrid((long.MaxValue, 0, 0), (1, 1, 1), (1.0, 1.0, 1.0)));
        }

        private static (float[] Xs, float[] Ys, float[] Zs) Points(int n)
        {
            var random = new Random(1337);
            float Next() => (float)((random.NextDouble() * 2000.0) - 1000.0);
            float[] xs = Enumerable.Range(0, n).Select(_ => Next()).ToArray();
            float[] ys = Enumerable.Range(0, n).Select(_ => Next()).ToArray();
            float[] zs = Enumerable.Range(0, n).Select(_ => Next()).ToArray();
            return (xs, ys, zs);
        }

        private static int[] Bits(float[] values) => values.Select(BitConverter.SingleToInt32Bits).ToArray();

        [Test]
        public void SampleRoundedIsSamplePointsAtThatPoint()
        {
            Sampler s = Fbm();
            (float[] xs, float[] ys, float[] zs) = Points(64);
            var output = new float[64];
            s.SamplePoints(xs, ys, zs, output);
            float[] one = Enumerable.Range(0, 64).Select(i => (float)s.Sample(xs[i], ys[i], zs[i])).ToArray();
            Assert.That(Bits(one), Is.EqualTo(Bits(output)));
        }

        [Test]
        public void TheSpanAndArrayFormsGiveTheSameBits()
        {
            Sampler s = Fbm();
            (float[] xs, float[] ys, float[] zs) = Points(64);
            var array = new float[64];
            var span = new float[64];
            s.SamplePoints(xs, ys, zs, array);
            s.SamplePoints(xs.AsSpan(), ys.AsSpan(), zs.AsSpan(), span.AsSpan());
            Assert.That(Bits(span), Is.EqualTo(Bits(array)), "SamplePoints");
            s.SamplePoints2D(xs, ys, array);
            s.SamplePoints2D(xs.AsSpan(), ys.AsSpan(), span.AsSpan());
            Assert.That(Bits(span), Is.EqualTo(Bits(array)), "SamplePoints2D");
            float[] grid = s.SampleGrid((-3, 4, 5), (4, 3, 2), (0.7, 1.0, 1.3));
            var gridSpan = new float[24];
            s.SampleGrid((-3, 4, 5), (4, 3, 2), (0.7, 1.0, 1.3), gridSpan.AsSpan());
            Assert.That(Bits(gridSpan), Is.EqualTo(Bits(grid)), "SampleGrid");
        }

        /// <summary>A warp's output holds <c>dims</c> values a point: past <c>int.MaxValue</c> of them no array can, and
        /// the count is refused naming the points' argument rather than wrapping. Reaching it through the public calls
        /// would take arrays of about 715M floats, so the helper is held here.</summary>
        [Test]
        public void AWarpsValueCountPastWhatAnArrayHoldsIsRefusedNotWrapped()
        {
            Assert.That(Sampler.Values("xs", 715827882, 3), Is.EqualTo(2147483646));
            var e = Assert.Throws<ArgumentOutOfRangeException>(() => Sampler.Values("xs", 715827883, 3));
            Assert.That(e!.ParamName, Is.EqualTo("xs"));
            Assert.Throws<ArgumentOutOfRangeException>(() => Sampler.Values("xs", int.MaxValue, 2));
        }

        /// <summary>An output's length is compared with <c>n * width</c> in <c>long</c>: in <c>int</c>,
        /// 1431655766 points of 3 wrap to 2, and an output of two values would be taken for them.</summary>
        [Test]
        public void AnOutputsLengthIsComparedWithAPointCountThatDoesNotWrap()
        {
            Assert.DoesNotThrow(() => Sampler.Width("output", 6, 3, 2));
            var e = Assert.Throws<ArgumentException>(() => Sampler.Width("output", 2, 1431655766, 3));
            Assert.That(e!.ParamName, Is.EqualTo("output"));
            Assert.Throws<ArgumentException>(() => Sampler.Width("output", 5, 3, 2));
        }

        [Test]
        public void TheWarpsThreeFormsGiveTheSameBits()
        {
            var s = new Sampler(new NoiseParams { DomainWarp = DomainWarpType.None });
            (float[] xs, float[] ys, float[] zs) = Points(64);
            var array = new float[192];
            var span = new float[192];
            s.WarpPoints(xs, ys, zs, array);
            s.WarpPoints(xs.AsSpan(), ys.AsSpan(), zs.AsSpan(), span.AsSpan());
            Assert.That(Bits(span), Is.EqualTo(Bits(array)), "WarpPoints, span");
            Assert.That(Bits(s.WarpPoints(xs, ys, zs)), Is.EqualTo(Bits(array)), "WarpPoints, returned");
            // Under no warp, each raw point, row-major
            Assert.That(array.Where((_, i) => i % 3 == 2), Is.EqualTo(zs), "the third of each point is its z");
            array = new float[128];
            span = new float[128];
            s.WarpPoints2D(xs, ys, array);
            s.WarpPoints2D(xs.AsSpan(), ys.AsSpan(), span.AsSpan());
            Assert.That(Bits(span), Is.EqualTo(Bits(array)), "WarpPoints2D, span");
            Assert.That(Bits(s.WarpPoints2D(xs, ys)), Is.EqualTo(Bits(array)), "WarpPoints2D, returned");
            Assert.That(array.Where((_, i) => i % 2 == 1), Is.EqualTo(ys), "the second of each point is its y");
        }

        // A null array is refused by name, never read as an empty one (AsSpan of null is empty) nor as a length mismatch
        [TestCase("xs", "xs")]
        [TestCase("ys", "ys")]
        [TestCase("zs", "zs")]
        [TestCase("output", "output")]
        [TestCase("all", "xs")]
        public void ANullArrayIsRefusedByName(string nulled, string named)
        {
            Sampler s = Fbm();
            (float[] xs, float[] ys, float[] zs) = Points(4);
            var output = new float[4];
            float[]? Or(string name, float[] given) => nulled == name || nulled == "all" ? null : given;
            var three = Assert.Throws<ArgumentNullException>(
                () => s.SamplePoints(Or("xs", xs)!, Or("ys", ys)!, Or("zs", zs)!, Or("output", output)!));
            Assert.That(three!.ParamName, Is.EqualTo(named), "SamplePoints");
            if (nulled != "zs")
            {
                var two = Assert.Throws<ArgumentNullException>(
                    () => s.SamplePoints2D(Or("xs", xs)!, Or("ys", ys)!, Or("output", output)!));
                Assert.That(two!.ParamName, Is.EqualTo(named), "SamplePoints2D");
            }
            Assert.That(output, Is.All.EqualTo(0.0f), "nothing is written");
            var warped = new float[12];
            var warp = Assert.Throws<ArgumentNullException>(
                () => s.WarpPoints(Or("xs", xs)!, Or("ys", ys)!, Or("zs", zs)!, Or("output", warped)!));
            Assert.That(warp!.ParamName, Is.EqualTo(named), "WarpPoints");
            Assert.That(warped, Is.All.EqualTo(0.0f), "nothing is warped");
            if (nulled != "output")
            {
                var returned = Assert.Throws<ArgumentNullException>(() => s.WarpPoints(Or("xs", xs)!, Or("ys", ys)!, Or("zs", zs)!));
                Assert.That(returned!.ParamName, Is.EqualTo(named), "WarpPoints, returned");
            }
            if (nulled != "zs")
            {
                var warp2 = Assert.Throws<ArgumentNullException>(
                    () => s.WarpPoints2D(Or("xs", xs)!, Or("ys", ys)!, Or("output", warped)!));
                Assert.That(warp2!.ParamName, Is.EqualTo(named), "WarpPoints2D");
                if (nulled != "output")
                {
                    var returned2 = Assert.Throws<ArgumentNullException>(() => s.WarpPoints2D(Or("xs", xs)!, Or("ys", ys)!));
                    Assert.That(returned2!.ParamName, Is.EqualTo(named), "WarpPoints2D, returned");
                }
            }
        }

        [Test]
        public void ARecordSetOutOfRangeIsNormalisedOrRefusedByNewSampler()
        {
            var p = new NoiseParams { FractalType = FractalType.Fbm, Octaves = 0, PerturbOctaves = -3 };
            var s = new Sampler(p);
            Assert.That(s.Params.Octaves, Is.EqualTo(1));
            Assert.That(s.Params.PerturbOctaves, Is.EqualTo(1));
            Assert.That(p.Octaves, Is.EqualTo(0), "the record given is unchanged");
            var refused = new NoiseParams { SlopeDamping = -1.0 };
            NoiseParamsException e = Assert.Throws<NoiseParamsException>(() => _ = new Sampler(refused))!;
            Assert.That(e.Kind, Is.EqualTo(ParamsErrorKind.Invalid));
            Assert.That(e.Field, Is.EqualTo("slope_damping"));
        }

        [Test]
        public void ParamsIsACopyThatChangedChangesNothing()
        {
            var p = new NoiseParams { FractalType = FractalType.Fbm };
            var s = new Sampler(p);
            double before = s.Sample(1.5, 2.5, 3.5);
            NoiseParams copy = s.Params;
            copy.Seed = 42;
            copy.Frequency = 3.0;
            p.Seed = 43;
            Assert.That(s.Params.Seed, Is.EqualTo(1337));
            Assert.That(s.Params.Frequency, Is.EqualTo(0.01));
            Assert.That(s.Sample(1.5, 2.5, 3.5), Is.EqualTo(before));
        }

        private static IEnumerable<TestCaseData> Configurations() =>
            from noise in Noises
            from fractal in Fractals
            from rotation in Rotations
            select new TestCaseData(noise, fractal, rotation);

        /// <summary>Every noise, fractal and rotation of this build at an extreme coordinate, through the sampler's
        /// calls: its value is not promised (the spec's <i>The arithmetic</i>); that it throws nothing, in Debug with
        /// overflow checked and in Release, is.</summary>
        [TestCaseSource(nameof(Configurations))]
        public void EveryConfigurationAtAnExtremeCoordinateThrowsNothing(NoiseType noise, FractalType fractal, Rotation3D rotation) =>
            NothingThrownAtTheExtremes(new Sampler(new NoiseParams { NoiseType = noise, FractalType = fractal, Rotation3D = rotation }));

        private static IEnumerable<TestCaseData> CellularConfigurations() =>
            from distance in Enum.GetValues(typeof(CellularDistance)).Cast<CellularDistance>()
            from ret in Enum.GetValues(typeof(CellularReturn)).Cast<CellularReturn>()
            select new TestCaseData(distance, ret);

        /// <summary>Every cellular distance and return, Cave and NoiseLookup among them, at an extreme coordinate.</summary>
        [TestCaseSource(nameof(CellularConfigurations))]
        public void EveryCellularDistanceAndReturnAtAnExtremeCoordinateThrowsNothing(CellularDistance distance, CellularReturn ret) =>
            NothingThrownAtTheExtremes(new Sampler(new NoiseParams
            {
                NoiseType = NoiseType.Cellular,
                CellularDistance = distance,
                CellularReturn = ret,
            }));

        private static IEnumerable<TestCaseData> WarpConfigurations() =>
            from warp in V(DomainWarpType.OpenSimplex2, DomainWarpType.OpenSimplex2Reduced, DomainWarpType.BasicGrid)
            from fractal in V(FractalType.None, FractalType.DomainWarpProgressive, FractalType.DomainWarpIndependent)
            select new TestCaseData(warp, fractal);

        /// <summary>Every warp type and warp fractal at an extreme coordinate, through the point path and through
        /// <c>WarpPoints(2D)</c>.</summary>
        [TestCaseSource(nameof(WarpConfigurations))]
        public void EveryWarpTypeAndFractalAtAnExtremeCoordinateThrowsNothing(DomainWarpType warp, FractalType fractal)
        {
            var s = new Sampler(new NoiseParams { DomainWarp = warp, FractalType = fractal });
            NothingThrownAtTheExtremes(s);
            foreach (double v in Extremes)
            {
                float f = (float)v;
                Assert.DoesNotThrow(() => s.WarpPoints(V(f), Half, Half), $"WarpPoints x = {v}");
                Assert.DoesNotThrow(() => s.WarpPoints(Half, V(f), Half), $"WarpPoints y = {v}");
                Assert.DoesNotThrow(() => s.WarpPoints(Half, Half, V(f)), $"WarpPoints z = {v}");
                Assert.DoesNotThrow(() => s.WarpPoints(V(f), V(f), V(f)), $"WarpPoints all = {v}");
                Assert.DoesNotThrow(() => s.WarpPoints2D(V(f), Half), $"WarpPoints2D x = {v}");
                Assert.DoesNotThrow(() => s.WarpPoints2D(Half, V(f)), $"WarpPoints2D y = {v}");
                Assert.DoesNotThrow(() => s.WarpPoints2D(V(f), V(f)), $"WarpPoints2D both = {v}");
            }
        }

        /// <summary>Every perturb type, over the default fractal, at an extreme coordinate.</summary>
        [TestCase(PerturbType.Gradient)]
        [TestCase(PerturbType.GradientFractal)]
        [TestCase(PerturbType.Normalise)]
        [TestCase(PerturbType.GradientNormalise)]
        [TestCase(PerturbType.GradientFractalNormalise)]
        public void EveryPerturbTypeAtAnExtremeCoordinateThrowsNothing(PerturbType perturb) =>
            NothingThrownAtTheExtremes(new Sampler(new NoiseParams { Perturb = perturb }));

        /// <summary>The sampler's 3D and 2D calls at each of <see cref="Extremes"/>, on each axis and all at once.</summary>
        private static void NothingThrownAtTheExtremes(Sampler s)
        {
            var output = new float[1];
            foreach (double v in Extremes)
            {
                float f = (float)v;
                Assert.DoesNotThrow(() => s.Sample(v, 0.5, 0.25), $"3D x = {v}");
                Assert.DoesNotThrow(() => s.Sample(0.5, v, 0.25), $"3D y = {v}");
                Assert.DoesNotThrow(() => s.Sample(0.5, 0.25, v), $"3D z = {v}");
                Assert.DoesNotThrow(() => s.Sample(v, v, v), $"3D all = {v}");
                Assert.DoesNotThrow(() => s.SamplePoints2D(new[] { f }, Half, output), $"2D x = {v}");
                Assert.DoesNotThrow(() => s.SamplePoints2D(Half, new[] { f }, output), $"2D y = {v}");
                Assert.DoesNotThrow(() => s.SamplePoints2D(new[] { f }, new[] { f }, output), $"2D both = {v}");
            }
        }

        /// <summary>Where the Rust debug build's overflow check fired: <c>x_nsign * PRIME_X</c>, at a coordinate whose
        /// lattice integer is far past <c>int</c>.</summary>
        [TestCaseSource(nameof(Extremes))]
        public void OpenSimplex2In3DAtAnExtremeCoordinateThrowsNothing(double v)
        {
            Assert.DoesNotThrow(() => Noise.OpenSimplex2In3D(1337, v, 0.5, 0.25), "x");
            Assert.DoesNotThrow(() => Noise.OpenSimplex2In3D(1337, 0.5, v, 0.25), "y");
            Assert.DoesNotThrow(() => Noise.OpenSimplex2In3D(1337, 0.5, 0.25, v), "z");
            Assert.DoesNotThrow(() => Noise.OpenSimplex2In3D(1337, v, v, v), "all three");
        }

        private static readonly Lazy<Vectors> TheVectors = new Lazy<Vectors>(() => Vectors.Load(Vectors.Folder));

        private static IEnumerable<string> PortedHogCases()
        {
            Vectors vectors = TheVectors.Value;
            return vectors.Cases
                .Where(c => c.Set == "hog" && Compare.Run(c, vectors.PointSets[c.PointSet]).Kind == VerdictKind.Pass)
                .Select(c => c.Id);
        }

        /// <summary>One sampler shared by eight threads, each sampling the case's points in its own order, 20 rounds,
        /// gives the single-threaded bits, which are the file's: the sampler holds nothing a call changes.</summary>
        [TestCaseSource(nameof(PortedHogCases))]
        public void EightThreadsSharingOneSamplerGiveTheSingleThreadedBits(string id)
        {
            Case c = TheVectors.Value.Cases.Single(v => v.Id == id);
            PointSet ps = TheVectors.Value.PointSets[c.PointSet];
            var sampler = new Sampler(c.Params);
            int[] want = Bits(c.Values);
            var misses = new ConcurrentBag<string>();
            const int threads = 8;
            using var start = new Barrier(threads);
            var workers = Enumerable.Range(0, threads).Select(t => new Thread(() =>
            {
                start.SignalAndWait();
                var random = new Random(t);
                for (int round = 0; round < 20; round++)
                {
                    float[] ours = ps.From != null ? Compare.Sample(c, ps, sampler) : Shuffled(c, sampler, ps, random);
                    int[] got = Bits(ours);
                    if (!got.SequenceEqual(want))
                    {
                        misses.Add($"thread {t}, round {round}");
                        return;
                    }
                }
            })).ToList();
            workers.ForEach(w => w.Start());
            workers.ForEach(w => w.Join());
            Assert.That(misses, Is.Empty, c.Id);
        }

        /// <summary>The case's values over its point set, sampled in an order of <paramref name="random"/>'s and put back
        /// in the file's: a warp case's through <c>WarpPoints(2D)</c>, its <c>dims</c> values a point moved together.</summary>
        private static float[] Shuffled(Case c, Sampler sampler, PointSet ps, Random random)
        {
            int[] order = Enumerable.Range(0, ps.Count).OrderBy(_ => random.Next()).ToArray();
            float[][] axes = ps.Axes.Select(a => order.Select(i => a[i]).ToArray()).ToArray();
            bool warp = c.Output == "warp";
            int width = warp ? ps.Dims : 1;
            var sampled = new float[ps.Count * width];
            if (warp)
            {
                if (ps.Dims == 3)
                {
                    sampler.WarpPoints(axes[0], axes[1], axes[2], sampled);
                }
                else
                {
                    sampler.WarpPoints2D(axes[0], axes[1], sampled);
                }
            }
            else if (ps.Dims == 3)
            {
                sampler.SamplePoints(axes[0], axes[1], axes[2], sampled);
            }
            else
            {
                sampler.SamplePoints2D(axes[0], axes[1], sampled);
            }
            var output = new float[sampled.Length];
            for (int i = 0; i < order.Length; i++)
            {
                Array.Copy(sampled, i * width, output, order[i] * width, width);
            }
            return output;
        }
    }
}
