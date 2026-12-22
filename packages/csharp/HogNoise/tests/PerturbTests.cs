// FastNoiseSIMD's gradient perturb (increment 2's plan, Task 7), against scalar.py's own values: each expected value
// is its jitted perturb3's with these arguments, as the Rust crate's perturb.rs tests carry them.
using System;
using NUnit.Framework;

namespace HogNoise.Tests
{
    public class PerturbTests
    {
        private static long[] Bits((double X, double Y, double Z) v) =>
            new[] { BitConverter.DoubleToInt64Bits(v.X), BitConverter.DoubleToInt64Bits(v.Y), BitConverter.DoubleToInt64Bits(v.Z) };

        /// <summary>A kernel of perturb <paramref name="type"/>: amp 1, frequency 0.5, three octaves, lacunarity 2, gain
        /// 0.5, the normalise 0.01 (its length, 0.01, times the noise's frequency, 1: exact, where a frequency of 0.01
        /// would be rounded through float first), and the fractal bounding
        /// <paramref name="octaves"/> octaves of gain 0.5 give.</summary>
        private static Kernel Settings(PerturbType type, long octaves) => new Kernel(new NoiseParams
        {
            Perturb = type,
            Octaves = octaves,
            Gain = 0.5,
            PerturbAmp = 1.0,
            PerturbFrequency = 0.5,
            PerturbOctaves = 3,
            PerturbLacunarity = 2.0,
            PerturbGain = 0.5,
            PerturbNormaliseLength = 0.01,
            Frequency = 1.0,
        });

        [Test]
        public void TheOriginNormalisesToTheOriginNotNaN()
        {
            Kernel k = Settings(PerturbType.Normalise, 1);
            Assert.That(Bits(Perturb.In3D(k, 1337, 0.0, 0.0, 0.0)), Is.EqualTo(Bits((0.0, 0.0, 0.0))));
            Assert.That(Bits(Perturb.In3D(k, 1337, 3.0, 4.0, 0.0)), Is.EqualTo(Bits((0.006, 0.008, 0.0))));
        }

        [Test]
        public void TheGradientPerturbsMatchScalarPy()
        {
            Kernel k = Settings(PerturbType.Gradient, 1);
            Assert.That(
                Bits(Perturb.In3D(k, 1337, 1.25, -2.5, 0.75)),
                Is.EqualTo(Bits((1.2398250163338198, -2.707044864568474, 1.2370649044906807))));
            // GRADIENT_FRACTAL_NORMALISE (5): three octaves from amp * bounding (0.5714285714285714, of three noise
            // octaves at gain 0.5), then the normalise
            k = Settings(PerturbType.GradientFractalNormalise, 3);
            Assert.That(
                Bits(Perturb.In3D(k, 1337, 1.25, -2.5, 0.75)),
                Is.EqualTo(Bits((0.0035563766752791247, -0.008469130837827098, 0.003952974550297116))));
        }

        [Test]
        public void The2DPerturbIsThe3DAtZ0WithItsZDropped()
        {
            Kernel k = Settings(PerturbType.GradientFractal, 3);
            (double x, double y, double _) = Perturb.In3D(k, 1337, 1.25, -2.5, 0.0);
            Assert.That(Perturb.In2D(k, 1337, 1.25, -2.5), Is.EqualTo((x, y)));
        }
    }
}
