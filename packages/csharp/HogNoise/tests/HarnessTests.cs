// The proof's own harness, proven before it judges the library (increment 1's plan, Task 4), as the Rust crate's
// tests/harness.rs proves its own: the vectors reader's refusals, the capabilities a case needs, each compare rule on
// made-up data, and the pending list's two failures.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using HogNoise.Tests.Common;
using NUnit.Framework;

namespace HogNoise.Tests
{
    public class HarnessTests
    {
        private const string Template =
            "{\"format\": 2, " +
            "\"point_sets\": {\"two\": {\"dims\": 2, \"count\": 2, \"axes\": [\"points/x.f32\", \"points/y.f32\"]}}, " +
            "\"cases\": [{\"id\": \"hog/x/a/two\", \"set\": \"hog\", \"params\": {\"noise_type\": \"VALUE\"}, " +
            "\"point_set\": \"two\", \"output\": \"noise\", \"file\": \"hog/a.f32\", " +
            "\"compare\": {\"kind\": \"points\", \"bound\": {\"scale\": 0.0}}}]}";

        /// <summary>A fresh folder under the system's temporary one, removed when disposed.</summary>
        private sealed class Folder : IDisposable
        {
            internal Folder(string name)
            {
                Root = Path.Combine(Path.GetTempPath(), $"hog-noise-harness-{Environment.ProcessId}-{name}");
                if (Directory.Exists(Root))
                {
                    Directory.Delete(Root, true);
                }
                Directory.CreateDirectory(Root);
            }

            internal string Root { get; }

            public void Dispose()
            {
                try
                {
                    Directory.Delete(Root, true);
                }
                catch (IOException)
                {
                    // A folder left under the temporary one is no test's failure
                }
            }
        }

        /// <summary>The values given, as an array: what a test passes where a constant array would be (CA1861).</summary>
        private static T[] V<T>(params T[] values) => values;

        private static byte[] Bytes(params float[] values) => values.SelectMany(BitConverter.GetBytes).ToArray();

        private static JsonElement Rule(string json) => Json.Parse(Encoding.UTF8.GetBytes(json));

        /// <summary>A vectors folder of one 2D point set of two points and one hog case on it; <paramref name="edit"/>
        /// changes the manifest first.</summary>
        private static Folder Fixture(string name, Action<JsonObject> edit)
        {
            var folder = new Folder(name);
            var files = new (string Rel, float[] Values)[]
            {
                ("points/x.f32", V(1.0f, 2.0f)),
                ("points/y.f32", V(3.0f, 4.0f)),
                ("hog/a.f32", V(0.25f, -0.5f)),
            };
            var digests = new JsonObject();
            foreach ((string rel, float[] values) in files)
            {
                string path = Path.Combine(folder.Root, rel);
                Directory.CreateDirectory(Path.GetDirectoryName(path)!);
                File.WriteAllBytes(path, Bytes(values));
                digests[rel] = PortSpec.Sha256(Bytes(values));
            }
            var manifest = (JsonObject)JsonNode.Parse(Template)!;
            manifest["files"] = digests;
            edit(manifest);
            File.WriteAllText(Path.Combine(folder.Root, "manifest.json"), manifest.ToJsonString());
            return folder;
        }

        private static JsonObject FirstCase(JsonObject m) => (JsonObject)m["cases"]![0]!;

        private static string Refusal(string root)
        {
            var e = Assert.Throws<InvalidDataException>(() => Vectors.Load(root), $"{root}: loaded, expected a refusal");
            return e!.Message;
        }

        [Test]
        public void TheFixtureLoadsSoEachRefusalBelowIsItsOneChange()
        {
            using Folder folder = Fixture("good", _ => { });
            Vectors vectors = Vectors.Load(folder.Root);
            Assert.That(vectors.Cases, Has.Count.EqualTo(1));
            Assert.That(vectors.Cases[0].Values, Is.EqualTo(V(0.25f, -0.5f)));
            Assert.That(vectors.PointSets["two"].Axes, Is.EqualTo(V(V(1.0f, 2.0f), V(3.0f, 4.0f))));
            Assert.That(vectors.Cases[0].Params.NoiseType, Is.EqualTo(NoiseType.Value));
        }

        [Test]
        public void AManifestOfAnotherFormatIsRefused()
        {
            using Folder folder = Fixture("format", m => m["format"] = 1);
            Assert.That(Refusal(folder.Root), Does.Contain("manifest format 1, this reads 2"));
        }

        [Test]
        public void AFileWhoseSha256DiffersIsRefusedByName()
        {
            using Folder folder = Fixture("sha", _ => { });
            File.WriteAllBytes(Path.Combine(folder.Root, "hog/a.f32"), Bytes(0.25f, -0.75f));
            Assert.That(Refusal(folder.Root), Is.EqualTo("hog/x/a/two: hog/a.f32: its sha256 does not match the manifest"));
        }

        [Test]
        public void AMissingFileIsMissingNotAMismatch()
        {
            using Folder folder = Fixture("missing", _ => { });
            File.Delete(Path.Combine(folder.Root, "hog/a.f32"));
            Assert.That(Refusal(folder.Root), Is.EqualTo("hog/x/a/two: hog/a.f32: missing"));
        }

        [TestCase("../a.f32")]
        [TestCase("hog/../../a.f32")]
        [TestCase("/etc/a.f32")]
        [TestCase("C:/a.f32")]
        [TestCase("hog\\a.f32")]
        [TestCase("hog/a.f32:stream")]
        [TestCase("")]
        public void APathThatLeavesTheFolderIsRefusedBeforeUse(string rel)
        {
            using Folder folder = Fixture("leaves", m =>
            {
                FirstCase(m)["file"] = rel;
                var files = (JsonObject)m["files"]!;
                files[rel] = files["hog/a.f32"]!.GetValue<string>();
            });
            Assert.That(Refusal(folder.Root), Does.Contain("stays inside the folder"), rel);
        }

        [Test]
        public void AFileWithNoDigestIsRefused()
        {
            using Folder folder = Fixture("nodigest", m => ((JsonObject)m["files"]!).Remove("hog/a.f32"));
            Assert.That(
                Refusal(folder.Root),
                Is.EqualTo("hog/x/a/two: hog/a.f32 is named in the manifest but has no digest in files"));
        }

        [Test]
        public void AnUnreadableFileIsNotReportedMissing()
        {
            using Folder folder = Fixture("unreadable", _ => { });
            string path = Path.Combine(folder.Root, "hog/a.f32");
            File.Delete(path);
            Directory.CreateDirectory(path); // a folder where the file should be: unreadable on every system
            Assert.That(Refusal(folder.Root), Does.StartWith("hog/x/a/two: hog/a.f32: cannot be read ("));
        }

        [Test]
        public void AFileOfTheWrongLengthIsRefusedThoughItsDigestMatches()
        {
            using Folder folder = Fixture("length", m => m["files"]!["hog/a.f32"] = PortSpec.Sha256(Bytes(0.25f)));
            File.WriteAllBytes(Path.Combine(folder.Root, "hog/a.f32"), Bytes(0.25f));
            Assert.That(Refusal(folder.Root), Is.EqualTo("hog/x/a/two: hog/a.f32: 1 float32 values, expected 2"));
        }

        [Test]
        public void AManifestThatIsAbsentOrNotJsonIsRefused()
        {
            using Folder folder = Fixture("notjson", _ => { });
            string manifest = Path.Combine(folder.Root, "manifest.json");
            File.WriteAllText(manifest, "{\"format\": 2,");
            Assert.That(Refusal(folder.Root), Does.Contain("manifest.json: not JSON ("));
            File.Delete(manifest);
            Assert.That(Refusal(folder.Root), Does.Contain("manifest.json: cannot be read ("));
        }

        [Test]
        public void AMalformedManifestIsRefusedNamingWhatIsWrong()
        {
            using (Folder folder = Fixture("nofiles", m => m.Remove("files")))
            {
                Assert.That(Refusal(folder.Root), Is.EqualTo("the manifest's 'files' is not an object"));
            }
            using (Folder folder = Fixture("nocases", m => m["cases"] = 3))
            {
                Assert.That(Refusal(folder.Root), Is.EqualTo("the manifest's 'cases' is not a list"));
            }
            using (Folder folder = Fixture("dims", m => m["point_sets"]!["two"]!["dims"] = 4))
            {
                Assert.That(
                    Refusal(folder.Root),
                    Is.EqualTo("point set two: dims is 4; a point set is 2 or 3 dimensional"));
            }
            using (Folder folder = Fixture("count", m => m["point_sets"]!["two"]!["count"] = 2.5))
            {
                Assert.That(Refusal(folder.Root), Is.EqualTo("point set two: count is 2.5, not a positive integer"));
            }
            using (Folder folder = Fixture("pointset", m => FirstCase(m)["point_set"] = "three"))
            {
                Assert.That(Refusal(folder.Root), Is.EqualTo("hog/x/a/two: unknown point set \"three\""));
            }
            using (Folder folder = Fixture("params", m => FirstCase(m)["params"] = new JsonObject { ["octaves"] = 2.5 }))
            {
                Assert.That(Refusal(folder.Root), Does.StartWith("hog/x/a/two: malformed params ("));
            }
            using (Folder folder = Fixture("duplicate", m => ((JsonArray)m["cases"]!).Add(FirstCase(m).DeepClone())))
            {
                Assert.That(Refusal(folder.Root), Is.EqualTo("duplicate case id hog/x/a/two"));
            }
        }

        [Test]
        public void AMalformedGridIsRefused()
        {
            static Action<JsonObject> From(string json) => m => m["point_sets"]!["two"]!["from"] = JsonNode.Parse(json);
            using (Folder folder = Fixture(
                "grid-good",
                From("{\"start\": [0, 0, 0], \"shape\": [2, 1, 1], \"scales\": [1.0, 1.0, 1.0], \"order\": \"F\"}")))
            {
                Assert.That(Vectors.Load(folder.Root).PointSets["two"].From!.Order, Is.EqualTo('F'));
            }
            var bad = new (string Name, string Json, string Want)[]
            {
                ("product", "{\"start\": [0, 0, 0], \"shape\": [2, 2, 1], \"scales\": [1.0, 1.0, 1.0]}",
                    "point set two: from.shape [2, 2, 1] is not 2 points"),
                ("order", "{\"start\": [0, 0, 0], \"shape\": [2, 1, 1], \"scales\": [1.0, 1.0, 1.0], \"order\": \"A\"}",
                    "point set two: from.order is not 'C' or 'F'"),
                ("two", "{\"start\": [0, 0], \"shape\": [2, 1, 1], \"scales\": [1.0, 1.0, 1.0]}",
                    "point set two: from.start is not three numbers"),
            };
            foreach ((string name, string json, string want) in bad)
            {
                using Folder folder = Fixture($"grid-{name}", From(json));
                Assert.That(Refusal(folder.Root), Is.EqualTo(want), name);
            }
        }

        [Test]
        public void FortranOrderRavelsXFastest()
        {
            // A 2 x 3 x 1 grid in C order: [x][y] = 10x + y
            float[] cOrder = { 0.0f, 1.0f, 2.0f, 10.0f, 11.0f, 12.0f };
            Assert.That(
                Compare.FortranOrder(cOrder, V(2, 3, 1)),
                Is.EqualTo(V(0.0f, 10.0f, 1.0f, 11.0f, 2.0f, 12.0f)));
        }

        /// <summary>A directory link at <paramref name="link"/> to <paramref name="target"/>: a symbolic link, or on
        /// Windows where one needs developer mode or an administrator, a junction, which needs neither. Every system
        /// makes one, so no link test is ever skipped (csharp.md, *Tests*).</summary>
        private static void DirectoryLink(string link, string target)
        {
            bool made = false;
            try
            {
                Directory.CreateSymbolicLink(link, target);
                made = true;
            }
            catch (IOException) when (OperatingSystem.IsWindows())
            {
                // Without the privilege: the junction below
            }
            catch (UnauthorizedAccessException) when (OperatingSystem.IsWindows())
            {
                // Without the privilege: the junction below
            }
            if (made)
            {
                return;
            }
            var start = new ProcessStartInfo("cmd.exe")
            {
                UseShellExecute = false,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
            };
            foreach (string arg in V("/c", "mklink", "/J", link, target))
            {
                start.ArgumentList.Add(arg);
            }
            using Process mklink = Process.Start(start)!;
            string said = mklink.StandardOutput.ReadToEnd() + mklink.StandardError.ReadToEnd();
            mklink.WaitForExit();
            Assert.That(mklink.ExitCode, Is.Zero, $"mklink /J {link} {target}: {said}");
        }

        /// <summary>The fixture with its case read from <paramref name="rel"/>, digest the same as <c>hog/a.f32</c>'s.</summary>
        private static Folder FixtureReading(string name, string rel) => Fixture(name, m =>
        {
            FirstCase(m)["file"] = rel;
            var files = (JsonObject)m["files"]!;
            files[rel] = files["hog/a.f32"]!.GetValue<string>();
        });

        [Test]
        public void ALinkOutOfTheFolderIsRefused()
        {
            using Folder folder = FixtureReading("link", "hog/out/a.f32");
            using var outside = new Folder("link-target");
            File.WriteAllBytes(Path.Combine(outside.Root, "a.f32"), Bytes(0.25f, -0.5f));
            DirectoryLink(Path.Combine(folder.Root, "hog", "out"), outside.Root);
            Assert.That(Refusal(folder.Root), Does.Contain("resolves outside"));
        }

        [Test]
        public void ALinkInsideTheFolderIsFollowed()
        {
            // The control for the test above: the same link, to a folder inside, is read
            using Folder folder = FixtureReading("link-inside", "hog/in/a.f32");
            Directory.CreateDirectory(Path.Combine(folder.Root, "real"));
            File.WriteAllBytes(Path.Combine(folder.Root, "real", "a.f32"), Bytes(0.25f, -0.5f));
            DirectoryLink(Path.Combine(folder.Root, "hog", "in"), Path.Combine(folder.Root, "real"));
            Assert.That(Vectors.Load(folder.Root).Cases[0].Values, Is.EqualTo(V(0.25f, -0.5f)));
        }

        [Test]
        public void ADanglingLinkIsMissing()
        {
            using Folder folder = FixtureReading("link-dangling", "hog/gone/a.f32");
            DirectoryLink(Path.Combine(folder.Root, "hog", "gone"), Path.Combine(folder.Root, "nothing-here"));
            Assert.That(Refusal(folder.Root), Is.EqualTo("hog/x/a/two: hog/gone/a.f32: missing"));
        }

        [Test]
        public void ACyclicLinkIsRefusedNamingThePath()
        {
            using Folder folder = FixtureReading("link-cycle", "hog/one/a.f32");
            DirectoryLink(Path.Combine(folder.Root, "hog", "one"), Path.Combine(folder.Root, "hog", "two"));
            DirectoryLink(Path.Combine(folder.Root, "hog", "two"), Path.Combine(folder.Root, "hog", "one"));
            Assert.That(Refusal(folder.Root), Does.StartWith("hog/x/a/two: \"hog/one/a.f32\": a link that cannot be resolved ("));
        }

        // A device name opens the device, not a file, on Windows, wherever it stands and whatever its extension; a
        // manifest path means the same on every system, so it is refused on every one
        [TestCase("hog/NUL")]
        [TestCase("hog/con.f32")]
        [TestCase("hog/Com1.f32")]
        [TestCase("lpt9/a.f32")]
        [TestCase("hog/aux .f32")]
        [TestCase("hog/CONIN$")]
        [TestCase("hog/conout$.f32")]
        [TestCase("hog/COM¹.f32")]
        [TestCase("hog/lpt³")]
        public void ADeviceNameIsRefusedBeforeUse(string rel)
        {
            using Folder folder = FixtureReading("device", rel);
            Assert.That(Refusal(folder.Root), Does.Contain("names a device"), rel);
        }

        [TestCase("hog/console.f32")]
        [TestCase("hog/com10.f32")]
        [TestCase("hog/nulls.f32")]
        public void ANameThatOnlyStartsLikeADeviceIsAFile(string rel)
        {
            using Folder folder = FixtureReading("not-device", rel);
            File.Copy(Path.Combine(folder.Root, "hog", "a.f32"), Path.Combine(folder.Root, rel.Replace('/', Path.DirectorySeparatorChar)));
            Assert.That(Vectors.Load(folder.Root).Cases[0].Values, Is.EqualTo(V(0.25f, -0.5f)), rel);
        }

        [Test]
        public void TheSpecGuardRefusesAFileWhoseSha256Differs()
        {
            using var folder = new Folder("spec-changed");
            File.WriteAllText(Path.Combine(folder.Root, "manifest.json"), "{\"files\": {\"a.json\": \"" + PortSpec.Sha256(Bytes(1.0f)) + "\"}}");
            File.WriteAllBytes(Path.Combine(folder.Root, "a.json"), Bytes(1.0f));
            Assert.That(PortSpec.Verified(folder.Root, "a.json"), Is.EqualTo(Bytes(1.0f)), "the control: an unchanged file is read");
            File.WriteAllBytes(Path.Combine(folder.Root, "a.json"), Bytes(2.0f));
            var e = Assert.Throws<InvalidDataException>(() => PortSpec.Verified(folder.Root, "a.json"));
            Assert.That(e!.Message, Does.StartWith("spec/a.json: sha256 ").And.Contain("is not spec/manifest.json's"));
        }

        [Test]
        public void TheSpecGuardRefusesAFileTheManifestDoesNotList()
        {
            using var folder = new Folder("spec-unlisted");
            File.WriteAllText(Path.Combine(folder.Root, "manifest.json"), "{\"files\": {}}");
            File.WriteAllBytes(Path.Combine(folder.Root, "a.json"), Bytes(1.0f));
            var e = Assert.Throws<InvalidDataException>(() => PortSpec.Verified(folder.Root, "a.json"));
            Assert.That(e!.Message, Is.EqualTo("spec/a.json: spec/manifest.json lists no sha256 for it"));
        }

        private static Case CaseWith(string output, params (string Key, string Value)[] fields) => new Case
        {
            Id = "test",
            Set = "hog",
            Params = NoiseParams.FromFields(fields.Select(f => new KeyValuePair<string, object?>(f.Key, f.Value))),
            PointSet = "scatter_3d",
            Output = output,
            File = "x.f32",
            Compare = Rule("{\"kind\": \"points\", \"bound\": {\"scale\": 0.0}}"),
            Values = Array.Empty<float>(),
        };

        [Test]
        public void CapabilitiesNameTheNoiseAndEachFeatureACaseNeeds()
        {
            Assert.That(Capabilities.Of(CaseWith("noise", ("noise_type", "VALUE"))), Is.EqualTo(V("noise:VALUE")));
            Assert.That(
                Capabilities.Of(CaseWith("noise", ("noise_type", "PERLIN"), ("fractal_type", "BILLOW"))),
                Is.EqualTo(V("noise:PERLIN", "fractal:BILLOW")));
            Assert.That(
                Capabilities.Of(CaseWith("warp", ("domain_warp", "BASIC_GRID"), ("perturb", "GRADIENT"))),
                Is.EqualTo(V("noise:OPEN_SIMPLEX2", "warp", "perturb", "output:warp")));
            Assert.That(
                Capabilities.Of(CaseWith("gradient", ("noise_type", "CELLULAR"))),
                Is.EqualTo(V("noise:CELLULAR", "output:gradient")));
        }

        private static (Case Case, PointSet Points) OnTwo(string compare, params float[] values)
        {
            Case c = CaseWith("noise", ("noise_type", "VALUE"));
            c.Compare = Rule(compare);
            c.Values = values;
            var ps = new PointSet
            {
                Name = "two",
                Dims = 2,
                Count = 2,
                Axes = V(V(100.0f, 2.0f), V(3.0f, 4.0f)),
            };
            return (c, ps);
        }

        private static void Passes(Verdict verdict, string because = "") =>
            Assert.That(verdict.Kind, Is.EqualTo(VerdictKind.Pass), $"{because} {verdict}");

        private static void Fails(Verdict verdict, string containing, string because = "")
        {
            Assert.That(verdict.Kind, Is.EqualTo(VerdictKind.Fail), $"{because} {verdict}");
            Assert.That(verdict.Message, Does.Contain(containing), because);
        }

        [Test]
        public void AHogCasePassesBitForBitAndFailsOnOneBit()
        {
            (Case c, PointSet ps) = OnTwo("{\"kind\": \"points\", \"bound\": {\"scale\": 0.0}}", 0.25f, -0.5f);
            Passes(Compare.Judge(c, ps, V(0.25f, -0.5f)));
            float off = BitConverter.Int32BitsToSingle(BitConverter.SingleToInt32Bits(0.25f) + 1);
            Fails(Compare.Judge(c, ps, V(off, -0.5f)), "1 of 2");
            Fails(Compare.Judge(c, ps, V(off, -0.5f)), "point 0");
            Fails(Compare.Judge(c, ps, V(0.25f)), "1 values, expected 2");
        }

        [Test]
        public void AnOriginalPointsCaseIsJudgedByItsBoundScaledPerPointWhenItSays()
        {
            (Case c, PointSet ps) = OnTwo("{\"kind\": \"points\", \"bound\": {\"scale\": 0.1}}", 0.0f, 0.0f);
            c.Set = "original";
            // 0.2f widened is a hair above 0.2, past 0.1; an exact value is within
            Fails(Compare.Judge(c, ps, V(0.2f, 0.0f)), "1 of 2 points past the bound");
            Passes(Compare.Judge(c, ps, V(0.05f, 0.0f)));
            Fails(Compare.Judge(c, ps, V(float.NaN, 0.0f)), "past the bound", "NaN is past any bound");
            // frequency 0.01 at x = 100: the first point's allowance is 0.1 * max(1, 100 * 0.01) = 0.1; at 1000 it is 1.0
            c.Compare = Rule("{\"kind\": \"points\", \"bound\": {\"scale\": 0.1, \"coordinate_scaled\": true}}");
            ps.Axes = V(V(1000.0f, 2.0f), V(3.0f, 4.0f));
            Passes(Compare.Judge(c, ps, V(0.9f, 0.0f)));
            Fails(Compare.Judge(c, ps, V(0.0f, 0.2f)), "point 1");
        }

        [Test]
        public void WithinAndMinCorrelationEachFailOnTheirOwn()
        {
            (Case c, PointSet ps) = OnTwo(
                "{\"kind\": \"points\", \"bound\": {\"scale\": 1.0}, \"within\": {\"scale\": 0.01, \"fraction\": 0.5}}",
                0.0f,
                1.0f);
            c.Set = "original";
            Passes(Compare.Judge(c, ps, V(0.0f, 1.5f)), "one of two within 0.01");
            Fails(Compare.Judge(c, ps, V(0.5f, 1.5f)), "tight bound");
            c.Compare = Rule("{\"kind\": \"points\", \"bound\": {\"scale\": 1.0}, \"min_correlation\": 0.99}");
            Passes(Compare.Judge(c, ps, V(0.1f, 1.1f)));
            Fails(Compare.Judge(c, ps, V(1.0f, 0.0f)), "correlation");
        }

        [Test]
        public void AShapeCaseFailsOnEachOfItsChecks()
        {
            (Case c, PointSet ps) = OnTwo("{\"kind\": \"shape\", \"range\": [-1.0, 1.0]}", 0.0f, 1.0f);
            c.Set = "original";
            Passes(Compare.Judge(c, ps, V(0.5f, -0.5f)));
            Fails(Compare.Judge(c, ps, V(2.0f, 0.0f)), "range");
            c.Compare = Rule("{\"kind\": \"shape\", \"finite\": true}");
            Passes(Compare.Judge(c, ps, V(5.0f, 0.0f)));
            Fails(Compare.Judge(c, ps, V(float.PositiveInfinity, 0.0f)), "not finite");
            c.Compare = Rule("{\"kind\": \"shape\", \"mean_within\": 0.1, \"std_within\": 10.0}");
            Passes(Compare.Judge(c, ps, V(0.5f, 0.5f)));
            Fails(Compare.Judge(c, ps, V(5.0f, 6.0f)), "mean");
            c.Compare = Rule("{\"kind\": \"shape\", \"std_within\": 0.1}");
            Passes(Compare.Judge(c, ps, V(1.0f, 0.0f)));
            Fails(Compare.Judge(c, ps, V(-5.0f, 5.0f)), "std");
            c.Compare = Rule("{\"kind\": \"shape\", \"std_ratio\": [0.9, 1.1]}");
            Passes(Compare.Judge(c, ps, V(2.0f, 3.0f)));
            Fails(Compare.Judge(c, ps, V(0.0f, 3.0f)), "std ratio");
        }

        [Test]
        public void AnAdvisoryCaseNeverFailsButAWrongLengthDoes()
        {
            (Case c, PointSet ps) = OnTwo("{\"kind\": \"advisory\"}", 0.0f, 1.0f);
            c.Set = "original";
            Assert.That(Compare.Judge(c, ps, V(100.0f, -100.0f)).Kind, Is.EqualTo(VerdictKind.Advisory));
            Fails(Compare.Judge(c, ps, V(0.0f)), "1 values, expected 2");
        }

        [TestCase("{\"kind\": \"shape\", \"range\": [-1.0]}", "malformed rule: range is not two numbers")]
        [TestCase("{\"kind\": \"shape\", \"std_ratio\": [0.9, \"x\"]}", "malformed rule: std_ratio is not two numbers")]
        [TestCase("{\"kind\": \"shape\", \"mean_within\": \"x\"}", "malformed rule: mean_within is not a number")]
        [TestCase("{\"kind\": \"points\", \"bound\": {}}", "malformed rule: bound.scale is not a number")]
        [TestCase(
            "{\"kind\": \"points\", \"bound\": {\"scale\": 1.0}, \"within\": {\"scale\": 0.1}}",
            "malformed rule: within.fraction is not a number")]
        public void AMalformedRuleFailsNamingItRatherThanThrowing(string rule, string want)
        {
            (Case c, PointSet ps) = OnTwo(rule, 0.0f, 1.0f);
            c.Set = "original";
            Verdict verdict = Compare.Judge(c, ps, V(0.0f, 1.0f));
            Assert.That(verdict.Kind, Is.EqualTo(VerdictKind.Fail), rule);
            Assert.That(verdict.Message, Is.EqualTo(want), rule);
        }

        /// <summary>A warp case on a point set of <paramref name="dims"/> axes and two points, the first at x = 1000 (an
        /// allowance of 1.0 under a coordinate-scaled 0.1 at frequency 0.01), the second at x = 2 (0.1): its values are
        /// <paramref name="dims"/> per point, row-major. Judged here only; its call comes in increment 2.</summary>
        private static (Case Case, PointSet Points) WarpOnTwo(int dims, string set)
        {
            Case c = CaseWith("warp", ("domain_warp", "BASIC_GRID"));
            c.Set = set;
            c.Compare = Rule("{\"kind\": \"points\", \"bound\": {\"scale\": 0.1, \"coordinate_scaled\": true}}");
            c.Values = new float[2 * dims];
            float[][] axes = { V(1000.0f, 2.0f), V(3.0f, 4.0f), V(5.0f, 6.0f) };
            var ps = new PointSet { Name = "two", Dims = dims, Count = 2, Axes = axes.Take(dims).ToArray() };
            return (c, ps);
        }

        [TestCase(2)]
        [TestCase(3)]
        public void AWarpCaseJudgesEveryComponentAgainstItsPointsOwnBound(int dims)
        {
            (Case c, PointSet ps) = WarpOnTwo(dims, "original");
            int last = dims - 1;
            // The first point's last component off by 0.9: within its allowance of 1.0, from its own x of 1000
            var ours = new float[2 * dims];
            ours[last] = 0.9f;
            Passes(Compare.Judge(c, ps, ours));
            // The second point's last component off by 0.2, past its 0.1, its first component exact
            ours = new float[2 * dims];
            ours[dims + last] = 0.2f;
            Fails(Compare.Judge(c, ps, ours), "1 of 2 points past the bound; the first, point 1");
        }

        [TestCase(2)]
        [TestCase(3)]
        public void AWarpShapeCaseIsJudgedOverEveryComponent(int dims)
        {
            (Case c, PointSet ps) = WarpOnTwo(dims, "original");
            c.Compare = Rule("{\"kind\": \"shape\", \"finite\": true, \"range\": [-1.0, 1.0]}");
            var ours = new float[2 * dims];
            Passes(Compare.Judge(c, ps, ours));
            ours[(2 * dims) - 1] = 2.0f;
            Fails(Compare.Judge(c, ps, ours), "range");
            ours[(2 * dims) - 1] = float.NaN;
            Fails(Compare.Judge(c, ps, ours), "not finite");
        }

        [TestCase(2)]
        [TestCase(3)]
        public void AWarpPointsCaseTakesItsCorrelationOverEveryComponentAndWithinPerPoint(int dims)
        {
            (Case c, PointSet ps) = WarpOnTwo(dims, "original");
            c.Values = Enumerable.Range(0, 2 * dims).Select(v => (float)v).ToArray();
            int last = (2 * dims) - 1;
            // Only the correlation can fail: the bound and the tight bound are both wide
            c.Compare = Rule(
                "{\"kind\": \"points\", \"bound\": {\"scale\": 100.0}, \"min_correlation\": 0.9, " +
                "\"within\": {\"scale\": 100.0, \"fraction\": 1.0}}");
            float[] ours = (float[])c.Values.Clone();
            ours[last] = -50.0f;
            Fails(Compare.Judge(c, ps, ours), "correlation");
            // Only the tight bound can fail: one point of two past it, by its last component
            c.Compare = Rule(
                "{\"kind\": \"points\", \"bound\": {\"scale\": 100.0}, \"within\": {\"scale\": 0.1, \"fraction\": 1.0}}");
            ours = (float[])c.Values.Clone();
            ours[last] += 0.5f;
            Fails(Compare.Judge(c, ps, ours), "1 of 2 points past the tight bound");
        }

        [TestCase(2)]
        [TestCase(3)]
        public void AHogWarpCaseFailsOnOneBitInAnyComponentNamingThePoint(int dims)
        {
            (Case c, PointSet ps) = WarpOnTwo(dims, "hog");
            var ours = new float[2 * dims];
            ours[dims + dims - 1] = BitConverter.Int32BitsToSingle(1);
            Fails(Compare.Judge(c, ps, ours), $"point 1, component {dims - 1}");
        }

        /// <summary>A warp case whose file holds one value a point, or whose sampled values are one a point, is a
        /// malformed or partial result: it fails by its length, in both sets, and is never judged on a prefix.</summary>
        [TestCase(2, "hog")]
        [TestCase(3, "hog")]
        [TestCase(2, "original")]
        [TestCase(3, "original")]
        public void AWarpCaseOfOneValueAPointFailsByItsLength(int dims, string set)
        {
            (Case c, PointSet ps) = WarpOnTwo(dims, set);
            Fails(Compare.Judge(c, ps, new float[2]), $"2 values, expected {2 * dims}");
            c.Values = new float[2];
            Fails(Compare.Judge(c, ps, new float[2 * dims]), $"{2 * dims} values, expected 2");
        }

        [TestCase(2)]
        [TestCase(3)]
        public void AWarpCaseIsSampledThroughWarpPointsByItsPointSetsDimensions(int dims)
        {
            // Under no warp, WarpPoints gives each raw point back, row-major: a value per point would be the noise
            (Case c, PointSet ps) = WarpOnTwo(dims, "hog");
            var sampler = new Sampler(new NoiseParams());
            float[] want = dims == 2 ? V(1000.0f, 3.0f, 2.0f, 4.0f) : V(1000.0f, 3.0f, 5.0f, 2.0f, 4.0f, 6.0f);
            Assert.That(Compare.Sample(c, ps, sampler), Is.EqualTo(want));
        }

        [Test]
        public void AStalePendingEntryFails()
        {
            var results = V(("a", Verdict.Unsupported(V("noise:CELLULAR"))));
            Summary summary = Capabilities.Summarise(results, V("noise:CELLULAR", "perturb"));
            Assert.That(
                summary.Failures,
                Is.EqualTo(V("Pending.cs lists perturb, and no case is refused for it: remove it")));
            Assert.That(Capabilities.Summarise(results, V("noise:CELLULAR")).Failures, Is.Empty);
        }

        [Test]
        public void AnUnsupportedCaseWithoutAPendingCapabilityFails()
        {
            var results = new[]
            {
                ("a", Verdict.Unsupported(V("noise:CELLULAR", "warp"))),
                ("b", Verdict.Unsupported(Array.Empty<string>())),
            };
            Summary summary = Capabilities.Summarise(results, V("noise:CELLULAR"));
            Assert.That(
                summary.Failures,
                Is.EqualTo(V(
                    "a: refused for warp, which Pending.cs does not list",
                    "b: refused as unsupported, naming no capability")));
        }

        [Test]
        public void TheSummaryCountsEachVerdictAndListsEachFailure()
        {
            var results = new[]
            {
                ("a", Verdict.Pass()),
                ("b", Verdict.Fail("2 of 4 points")),
                ("c", Verdict.Advisory("max abs 1e-3")),
                ("d", Verdict.Unsupported(V("noise:CELLULAR"))),
            };
            Summary summary = Capabilities.Summarise(results, V("noise:CELLULAR"));
            Assert.That(summary.Line(), Is.EqualTo("1 pass, 1 fail, 1 advisory, 1 unsupported"));
            Assert.That(summary.Failures, Is.EqualTo(V("b: 2 of 4 points")));
        }

        [Test]
        public void ACaseRefusedForACapabilityItDoesNotNeedFails()
        {
            Case c = CaseWith("noise", ("noise_type", "PERLIN"), ("fractal_type", "PING_PONG"));
            Verdict wrong = Capabilities.Refused(c, V("perturb"));
            Assert.That(wrong.Kind, Is.EqualTo(VerdictKind.Fail));
            Assert.That(wrong.Message, Is.EqualTo("refused for perturb, which it does not need"));
            Verdict right = Capabilities.Refused(c, V("fractal:PING_PONG"));
            Assert.That(right.Kind, Is.EqualTo(VerdictKind.Unsupported));
            Assert.That(right.Names, Is.EqualTo(V("fractal:PING_PONG")));
        }

        private static PointSet Two2D() => new PointSet
        {
            Name = "two",
            Dims = 2,
            Count = 2,
            Axes = V(V(1.0f, 2.0f), V(3.0f, 4.0f)),
        };

        [Test]
        public void ARunJudgesTheOutputItHasNoCallForThenEveryNameTheSamplerRefusesFor()
        {
            // Each of these stays pending through increment 2: an output's call and a fractal
            Case c = CaseWith(
                "gradient",
                ("fractal_type", "SLOPE_DAMPED"));
            Verdict verdict = Compare.Run(c, Two2D());
            Assert.That(verdict.Kind, Is.EqualTo(VerdictKind.Unsupported), verdict.ToString());
            Assert.That(
                verdict.Names,
                Is.EqualTo(V("output:gradient", "fractal:SLOPE_DAMPED")));
        }

        [Test]
        public void ARecordTheSamplerRefusesAsInvalidFailsItsCase()
        {
            Case c = CaseWith("noise", ("noise_type", "VALUE"));
            c.Params.SlopeDamping = -1.0; // set without Validated(): new Sampler refuses it
            Verdict verdict = Compare.Run(c, Two2D());
            Assert.That(verdict.Kind, Is.EqualTo(VerdictKind.Fail), verdict.ToString());
            Assert.That(verdict.Message, Does.StartWith("refused as invalid: slope_damping"));
        }

        [Test]
        public void ARefusalNamingNoCapabilityFailsTheSummary()
        {
            // The slope-damped fractal under a warp is refused as unsupported by the record itself, naming nothing ported
            Case c = CaseWith("noise", ("noise_type", "PERLIN"));
            c.Params.FractalType = FractalType.SlopeDamped;
            c.Params.DomainWarp = DomainWarpType.BasicGrid;
            Verdict verdict = Compare.Run(c, Two2D());
            Assert.That(verdict.Kind, Is.EqualTo(VerdictKind.Unsupported), verdict.ToString());
            Assert.That(verdict.Names, Is.Empty);
            Assert.That(
                Capabilities.Summarise(V(("x", verdict)), Array.Empty<string>()).Failures,
                Is.EqualTo(V("x: refused as unsupported, naming no capability")));
        }
    }
}
