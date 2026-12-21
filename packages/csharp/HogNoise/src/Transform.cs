// The coordinate transforms before the noise (scalar.py's _transform2 and _transform3): the simplex family's skew in
// 2D, and the 3D rotations. Frequency is applied by the caller. The class is Transforms, since a class named Transform
// would meet the enum Transform3D's name inside it (the spec's CS0119).
namespace HogNoise
{
    /// <summary>The transforms a point takes before its noise.</summary>
    internal static class Transforms
    {
        /// <summary>The 2D skew for the simplex family; the identity otherwise.</summary>
        /// <remarks>scalar.py: _transform2</remarks>
        internal static (double X, double Y) Apply2D(NoiseType noiseType, double x, double y)
        {
            if (noiseType == NoiseType.OpenSimplex2 || noiseType == NoiseType.OpenSimplex2S)
            {
                double t = (x + y) * Hash.F2;
                return (x + t, y + t);
            }
            return (x, y);
        }

        /// <summary>A 3D rotation: <c>IMPROVE_XY</c>, <c>IMPROVE_XZ</c>, the OpenSimplex2 default, or none.</summary>
        /// <remarks>scalar.py: _transform3</remarks>
        internal static (double X, double Y, double Z) Apply3D(Transform3D transform, double x, double y, double z)
        {
            switch (transform)
            {
                case Transform3D.ImproveXYPlanes:
                    {
                        double xy = x + y;
                        double s2 = xy * -0.211324865405187;
                        z *= 0.577350269189626;
                        x += s2 - z;
                        y = y + s2 - z;
                        z += xy * 0.577350269189626;
                        return (x, y, z);
                    }
                case Transform3D.ImproveXZPlanes:
                    {
                        double xz = x + z;
                        double s2 = xz * -0.211324865405187;
                        y *= 0.577350269189626;
                        x += s2 - y;
                        z += s2 - y;
                        y += xz * 0.577350269189626;
                        return (x, y, z);
                    }
                case Transform3D.DefaultOpenSimplex2:
                    {
                        double r = (x + y + z) * Hash.R3;
                        return (r - x, r - y, r - z);
                    }
                default:
                    return (x, y, z);
            }
        }
    }
}
