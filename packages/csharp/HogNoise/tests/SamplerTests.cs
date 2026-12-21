// The sampler's contract (the spec's *Lengths and refusals* and SamplerTests): lengths refused before anything is
// written, the call forms agreeing, the record kept apart, extreme coordinates, and threads sharing one sampler.
using NUnit.Framework;

namespace HogNoise.Tests
{
    public class SamplerTests
    {
        private static readonly double[] Extremes =
        {
            double.PositiveInfinity, double.NegativeInfinity, double.NaN, 1e30, -1e30,
        };

        /// <summary>Where the Rust debug build's overflow check fired: <c>x_nsign * PRIME_X</c>, at a coordinate whose
        /// lattice integer is far past <c>int</c>. Its value there is not promised (the spec's <i>The arithmetic</i>);
        /// that it throws nothing, in Debug with overflow checked, is.</summary>
        [TestCaseSource(nameof(Extremes))]
        public void OpenSimplex2In3DAtAnExtremeCoordinateThrowsNothing(double v)
        {
            Assert.DoesNotThrow(() => Noise.OpenSimplex2In3D(1337, v, 0.5, 0.25), "x");
            Assert.DoesNotThrow(() => Noise.OpenSimplex2In3D(1337, 0.5, v, 0.25), "y");
            Assert.DoesNotThrow(() => Noise.OpenSimplex2In3D(1337, 0.5, 0.25, v), "z");
            Assert.DoesNotThrow(() => Noise.OpenSimplex2In3D(1337, v, v, v), "all three");
        }
    }
}
