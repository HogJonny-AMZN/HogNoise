// Every case in vectors/ (the spec's *The proof*): a hog case bit for bit, an original case by its rule, and a case the
// library refuses allowed only for a capability Pending.cs lists. Writes one line per failure and a count per verdict.
using System.Linq;
using HogNoise.Tests.Common;
using NUnit.Framework;

namespace HogNoise.Tests
{
    public class VectorsTests
    {
        [Test]
        public void EveryCaseInTheVectorsPassesItsRuleOrIsPending()
        {
            // Load checks every file's sha256 against vectors/manifest.json before reading it
            Vectors vectors = Vectors.Load(Vectors.Folder);
            var results = vectors.Cases
                .Select(c => (c.Id, Compare.Run(c, vectors.PointSets[c.PointSet])))
                .ToList();
            Summary summary = Capabilities.Summarise(results, Pending.Entries);
            foreach (string failure in summary.Failures)
            {
                TestContext.WriteLine($"FAIL {failure}");
            }
            TestContext.WriteLine($"vectors: {results.Count} cases: {summary.Line()}");
            Assert.That(
                summary.Failures,
                Is.Empty,
                $"{summary.Failures.Count} failures; the first: {summary.Failures.FirstOrDefault()}");
        }
    }
}
