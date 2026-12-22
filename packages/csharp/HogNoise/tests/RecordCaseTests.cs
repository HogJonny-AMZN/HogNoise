// Every record case of spec/params.cases.json, and the schema's defaults, values and aliases (the spec's
// RecordCaseTests; the plan's Task 3). All 56 cases run, not some.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text;
using System.Text.Json;
using HogNoise.Tests.Common;
using NUnit.Framework;

namespace HogNoise.Tests
{
    public class RecordCaseTests
    {
        private delegate bool TryParse<T>(string name, out T value);

        private static JsonElement Cases() => Json.Parse(PortSpec.Verified("params.cases.json"));

        private static JsonElement Schema() => Json.Parse(PortSpec.Verified("params.schema.json"));

        /// <summary>A case's input as FromFields takes it: a JSON value read by the spec's number rule, a
        /// non-finite string decoded where the case's <c>nonfinite</c> names the field.</summary>
        private static List<KeyValuePair<string, object?>> Input(JsonElement c)
        {
            var nonfinite = c.GetProperty("nonfinite").EnumerateArray().Select(v => v.GetString()).ToList();
            var input = new List<KeyValuePair<string, object?>>();
            foreach (JsonProperty field in c.GetProperty("input").EnumerateObject())
            {
                object? value = nonfinite.Contains(field.Name)
                    ? Json.NonFinite(field.Name, field.Value.GetString())
                    : Json.Value(field.Value);
                input.Add(new KeyValuePair<string, object?>(field.Name, value));
            }
            return input;
        }

        /// <summary>Whether ours is the JSON value exactly: an integer a long, a float a double equal bit for bit,
        /// a name the name.</summary>
        private static bool Same(JsonElement json, object ours)
        {
            object? want = json.ValueKind == JsonValueKind.Number || json.ValueKind == JsonValueKind.String
                ? Json.Value(json)
                : null;
            return (want, ours) switch
            {
                (long w, long o) => w == o,
                (double w, double o) => BitConverter.DoubleToInt64Bits(w) == BitConverter.DoubleToInt64Bits(o),
                (string w, string o) => string.Equals(w, o, StringComparison.Ordinal),
                _ => false,
            };
        }

        private static string Show(object? value) => value switch
        {
            double d => d.ToString("R", CultureInfo.InvariantCulture) + " (double)",
            long l => l.ToString(CultureInfo.InvariantCulture) + " (long)",
            null => "null",
            _ => $"{value} ({value.GetType().Name})",
        };

        [Test]
        public void EveryRecordCaseRunsAndHoldsItsOutcome()
        {
            JsonElement cases = Cases();
            var failures = new List<string>();
            int ran = 0;
            foreach (JsonElement c in cases.GetProperty("accepted").EnumerateArray())
            {
                ran++;
                Accepted(c, failures);
            }
            foreach (JsonElement c in cases.GetProperty("refused").EnumerateArray())
            {
                ran++;
                Refused(c, failures);
            }
            Assert.That(failures, Is.Empty, $"{failures.Count} mismatches:\n{string.Join("\n", failures)}");
            Assert.That(ran, Is.EqualTo(56), "every record case of the port spec runs: 41 accepted, 15 refused");
        }

        private static void Accepted(JsonElement c, List<string> failures)
        {
            string id = c.GetProperty("id").GetString()!;
            NoiseParams p;
            try
            {
                p = NoiseParams.FromFields(Input(c));
            }
            catch (NoiseParamsException e)
            {
                failures.Add($"{id}: refused ({e.Message})");
                return;
            }
            JsonElement normalised = c.GetProperty("normalised");
            var ours = p.ToFields();
            if (ours.Count != normalised.EnumerateObject().Count())
            {
                failures.Add($"{id}: {ours.Count} fields, the case {normalised.EnumerateObject().Count()}");
            }
            foreach (var field in ours)
            {
                if (!normalised.TryGetProperty(field.Key, out JsonElement want) || !Same(want, field.Value))
                {
                    failures.Add($"{id}: {field.Key} is {Show(field.Value)}, the case says {want}");
                }
            }
            JsonElement derived = c.GetProperty("derived");
            var checks = new (string Name, object Value)[]
            {
                ("fractal_bounding", p.FractalBounding()),
                ("transform_3d", p.NoiseTransform3D().Name()),
                ("warp_transform_3d", p.WarpTransform3D().Name()),
                ("noise_fractal_type", p.NoiseFractalType().Name()),
                ("warp_fractal", p.WarpFractal()),
            };
            foreach (var (name, value) in checks)
            {
                if (!Same(derived.GetProperty(name), value))
                {
                    failures.Add($"{id}: {name} is {Show(value)}, the case says {derived.GetProperty(name)}");
                }
            }
            var want28 = derived.GetProperty("kernel_args").EnumerateArray().ToList();
            var args = p.KernelArgs();
            if (args.Count != want28.Count)
            {
                failures.Add($"{id}: kernel_args has {args.Count} values, the case {want28.Count}");
                return;
            }
            for (int i = 0; i < args.Count; i++)
            {
                if (!Same(want28[i], args[i]))
                {
                    failures.Add($"{id}: kernel_args[{i}] is {Show(args[i])}, the case says {want28[i]}");
                }
            }
        }

        private static void Refused(JsonElement c, List<string> failures)
        {
            string id = c.GetProperty("id").GetString()!;
            ParamsErrorKind kind = c.GetProperty("kind").GetString() switch
            {
                "invalid" => ParamsErrorKind.Invalid,
                "unsupported" => ParamsErrorKind.Unsupported,
                var other => throw new InvalidOperationException($"{id}: {other} is no kind"),
            };
            string? field = c.TryGetProperty("field", out JsonElement f) && f.ValueKind == JsonValueKind.String
                ? f.GetString()
                : null;
            try
            {
                NoiseParams.FromFields(Input(c));
                failures.Add($"{id}: accepted");
            }
            catch (NoiseParamsException e)
            {
                if (e.Kind != kind || !string.Equals(e.Field, field, StringComparison.Ordinal))
                {
                    failures.Add($"{id}: refused as {e.Kind} on {e.Field ?? "no field"} ({e.Message}); the case says {kind} on {field ?? "no field"}");
                }
            }
        }

        [Test]
        public void TheDefaultRecordIsTheSchemasDefaultsInItsFieldOrder()
        {
            JsonElement schema = Schema();
            var order = schema.GetProperty("x-field-order").EnumerateArray().Select(v => v.GetString()!).ToList();
            var ours = new NoiseParams().ToFields();
            Assert.That(ours.Select(f => f.Key).ToList(), Is.EqualTo(order), "ToFields gives the schema's x-field-order");
            foreach (var field in ours)
            {
                JsonElement want = schema.GetProperty("properties").GetProperty(field.Key).GetProperty("default");
                Assert.That(Same(want, field.Value), Is.True, $"{field.Key}: the default is {Show(field.Value)}, the schema says {want}");
            }
        }

        [Test]
        public void EveryEnumMatchesItsSchemaDefinition()
        {
            JsonElement defs = Schema().GetProperty("$defs");
            CheckEnum<NoiseType>(defs, "NoiseType", v => v.Name(), EnumNames.TryFromName, EnumNames.TryFromAlias);
            CheckEnum<FractalType>(defs, "FractalType", v => v.Name(), EnumNames.TryFromName, EnumNames.TryFromAlias);
            CheckEnum<Rotation3D>(defs, "Rotation3D", v => v.Name(), EnumNames.TryFromName, null);
            CheckEnum<DomainWarpType>(defs, "DomainWarpType", v => v.Name(), EnumNames.TryFromName, EnumNames.TryFromAlias);
            CheckEnum<PerturbType>(defs, "PerturbType", v => v.Name(), EnumNames.TryFromName, EnumNames.TryFromAlias);
            CheckEnum<CellularDistance>(defs, "CellularDistance", v => v.Name(), EnumNames.TryFromName, EnumNames.TryFromAlias);
            CheckEnum<CellularReturn>(defs, "CellularReturn", v => v.Name(), EnumNames.TryFromName, EnumNames.TryFromAlias);
            CheckEnum<Transform3D>(defs, "Transform3D", v => v.Name(), EnumNames.TryFromName, null);
        }

        private static void CheckEnum<T>(JsonElement defs, string name, Func<T, string> nameOf, TryParse<T> fromName, TryParse<T>? fromAlias)
            where T : struct, Enum
        {
            JsonElement def = defs.GetProperty(name);
            var names = def.GetProperty("enum").EnumerateArray().Select(v => v.GetString()!).ToList();
            var members = Enum.GetValues<T>();
            Assert.That(members.Select(nameOf).ToList(), Is.EqualTo(names), $"{name}: the member names, in order");
            foreach (T member in members)
            {
                long want = def.GetProperty("x-values").GetProperty(nameOf(member)).GetInt64();
                Assert.That(Convert.ToInt64(member, CultureInfo.InvariantCulture), Is.EqualTo(want), $"{name}.{member}: x-values");
                Assert.That(fromName(nameOf(member), out T back), Is.True, $"{name}: TryFromName({nameOf(member)})");
                Assert.That(back, Is.EqualTo(member), $"{name}: TryFromName({nameOf(member)})");
            }
            Assert.That(fromName("NOT_A_MEMBER", out _), Is.False, $"{name}: TryFromName refuses a name not there");
            Assert.That(fromName(nameOf(members[0]).ToLowerInvariant(), out _), Is.False, $"{name}: TryFromName is exact");
            bool hasAliases = def.TryGetProperty("x-aliases", out JsonElement aliases);
            Assert.That(fromAlias != null, Is.EqualTo(hasAliases), $"{name}: TryFromAlias exactly where the schema gives x-aliases");
            if (fromAlias == null)
            {
                return;
            }
            foreach (JsonProperty alias in aliases.EnumerateObject())
            {
                Assert.That(fromName(alias.Value.GetString()!, out T want), Is.True, $"{name}: {alias.Value}");
                Assert.That(fromAlias(alias.Name, out T got), Is.True, $"{name}: TryFromAlias({alias.Name})");
                Assert.That(got, Is.EqualTo(want), $"{name}: TryFromAlias({alias.Name})");
                Assert.That(fromAlias(alias.Name.ToUpperInvariant(), out T upper), Is.True, $"{name}: aliases ignore case");
                Assert.That(upper, Is.EqualTo(want), $"{name}: aliases ignore case");
            }
            Assert.That(fromAlias("not_an_alias", out _), Is.False, $"{name}: TryFromAlias refuses an alias not there");
        }

        [Test]
        public void TheReaderTakesAJsonIntegerAsALongAndAnyOtherNumberAsADouble()
        {
            using var doc = JsonDocument.Parse(Encoding.UTF8.GetBytes("[3, 3.0, 1e2, -2, 2147483648, 1E-3]"));
            var values = doc.RootElement.EnumerateArray().Select(Json.Value).ToList();
            Assert.That(values, Is.EqualTo(new object[] { 3L, 3.0, 100.0, -2L, 2147483648L, 0.001 }));
            Assert.That(values.Select(v => v!.GetType()), Is.EqualTo(new[] { typeof(long), typeof(double), typeof(double), typeof(long), typeof(long), typeof(double) }));
        }
    }
}
