// What each case needs, by the pending list's names, and the pending list's judging of a run (the spec's S8), as the
// Rust harness's capabilities, refused and summarise judge them.
using System.Collections.Generic;
using System.Linq;

namespace HogNoise.Tests.Common
{
    /// <summary>A run's counts per verdict and its failures, the pending list's two among them.</summary>
    internal sealed class Summary
    {
        internal int Pass { get; set; }
        internal int Fail { get; set; }
        internal int Advisory { get; set; }
        internal int Unsupported { get; set; }
        internal List<string> Failures { get; } = new List<string>();

        internal string Line() => $"{Pass} pass, {Fail} fail, {Advisory} advisory, {Unsupported} unsupported";
    }

    /// <summary>The capabilities a case needs, and the pending list's judging.</summary>
    internal static class Capabilities
    {
        /// <summary>The capabilities a case needs, by the pending list's names, in the order noise, fractal (none for
        /// <c>NONE</c>), <c>warp</c>, <c>perturb</c>, and its output when it is not <c>noise</c>.</summary>
        internal static IReadOnlyList<string> Of(Case c)
        {
            NoiseParams p = c.Params;
            var needs = new List<string> { $"noise:{p.NoiseType.Name()}" };
            if (p.FractalType != FractalType.None)
            {
                needs.Add($"fractal:{p.FractalType.Name()}");
            }
            if (p.DomainWarp != DomainWarpType.None)
            {
                needs.Add("warp");
            }
            if (p.Perturb != PerturbType.None)
            {
                needs.Add("perturb");
            }
            if (c.Output != "noise")
            {
                needs.Add($"output:{c.Output}");
            }
            return needs;
        }

        /// <summary>A refusal judged by the harness, not by the library: each name given must be one the case needs
        /// (<see cref="Of"/>), so a wrong refusal fails rather than hiding a case behind an entry the pending list
        /// has.</summary>
        internal static Verdict Refused(Case c, IReadOnlyList<string> names)
        {
            IReadOnlyList<string> needs = Of(c);
            string? wrong = names.FirstOrDefault(n => !needs.Contains(n));
            return wrong != null ? Verdict.Fail($"refused for {wrong}, which it does not need") : Verdict.Unsupported(names);
        }

        /// <summary>Count the verdicts and list every failure: a failed case; an unsupported one refused for a
        /// capability <paramref name="pending"/> does not list, or for none; and an entry of
        /// <paramref name="pending"/> no case is refused for (stale), so the list can only shrink.</summary>
        internal static Summary Summarise(IEnumerable<(string Id, Verdict Verdict)> results, IReadOnlyList<string> pending)
        {
            var summary = new Summary();
            var refusedFor = new HashSet<string>(System.StringComparer.Ordinal);
            foreach ((string id, Verdict verdict) in results)
            {
                switch (verdict.Kind)
                {
                    case VerdictKind.Pass:
                        summary.Pass++;
                        break;
                    case VerdictKind.Advisory:
                        summary.Advisory++;
                        break;
                    case VerdictKind.Fail:
                        summary.Fail++;
                        summary.Failures.Add($"{id}: {verdict.Message}");
                        break;
                    default:
                        summary.Unsupported++;
                        if (verdict.Names.Count == 0)
                        {
                            summary.Failures.Add($"{id}: refused as unsupported, naming no capability");
                        }
                        foreach (string name in verdict.Names)
                        {
                            refusedFor.Add(name);
                            if (!pending.Contains(name))
                            {
                                summary.Failures.Add($"{id}: refused for {name}, which Pending.cs does not list");
                            }
                        }
                        break;
                }
            }
            foreach (string entry in pending.Where(e => !refusedFor.Contains(e)))
            {
                summary.Failures.Add($"Pending.cs lists {entry}, and no case is refused for it: remove it");
            }
            return summary;
        }
    }
}
