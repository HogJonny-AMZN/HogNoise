// The tables the library carries are spec/tables/'s, value by value in bits (the spec's TablesTests).
using System;
using System.Collections.Generic;
using HogNoise.Tests.Common;
using NUnit.Framework;

namespace HogNoise.Tests
{
    public class TablesTests
    {
        private static readonly Dictionary<string, float[]> Library = new Dictionary<string, float[]>(StringComparer.Ordinal)
        {
            ["gradients_2d"] = Tables.Gradients2D,
            ["gradients_3d"] = Tables.Gradients3D,
            ["rand_vecs_2d"] = Tables.RandVecs2D,
            ["rand_vecs_3d"] = Tables.RandVecs3D,
        };

        private static readonly string[] Names = { "gradients_2d", "gradients_3d", "rand_vecs_2d", "rand_vecs_3d" };

        [TestCaseSource(nameof(Names))]
        public void EachTableIsItsFileValueByValueInBits(string name)
        {
            // Verified checks the file's sha256 against spec/manifest.json before it is read
            IReadOnlyList<uint> want = PortSpec.Bits(PortSpec.Verified($"tables/{name}.f32"));
            int count = PortSpec.Manifest().GetProperty("tables").GetProperty(name).GetProperty("count").GetInt32();
            float[] table = Library[name];
            Assert.That(table.Length, Is.EqualTo(count), $"{name}: the manifest's count");
            Assert.That(want.Count, Is.EqualTo(count), $"{name}: the file's length");
            for (int i = 0; i < count; i++)
            {
                uint got = unchecked((uint)BitConverter.SingleToInt32Bits(table[i]));
                Assert.That(got, Is.EqualTo(want[i]), $"{name}[{i}]");
            }
        }

        [Test]
        public void TheLibraryCarriesEveryTableTheManifestLists()
        {
            var listed = new List<string>();
            foreach (var table in PortSpec.Manifest().GetProperty("tables").EnumerateObject())
            {
                listed.Add(table.Name);
            }
            Assert.That(listed, Is.EquivalentTo(Library.Keys));
        }
    }
}
