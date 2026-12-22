// The repository's root, as the tests find it: the folder holding global.json and vectors/manifest.json.
using System.IO;
using HogNoise.Tests.Common;
using NUnit.Framework;

namespace HogNoise.Tests
{
    public class RepositoryTests
    {
        [Test]
        public void TheRootHoldsGlobalJsonAndTheVectorsManifest()
        {
            string root = Repository.Root;
            Assert.That(File.Exists(Path.Combine(root, "global.json")), Is.True, root);
            Assert.That(File.Exists(Path.Combine(root, "vectors", "manifest.json")), Is.True, root);
            Assert.That(File.Exists(Path.Combine(root, "packages", "csharp", "HogNoise", "src", "HogNoise.csproj")), Is.True, root);
        }

        [Test]
        public void AFolderWithNoRootAboveItIsRefusedNamingBothMarkers()
        {
            string start = Path.GetPathRoot(Path.GetTempPath())!;
            var e = Assert.Throws<DirectoryNotFoundException>(() => Repository.Find(start));
            Assert.That(e!.Message, Does.Contain("global.json").And.Contain("manifest.json").And.Contain(start));
        }
    }
}
