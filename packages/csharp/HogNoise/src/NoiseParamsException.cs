// The record's refusal: its kind, the field it names, and while the port is built in increments, what it has not got.
using System;
using System.Collections.Generic;

namespace HogNoise
{
    /// <summary>A record refused: a value it never takes (<see cref="ParamsErrorKind.Invalid"/>), or a combination not
    /// built yet (<see cref="ParamsErrorKind.Unsupported"/>).</summary>
    public sealed class NoiseParamsException : Exception
    {
        private static readonly string[] NoneUnported = Array.Empty<string>();

        internal NoiseParamsException(ParamsErrorKind kind, string? field, string message)
            : this(kind, field, message, NoneUnported)
        {
        }

        internal NoiseParamsException(ParamsErrorKind kind, string? field, string message, IReadOnlyList<string> unported)
            : base(message)
        {
            Kind = kind;
            Field = field;
            Unported = unported;
        }

        /// <summary>Why the record was refused.</summary>
        public ParamsErrorKind Kind { get; }

        /// <summary>The schema's name of the field the refusal is for, or null when it names none (an unknown key).</summary>
        public string? Field { get; }

        /// <summary>Every capability of the record this build has not ported, in the order noise, fractal,
        /// <c>warp</c>, <c>perturb</c> (<c>noise:CELLULAR</c>); empty for any other refusal. The harness judges it
        /// against the pending list (the spec's S8, amended by increment 1's plan); increment 3 removes it.</summary>
        internal IReadOnlyList<string> Unported { get; }
    }
}
