// The compare rules (vectors/README.md, *How a case is compared*), as hog_noise.conformance judges a case and the Rust
// harness ports it, and the call each case is sampled through (the spec's *The proof*).
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text.Json;

namespace HogNoise.Tests.Common
{
    /// <summary>What a case's verdict is.</summary>
    internal enum VerdictKind
    {
        Pass,
        Fail,
        Advisory,
        Unsupported,
    }

    /// <summary>One case's outcome; an unsupported one carries the capabilities it was refused for.</summary>
    internal sealed class Verdict
    {
        private Verdict(VerdictKind kind, string message, IReadOnlyList<string> names)
        {
            Kind = kind;
            Message = message;
            Names = names;
        }

        internal VerdictKind Kind { get; }
        internal string Message { get; }
        internal IReadOnlyList<string> Names { get; }

        internal static Verdict Pass() => new Verdict(VerdictKind.Pass, "", Array.Empty<string>());
        internal static Verdict Fail(string why) => new Verdict(VerdictKind.Fail, why, Array.Empty<string>());
        internal static Verdict Advisory(string note) => new Verdict(VerdictKind.Advisory, note, Array.Empty<string>());
        internal static Verdict Unsupported(IReadOnlyList<string> names) =>
            new Verdict(VerdictKind.Unsupported, string.Join(", ", names), names);

        public override string ToString() => $"{Kind}: {Message}";
    }

    /// <summary>The compare rules and the call each case takes.</summary>
    internal static class Compare
    {
        /// <summary>The outputs this build has a call for; a case with another is refused by the harness as
        /// <c>output:&lt;name&gt;</c>, before <c>new Sampler</c> (increment 1's plan, Q2).</summary>
        internal static readonly string[] OutputsPorted = { "noise", "warp" };

        /// <summary>Sample one case with the library and judge it. The output is checked first, then <c>new
        /// Sampler</c>: a case refused is judged by every name of both (<see cref="Capabilities.Refused"/>); one refused
        /// as invalid fails.</summary>
        internal static Verdict Run(Case c, PointSet ps)
        {
            var names = new List<string>();
            if (Array.IndexOf(OutputsPorted, c.Output) < 0)
            {
                names.Add($"output:{c.Output}");
            }
            Sampler? sampler = null;
            try
            {
                sampler = new Sampler(c.Params);
            }
            catch (NoiseParamsException e) when (e.Kind == ParamsErrorKind.Unsupported)
            {
                names.AddRange(e.Unported);
                return Capabilities.Refused(c, names);
            }
            catch (NoiseParamsException e)
            {
                return Verdict.Fail($"refused as invalid: {e.Message}");
            }
            if (names.Count > 0)
            {
                return Capabilities.Refused(c, names);
            }
            float[] ours;
            try
            {
                ours = Sample(c, ps, sampler);
            }
            catch (ArgumentException e)
            {
                return Verdict.Fail(e.Message);
            }
            return Judge(c, ps, ours);
        }

        /// <summary>The library's values for a case: a warp case's through <c>WarpPoints</c> or <c>WarpPoints2D</c> by its
        /// point set's dimensions, <c>dims</c> a point, row-major, on its axes whether or not they come from a grid, as
        /// the Rust harness's; a noise case's through <c>SampleGrid</c> when its point set has a grid, reordered when
        /// the grid's order is <c>F</c>, else <c>SamplePoints</c> or <c>SamplePoints2D</c>.</summary>
        internal static float[] Sample(Case c, PointSet ps, Sampler sampler)
        {
            float[][] a = ps.Axes;
            if (c.Output == "warp")
            {
                return ps.Dims == 3 ? sampler.WarpPoints(a[0], a[1], a[2]) : sampler.WarpPoints2D(a[0], a[1]);
            }
            if (ps.From is Grid g)
            {
                float[] cOrder = sampler.SampleGrid(
                    (g.Start[0], g.Start[1], g.Start[2]),
                    (g.Shape[0], g.Shape[1], g.Shape[2]),
                    (g.Scales[0], g.Scales[1], g.Scales[2]));
                return g.Order == 'F' ? FortranOrder(cOrder, g.Shape) : cOrder;
            }
            var output = new float[ps.Count];
            if (ps.Dims == 3)
            {
                sampler.SamplePoints(a[0], a[1], a[2], output);
            }
            else
            {
                sampler.SamplePoints2D(a[0], a[1], output);
            }
            return output;
        }

        /// <summary>A C-order grid's values raveled in Fortran order, as numpy's <c>ravel(order="F")</c>.</summary>
        internal static float[] FortranOrder(float[] cOrder, int[] shape)
        {
            int nx = shape[0];
            int ny = shape[1];
            int nz = shape[2];
            var output = new List<float>(cOrder.Length);
            for (int k = 0; k < nz; k++)
            {
                for (int j = 0; j < ny; j++)
                {
                    for (int i = 0; i < nx; i++)
                    {
                        output.Add(cOrder[(((i * ny) + j) * nz) + k]);
                    }
                }
            }
            return output.ToArray();
        }

        /// <summary>Judge <paramref name="ours"/> against a case as <c>vectors/README.md</c> says: a hog case bit for
        /// bit; an original case by its rule. A malformed rule fails, naming what is wrong with it.</summary>
        internal static Verdict Judge(Case c, PointSet ps, float[] ours)
        {
            try
            {
                return JudgeChecked(c, ps, ours);
            }
            catch (InvalidDataException e)
            {
                return Verdict.Fail(e.Message);
            }
        }

        private static string Show(double v) => v.ToString("G9", CultureInfo.InvariantCulture);

        private static string Fixed(double v, int places) => v.ToString("F" + places.ToString(CultureInfo.InvariantCulture), CultureInfo.InvariantCulture);

        /// <summary>Rust's <c>f64::max</c>: the larger, the other when one is NaN.</summary>
        private static double MaxOf(double a, double b) => double.IsNaN(a) ? b : (double.IsNaN(b) ? a : (b > a ? b : a));

        /// <summary>Rust's <c>f64::min</c>: the smaller, the other when one is NaN.</summary>
        private static double MinOf(double a, double b) => double.IsNaN(a) ? b : (double.IsNaN(b) ? a : (b < a ? b : a));

        private static double Mean(double[] v) => v.Sum() / v.Length;

        /// <summary>numpy's <c>std</c>: the population standard deviation.</summary>
        private static double Std(double[] v)
        {
            double m = Mean(v);
            return Math.Sqrt(v.Select(x => (x - m) * (x - m)).Sum() / v.Length);
        }

        /// <summary><c>hog_noise.compare.compare_values</c>' correlation: Pearson's, or 1 for two identical constant
        /// arrays and 0 for any other pair with a constant one.</summary>
        private static double Correlation(double[] a, double[] b, double maxAbs)
        {
            double sa = Std(a);
            double sb = Std(b);
            if (sa == 0.0 || sb == 0.0)
            {
                return maxAbs == 0.0 ? 1.0 : 0.0;
            }
            double ma = Mean(a);
            double mb = Mean(b);
            double cov = a.Zip(b, (x, y) => (x - ma) * (y - mb)).Sum() / a.Length;
            double r = cov / (sa * sb);
            return r < -1.0 ? -1.0 : (r > 1.0 ? 1.0 : r);
        }

        private static InvalidDataException Malformed(string what) => new InvalidDataException($"malformed rule: {what}");

        /// <summary>A rule's number, or the reason it is malformed.</summary>
        private static double Number(JsonElement rule, string key, string name)
        {
            if (rule.ValueKind == JsonValueKind.Object && rule.TryGetProperty(key, out JsonElement v)
                && v.ValueKind == JsonValueKind.Number)
            {
                return v.GetDouble();
            }
            throw Malformed($"{name} is not a number");
        }

        /// <summary>A rule's optional number: absent is null, present and not a number is malformed.</summary>
        private static double? Optional(JsonElement rule, string key) =>
            rule.TryGetProperty(key, out _) ? Number(rule, key, key) : (double?)null;

        /// <summary>A rule's optional pair of numbers, or the reason it is malformed.</summary>
        private static (double Lo, double Hi)? Pair(JsonElement rule, string key)
        {
            if (!rule.TryGetProperty(key, out JsonElement v))
            {
                return null;
            }
            if (v.ValueKind != JsonValueKind.Array || v.GetArrayLength() != 2
                || v.EnumerateArray().Any(e => e.ValueKind != JsonValueKind.Number))
            {
                throw Malformed($"{key} is not two numbers");
            }
            return (v[0].GetDouble(), v[1].GetDouble());
        }

        /// <summary>Each point's allowance under a bound: <c>scale</c>, or with <c>coordinate_scaled</c>
        /// <c>scale * max(1, max |axis| * |frequency|)</c>.</summary>
        private static double[] Allowances(JsonElement rule, string name, double frequency, PointSet ps)
        {
            double scale = Number(rule, "scale", $"{name}.scale");
            bool scaled = rule.TryGetProperty("coordinate_scaled", out JsonElement s) && s.ValueKind == JsonValueKind.True;
            var allowed = new double[ps.Count];
            for (int i = 0; i < ps.Count; i++)
            {
                if (!scaled)
                {
                    allowed[i] = scale;
                    continue;
                }
                double magnitude = 0.0;
                foreach (float[] axis in ps.Axes)
                {
                    magnitude = MaxOf(magnitude, Math.Abs((double)axis[i]));
                }
                allowed[i] = scale * MaxOf(magnitude * Math.Abs(frequency), 1.0);
            }
            return allowed;
        }

        /// <summary>Where value <paramref name="i"/> is: its point, and its component when a point has
        /// <paramref name="width"/> of them.</summary>
        private static string At(int i, int width) =>
            width > 1 ? $"point {i / width}, component {i % width}" : $"point {i}";

        private static Verdict JudgeChecked(Case c, PointSet ps, float[] ours)
        {
            if (ours.Length != c.Values.Length)
            {
                return Verdict.Fail($"{ours.Length} values, expected {c.Values.Length}");
            }
            double[] a = ours.Select(v => (double)v).ToArray();
            double[] r = c.Values.Select(v => (double)v).ToArray();
            int width = ours.Length / (ps.Count < 1 ? 1 : ps.Count);
            // Each point's difference: the largest of its components for a warp or a gradient, NaN when any is
            var diff = new double[ps.Count];
            for (int i = 0; i < ps.Count; i++)
            {
                double m = 0.0;
                for (int k = 0; k < width; k++)
                {
                    double d = Math.Abs(a[(i * width) + k] - r[(i * width) + k]);
                    // Once NaN, it stays: nothing is greater than NaN
                    m = d > m || double.IsNaN(d) ? d : m;
                }
                diff[i] = m;
            }
            double maxAbs = diff.Aggregate(0.0, MaxOf);
            if (c.Set == "hog")
            {
                var off = Enumerable.Range(0, ours.Length)
                    .Where(i => BitConverter.SingleToInt32Bits(ours[i]) != BitConverter.SingleToInt32Bits(c.Values[i]))
                    .ToList();
                if (off.Count == 0)
                {
                    return Verdict.Pass();
                }
                int first = off[0];
                return Verdict.Fail(
                    $"{off.Count} of {ours.Length} values differ in their bits; the first, at {At(first, width)}, is " +
                    $"{Show(ours[first])}, the file's {Show(c.Values[first])}");
            }
            JsonElement rule = c.Compare;
            var failures = new List<string>();
            string kind = rule.GetProperty("kind").GetString()!;
            if (kind == "points")
            {
                double frequency = c.Params.Frequency;
                JsonElement bound = rule.TryGetProperty("bound", out JsonElement b) ? b : default;
                double[] allowed = Allowances(bound, "bound", frequency, ps);
                var past = Enumerable.Range(0, diff.Length).Where(i => !(diff[i] <= allowed[i])).ToList();
                if (past.Count > 0)
                {
                    int i = past[0];
                    failures.Add(
                        $"{past.Count} of {diff.Length} points past the bound; the first, point {i}, is off by " +
                        $"{Show(diff[i])} against {Show(allowed[i])}");
                }
                if (Optional(rule, "min_correlation") is double min)
                {
                    double corr = Correlation(a, r, maxAbs);
                    if (!(corr >= min))
                    {
                        failures.Add($"correlation {Fixed(corr, 6)} below {Show(min)}");
                    }
                }
                if (rule.TryGetProperty("within", out JsonElement within))
                {
                    double[] tight = Allowances(within, "within", frequency, ps);
                    double want = Number(within, "fraction", "within.fraction");
                    int pastTight = Enumerable.Range(0, diff.Length).Count(i => !(diff[i] <= tight[i]));
                    double fraction = 1.0 - ((double)pastTight / diff.Length);
                    if (!(fraction >= want))
                    {
                        failures.Add(
                            $"{pastTight} of {diff.Length} points past the tight bound {within.GetProperty("scale").GetRawText()} " +
                            $"({Fixed(fraction, 6)} within), below a fraction of {Show(want)}");
                    }
                }
            }
            else if (kind == "shape")
            {
                if (rule.TryGetProperty("finite", out JsonElement finite) && finite.ValueKind == JsonValueKind.True
                    && !a.All(double.IsFinite))
                {
                    failures.Add("not finite");
                }
                if (Pair(rule, "range") is (double lo, double hi))
                {
                    double min = a.Aggregate(double.PositiveInfinity, MinOf);
                    double max = a.Aggregate(double.NegativeInfinity, MaxOf);
                    if (!(min >= lo && max <= hi))
                    {
                        failures.Add($"range [{Fixed(min, 4)}, {Fixed(max, 4)}] outside [{Show(lo)}, {Show(hi)}]");
                    }
                }
                if (Optional(rule, "mean_within") is double meanWithin && !(Math.Abs(Mean(a) - Mean(r)) <= meanWithin))
                {
                    failures.Add($"mean {Fixed(Mean(a), 4)} vs {Fixed(Mean(r), 4)}");
                }
                if (Optional(rule, "std_within") is double stdWithin && !(Math.Abs(Std(a) - Std(r)) <= stdWithin))
                {
                    failures.Add($"std {Fixed(Std(a), 4)} vs {Fixed(Std(r), 4)}");
                }
                if (Pair(rule, "std_ratio") is (double rlo, double rhi))
                {
                    double ratio = Std(a) / MaxOf(Std(r), 1e-6);
                    if (!(rlo <= ratio && ratio <= rhi))
                    {
                        failures.Add($"std ratio {Fixed(ratio, 3)} outside [{Show(rlo)}, {Show(rhi)}]");
                    }
                }
            }
            else
            {
                return Verdict.Advisory(
                    $"max abs {maxAbs.ToString("0.00e+0", CultureInfo.InvariantCulture)}, " +
                    $"correlation {Fixed(Correlation(a, r, maxAbs), 6)}");
            }
            return failures.Count == 0 ? Verdict.Pass() : Verdict.Fail(string.Join("; ", failures));
        }
    }
}
