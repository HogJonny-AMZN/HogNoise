// Cellular's finish (increment 2's plan, Task 4): scalar.py compares the return types by value, so NOISE_LOOKUP (7)
// and DISTANCE2_CAVE (8) are past DISTANCE2 (2), and a return with no branch of its own gives 0.0.
using NUnit.Framework;

namespace HogNoise.Tests
{
    public class CellularTests
    {
        // Both distances' roots under Euclidean for a return past DISTANCE2 by value; neither for CELL_VALUE (0), below
        // DISTANCE (1); the first alone for DISTANCE; none under EUCLIDEAN_SQ
        [TestCase(CellularDistance.Euclidean, CellularReturn.NoiseLookup, 2.0, 3.0)]
        [TestCase(CellularDistance.Euclidean, CellularReturn.Distance2Cave, 2.0, 3.0)]
        [TestCase(CellularDistance.Euclidean, CellularReturn.CellValue, 4.0, 9.0)]
        [TestCase(CellularDistance.Euclidean, CellularReturn.Distance, 2.0, 9.0)]
        [TestCase(CellularDistance.EuclideanSq, CellularReturn.NoiseLookup, 4.0, 9.0)]
        public void FinishDistancesComparesTheReturnTypeByValue(
            CellularDistance metric, CellularReturn ret, double want0, double want1)
        {
            (double d0, double d1) = Noise.FinishDistances(metric, ret, 4.0, 9.0);
            Assert.That((d0, d1), Is.EqualTo((want0, want1)));
        }

        [Test]
        public void FinishGivesZeroForAReturnWithNoBranchOfItsOwn()
        {
            Assert.That(Noise.Finish(CellularDistance.Euclidean, CellularReturn.NoiseLookup, 4.0, 9.0, 7), Is.EqualTo(0.0));
            Assert.That(
                Noise.Finish(CellularDistance.Euclidean, CellularReturn.CellValue, 4.0, 9.0, -1073741824), Is.EqualTo(-0.5));
            Assert.That(Noise.Finish(CellularDistance.Euclidean, CellularReturn.Distance2Div, 4.0, 9.0, 0), Is.EqualTo((2.0 / 3.0) - 1.0));
        }
    }
}
