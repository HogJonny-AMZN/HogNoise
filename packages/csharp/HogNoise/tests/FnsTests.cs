// FastNoiseSIMD's hashes and the noises that are its (increment 2's plan, Tasks 2, 3 and 7), against scalar.py's own
// values: each expected value here is its jitted functions', as the Rust crate's fns.rs tests carry them.
using System;
using NUnit.Framework;

namespace HogNoise.Tests
{
    public class FnsTests
    {
        private static long Bits(double v) => BitConverter.DoubleToInt64Bits(v);

        // -1.0f is 0xBF800000, a negative int: the arithmetic shift fills with ones, and the xor clears the sign
        [TestCase(-1.0, 1082113920L)]
        [TestCase(0.0, 0L)]
        [TestCase(-0.0, 2147450880L)]
        [TestCase(1.5, 1069563840L)]
        [TestCase(1e300, 2139127680L)]
        public void BitsMixTheFloatsPatternWithItsArithmeticShift(double v, long want) =>
            Assert.That(Fns.FnsBits(v), Is.EqualTo(want));

        [Test]
        public void TheHashAndValueMatchScalarPy()
        {
            // By hand: 1337 ^ 1619 ^ 31337 ^ 6971 = 25144; 25144 * 25144 = 632220736 (in range); * 60493 =
            // 38244928982848, wrapped -1754788032; * 25144 = -44122390276608, wrapped -191244800; >> 13 is -23346
            // (arithmetic), and -23346 ^ -191244800 = 191263438
            Assert.That(Fns.FnsHash(1337, 1619, 31337, 6971), Is.EqualTo(191263438L));
            Assert.That(Fns.FnsHash(-5, 123456, -98765, 42), Is.EqualTo(1496144235L));
            Assert.That(Bits(Fns.FnsValCoord(1337, 1619, 31337, 6971)), Is.EqualTo(Bits(-0.08905529975891113)));
        }

        [TestCase(1337L, 1619L, 31337L, 6971L, 0.25, -0.5, 0.75, -0.75)]
        [TestCase(-5L, 123456L, -98765L, 42L, 0.1, 0.2, 0.3, -0.5)]
        [TestCase(0L, 0L, 0L, 0L, 1.0, 2.0, 3.0, 3.0)]
        public void TheGradientPicksScalarPysEdge(long seed, long xp, long yp, long zp, double x, double y, double z, double want) =>
            Assert.That(Fns.FnsGradCoord(seed, xp, yp, zp, x, y, z), Is.EqualTo(want));

        [TestCase(1337L, 1619L, 31337L, 6971L, 0.5, 117.5, 329.5)]
        [TestCase(-5L, 123456L, -98765L, 42L, 488.5, -484.5, 109.5)]
        public void ThePerturbsVectorTakesTenBitsPerAxisCentred(
            long seed, long xp, long yp, long zp, double wantX, double wantY, double wantZ) =>
            Assert.That(Fns.FnsGradVec(seed, xp, yp, zp), Is.EqualTo((wantX, wantY, wantZ)));

        [Test]
        public void WhiteNoiseMatchesScalarPyAnd2DIs3DAtZ0()
        {
            Assert.That(Bits(Fns.WhiteNoiseIn3D(1337, 0.5, -1.25, 3.0)), Is.EqualTo(Bits(0.6342896767891943)));
            Assert.That(Bits(Fns.WhiteNoiseIn2D(1337, 0.5, -1.25)), Is.EqualTo(Bits(0.17087402427569032)));
            Assert.That(
                Bits(Fns.WhiteNoiseIn3D(1337, 0.5, -1.25, 0.0)), Is.EqualTo(Bits(Fns.WhiteNoiseIn2D(1337, 0.5, -1.25))));
        }
    }
}
