// FastNoiseSIMD's gradient perturb (scalar.py's *gradient perturb* section): the point is moved by a quintic blend of
// random vectors on a lattice, once or over octaves, and, for the normalising types, then scaled to a set length.
using System;

namespace HogNoise
{
    /// <summary>The gradient perturb, on a point already scaled by the noise's frequency.</summary>
    internal static class Perturb
    {
        /// <summary>The perturb of <paramref name="k"/>'s type at a point. A fractal perturb's first amplitude is
        /// multiplied by the noise's fractal bounding, as the reference's is.</summary>
        /// <remarks>scalar.py: perturb3</remarks>
        internal static (double X, double Y, double Z) In3D(in Kernel k, long seed, double x, double y, double z)
        {
            PerturbType type = k.PerturbType;
            // the reference's SetPerturbAmp: its random vectors are ten bits wide, ±511.5
            double amp = k.PerturbAmp / 511.5;
            if (type == PerturbType.Gradient || type == PerturbType.GradientNormalise)
            {
                (x, y, z) = SingleIn3D(Hash.Wrap32(seed - 1), amp, k.PerturbFrequency, x, y, z);
            }
            else if (type == PerturbType.GradientFractal || type == PerturbType.GradientFractalNormalise)
            {
                long seedF = Hash.Wrap32(seed - 1);
                double freqF = k.PerturbFrequency;
                double ampF = amp * k.Bounding;
                (x, y, z) = SingleIn3D(seedF, ampF, freqF, x, y, z);
                for (long octave = 1; octave < k.PerturbOctaves; octave++)
                {
                    freqF *= k.PerturbLacunarity;
                    seedF = Hash.Wrap32(seedF - 1);
                    ampF *= k.PerturbGain;
                    (x, y, z) = SingleIn3D(seedF, ampF, freqF, x, y, z);
                }
            }
            if ((int)type >= (int)PerturbType.Normalise)
            {
                // a zero-length point stays where it is, where the reference's approximate rsqrt made NaN of it
                double length = Math.Sqrt((x * x) + (y * y) + (z * z));
                double inv = length > 0.0 ? k.PerturbNormalise / length : 0.0;
                x *= inv;
                y *= inv;
                z *= inv;
            }
            return (x, y, z);
        }

        /// <summary>The reference was 3D only: its 2D use is the 3D at z = 0, with the z displacement dropped.</summary>
        /// <remarks>scalar.py: perturb2</remarks>
        internal static (double X, double Y) In2D(in Kernel k, long seed, double x, double y)
        {
            (double px, double py, double _) = In3D(k, seed, x, y, 0.0);
            return (px, py);
        }

        /// <summary>One octave: the quintic blend of the eight corners' random vectors, times
        /// <paramref name="amp"/>, added to the point. <c>int()</c> of numpy's floor is an unchecked
        /// <c>(long)</c>, and its product with a prime wraps.</summary>
        /// <remarks>scalar.py: _perturb_single3</remarks>
        internal static (double X, double Y, double Z) SingleIn3D(
            long seed, double amp, double freq, double x, double y, double z)
        {
            double xf = x * freq;
            double yf = y * freq;
            double zf = z * freq;
            double xs = Math.Floor(xf);
            double ys = Math.Floor(yf);
            double zs = Math.Floor(zf);
            long x0 = Hash.Wrap32(unchecked((long)xs * Fns.FnsPrimeX));
            long y0 = Hash.Wrap32(unchecked((long)ys * Fns.FnsPrimeY));
            long z0 = Hash.Wrap32(unchecked((long)zs * Fns.FnsPrimeZ));
            long x1 = Hash.Wrap32(x0 + Fns.FnsPrimeX);
            long y1 = Hash.Wrap32(y0 + Fns.FnsPrimeY);
            long z1 = Hash.Wrap32(z0 + Fns.FnsPrimeZ);
            xs = Hash.InterpQuintic(xf - xs);
            ys = Hash.InterpQuintic(yf - ys);
            zs = Hash.InterpQuintic(zf - zs);

            var v000 = Fns.FnsGradVec(seed, x0, y0, z0);
            var v001 = Fns.FnsGradVec(seed, x0, y0, z1);
            var v010 = Fns.FnsGradVec(seed, x0, y1, z0);
            var v011 = Fns.FnsGradVec(seed, x0, y1, z1);
            var v100 = Fns.FnsGradVec(seed, x1, y0, z0);
            var v101 = Fns.FnsGradVec(seed, x1, y0, z1);
            var v110 = Fns.FnsGradVec(seed, x1, y1, z0);
            var v111 = Fns.FnsGradVec(seed, x1, y1, z1);

            double x0y = Hash.Lerp(Hash.Lerp(v000.X, v100.X, xs), Hash.Lerp(v010.X, v110.X, xs), ys);
            double y0y = Hash.Lerp(Hash.Lerp(v000.Y, v100.Y, xs), Hash.Lerp(v010.Y, v110.Y, xs), ys);
            double z0y = Hash.Lerp(Hash.Lerp(v000.Z, v100.Z, xs), Hash.Lerp(v010.Z, v110.Z, xs), ys);
            double x1y = Hash.Lerp(Hash.Lerp(v001.X, v101.X, xs), Hash.Lerp(v011.X, v111.X, xs), ys);
            double y1y = Hash.Lerp(Hash.Lerp(v001.Y, v101.Y, xs), Hash.Lerp(v011.Y, v111.Y, xs), ys);
            double z1y = Hash.Lerp(Hash.Lerp(v001.Z, v101.Z, xs), Hash.Lerp(v011.Z, v111.Z, xs), ys);
            return (
                (Hash.Lerp(x0y, x1y, zs) * amp) + x,
                (Hash.Lerp(y0y, y1y, zs) * amp) + y,
                (Hash.Lerp(z0y, z1y, zs) * amp) + z);
        }
    }
}
