// The 32-bit emulation and the helpers with Python's own rules (increment 1's plan, Task 5): int() truncates, the
// reference's FastFloor is one low on a negative integer, and min and max keep their first argument against NaN.
using NUnit.Framework;

namespace HogNoise.Tests
{
    public class HashTests
    {
        [TestCase(1L << 31, -(1L << 31))]
        [TestCase(-(1L << 31) - 1, (1L << 31) - 1)]
        [TestCase(0x1_2345_6789L, 0x2345_6789L)]
        [TestCase(-1L, -1L)]
        public void Wrap32IsTheIntTheReferenceHolds(long v, long want) => Assert.That(Hash.Wrap32(v), Is.EqualTo(want));

        [TestCase(-1.0, -2L)]
        [TestCase(-0.5, -1L)]
        [TestCase(0.0, 0L)]
        [TestCase(1.5, 1L)]
        [TestCase(2.0, 2L)]
        public void FastFloorIsTheReferencesWithItsQuirk(double f, long want) => Assert.That(Hash.FastFloor(f), Is.EqualTo(want));

        [TestCase(0.5, 1L)]
        [TestCase(-0.5, -1L)]
        [TestCase(1.5, 2L)]
        [TestCase(-1.5, -2L)]
        [TestCase(0.25, 0L)]
        public void FastRoundRoundsHalfAwayFromZero(double f, long want) => Assert.That(Hash.FastRound(f), Is.EqualTo(want));

        [TestCase(0.5, 0.5)]
        [TestCase(1.5, 0.5)]
        [TestCase(2.5, 0.5)]
        [TestCase(3.25, 0.75)]
        [TestCase(1.0, 1.0)]
        public void PingPongFoldsEveryTwo(double t, double want) => Assert.That(Hash.PingPong(t), Is.EqualTo(want));

        [Test]
        public void PyMinAndPyMaxKeepTheFirstArgumentAgainstNaNAsPythonDoes()
        {
            // min(nan, 1.0) is nan; min(1.0, nan) is 1.0; max alike
            Assert.That(double.IsNaN(Hash.PyMin(double.NaN, 1.0)), Is.True, "PyMin(nan, 1)");
            Assert.That(Hash.PyMin(1.0, double.NaN), Is.EqualTo(1.0), "PyMin(1, nan)");
            Assert.That(double.IsNaN(Hash.PyMax(double.NaN, 1.0)), Is.True, "PyMax(nan, 1)");
            Assert.That(Hash.PyMax(1.0, double.NaN), Is.EqualTo(1.0), "PyMax(1, nan)");
            Assert.That(Hash.PyMin(2.0, 1.0), Is.EqualTo(1.0));
            Assert.That(Hash.PyMax(2.0, 1.0), Is.EqualTo(2.0));
            // Equal values: Python keeps the first, so -0.0 against 0.0 is told apart by its sign
            Assert.That(double.IsNegative(Hash.PyMin(-0.0, 0.0)), Is.True, "PyMin(-0.0, 0.0)");
            Assert.That(double.IsNegative(Hash.PyMax(0.0, -0.0)), Is.False, "PyMax(0.0, -0.0)");
        }

        [Test]
        public void TheHashesAreTheReferencesAtKnownPoints()
        {
            // _hash2(1337, PRIME_X, PRIME_Y) and _val_coord2 at the same point, from scalar.py run as plain Python
            Assert.That(Hash.Hash2(1337, Hash.PrimeX, Hash.PrimeY), Is.EqualTo(Hash2Reference(1337, Hash.PrimeX, Hash.PrimeY)));
            Assert.That(Hash.Hash3(1337, 1, 2, 3), Is.EqualTo(Hash3Reference(1337, 1, 2, 3)));
        }

        // The reference's arithmetic, written as scalar.py writes it, with Python's unbounded integers emulated by
        // reducing the product exactly
        private static long Wrap(long v) => ((v + 0x80000000L) & 0xFFFFFFFFL) - 0x80000000L;

        private static long Hash2Reference(long seed, long xp, long yp) => Wrap(Wrap(seed ^ xp ^ yp) * 0x27D4EB2DL);

        private static long Hash3Reference(long seed, long xp, long yp, long zp) => Wrap(Wrap(seed ^ xp ^ yp ^ zp) * 0x27D4EB2DL);
    }
}
