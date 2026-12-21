// The record's own contract, beside the record cases: Validated and Clone copy, and FromFields' reading rules.
using System.Collections.Generic;
using NUnit.Framework;

namespace HogNoise.Tests
{
    public class NoiseParamsTests
    {
        private static KeyValuePair<string, object?> Field(string name, object? value) => new KeyValuePair<string, object?>(name, value);

        [Test]
        public void ValidatedLeavesTheRecordItIsCalledOnUnchanged()
        {
            var p = new NoiseParams { Octaves = 0, PerturbOctaves = -2 };
            NoiseParams q = p.Validated();
            Assert.That((p.Octaves, p.PerturbOctaves), Is.EqualTo((0L, -2L)), "the record Validated was called on");
            Assert.That((q.Octaves, q.PerturbOctaves), Is.EqualTo((1L, 1L)), "the normalised copy");
            Assert.That(q, Is.Not.SameAs(p));
        }

        [Test]
        public void ACloneChangedChangesNothing()
        {
            var p = new NoiseParams { Seed = 5 };
            NoiseParams c = p.Clone();
            c.Seed = 7;
            c.NoiseType = NoiseType.Value;
            Assert.That((p.Seed, p.NoiseType), Is.EqualTo((5L, NoiseType.OpenSimplex2)));
        }

        [Test]
        public void AFieldGivenTwiceKeepsItsLastValue()
        {
            NoiseParams p = NoiseParams.FromFields(new[] { Field("seed", 1L), Field("seed", 2L) });
            Assert.That(p.Seed, Is.EqualTo(2L));
        }

        [Test]
        public void AnIntAndAFloatAreReadAsTheirWideTypes()
        {
            NoiseParams p = NoiseParams.FromFields(new[] { Field("octaves", 4), Field("frequency", 0.5f), Field("gain", 2) });
            Assert.That((p.Octaves, p.Frequency, p.Gain), Is.EqualTo((4L, 0.5, 2.0)));
        }

        private static readonly object?[] NotAValue = { null, 1.5m, new object(), true };

        [TestCaseSource(nameof(NotAValue))]
        public void AValueOfATypeNotReadIsRefusedNamingTheField(object? value)
        {
            foreach (string field in new[] { "seed", "frequency", "noise_type" })
            {
                var e = Assert.Throws<NoiseParamsException>(() => NoiseParams.FromFields(new[] { Field(field, value) }));
                Assert.That((e!.Kind, e.Field), Is.EqualTo((ParamsErrorKind.Invalid, field)), $"{field} = {value ?? "null"}");
            }
        }

        [Test]
        public void AnEnumSetOutsideItsMembersIsRefusedByValidated()
        {
            var p = new NoiseParams { NoiseType = (NoiseType)99 };
            var e = Assert.Throws<NoiseParamsException>(() => p.Validated());
            Assert.That((e!.Kind, e.Field), Is.EqualTo((ParamsErrorKind.Invalid, "noise_type")));
        }

        [Test]
        public void AnUnknownKeyIsRefusedNamingNoField()
        {
            var e = Assert.Throws<NoiseParamsException>(() => NoiseParams.FromFields(new[] { Field("b", 1L), Field("a", 1L) }));
            Assert.That((e!.Kind, e.Field), Is.EqualTo((ParamsErrorKind.Invalid, (string?)null)));
            Assert.That(e.Message, Does.Contain("a, b"), "the unknown keys, sorted");
        }
    }
}
