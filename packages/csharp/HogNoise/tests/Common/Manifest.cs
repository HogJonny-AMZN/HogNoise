// The readers of the repository's records: the port spec under spec/, each file checked against its manifest's sha256
// before it is read (the spec's *The proof*).
using System;
using System.Buffers;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text.Json;

namespace HogNoise.Tests.Common
{
    /// <summary>Reading JSON as the port spec's readers read it (the spec's *Reading the port spec's JSON*).</summary>
    internal static class Json
    {
        // A JSON number is a float when its text has one of these (the spec's JSON number rule)
        private static readonly SearchValues<char> FloatMarks = SearchValues.Create(".eE");

        /// <summary>The root of a JSON document's bytes, kept past the document.</summary>
        internal static JsonElement Parse(byte[] data)
        {
            using var doc = JsonDocument.Parse(data);
            return doc.RootElement.Clone();
        }

        /// <summary>A JSON scalar as the record reads it: a number a <c>long</c> when its text has no <c>.</c>,
        /// <c>e</c> or <c>E</c>, as Python's <c>json</c> reads it, else a <c>double</c>; a string, a boolean, or null.</summary>
        /// <exception cref="InvalidDataException">For an object or an array.</exception>
        internal static object? Value(JsonElement json)
        {
            switch (json.ValueKind)
            {
                case JsonValueKind.Number:
                    string text = json.GetRawText();
                    return text.AsSpan().IndexOfAny(FloatMarks) < 0 ? json.GetInt64() : (object)json.GetDouble();
                case JsonValueKind.String:
                    return json.GetString();
                case JsonValueKind.True:
                    return true;
                case JsonValueKind.False:
                    return false;
                case JsonValueKind.Null:
                    return null;
                default:
                    throw new InvalidDataException($"{json.ValueKind} is not a value a record field takes");
            }
        }

        /// <summary>A non-finite float the port spec writes as a string (<c>NaN</c>, <c>Infinity</c>, <c>-Infinity</c>).</summary>
        /// <exception cref="InvalidDataException">For any other spelling.</exception>
        internal static double NonFinite(string field, string? text) => text switch
        {
            "NaN" => double.NaN,
            "Infinity" => double.PositiveInfinity,
            "-Infinity" => double.NegativeInfinity,
            _ => throw new InvalidDataException($"{field}: {text} is no non-finite spelling"),
        };
    }

    /// <summary>The port spec under <c>spec/</c>: its manifest, and its files read only after their sha256 is checked.</summary>
    internal static class PortSpec
    {
        /// <summary>The <c>spec/</c> folder.</summary>
        internal static string Folder => Path.Combine(Repository.Root, "spec");

        /// <summary>The parsed <c>spec/manifest.json</c>.</summary>
        internal static JsonElement Manifest() => Manifest(Folder);

        private static JsonElement Manifest(string folder)
        {
            using var doc = JsonDocument.Parse(File.ReadAllBytes(Path.Combine(folder, "manifest.json")));
            return doc.RootElement.Clone();
        }

        /// <summary>The bytes of <paramref name="relative"/> under <c>spec/</c>, after their sha256 is the manifest's.</summary>
        /// <exception cref="InvalidDataException">When the manifest has no digest for it, or the digest differs.</exception>
        internal static byte[] Verified(string relative) => Verified(Folder, relative);

        /// <summary>As <see cref="Verified(string)"/>, under <paramref name="folder"/>: the guard's own tests give it a
        /// copy to change.</summary>
        internal static byte[] Verified(string folder, string relative)
        {
            JsonElement files = Manifest(folder).GetProperty("files");
            if (!files.TryGetProperty(relative, out JsonElement digest))
            {
                throw new InvalidDataException($"spec/{relative}: spec/manifest.json lists no sha256 for it");
            }
            byte[] data = File.ReadAllBytes(Path.Combine(folder, relative));
            string found = Sha256(data);
            if (!string.Equals(found, digest.GetString(), StringComparison.Ordinal))
            {
                throw new InvalidDataException($"spec/{relative}: sha256 {found} is not spec/manifest.json's {digest.GetString()}");
            }
            return data;
        }

        /// <summary>The lowercase hex sha256 of <paramref name="data"/>.</summary>
        internal static string Sha256(byte[] data)
        {
            byte[] hash = SHA256.HashData(data);
            return Convert.ToHexString(hash).ToLowerInvariant();
        }

        /// <summary>Each value of a little-endian float32 file, as its bit pattern.</summary>
        internal static IReadOnlyList<uint> Bits(byte[] data)
        {
            var bits = new uint[data.Length / 4];
            for (int i = 0; i < bits.Length; i++)
            {
                bits[i] = BitConverter.ToUInt32(data, 4 * i);
            }
            return bits;
        }
    }

    /// <summary>How a grid point set's coordinates were made (the manifest's <c>from</c>).</summary>
    internal sealed class Grid
    {
        internal long[] Start { get; set; } = new long[3];
        internal int[] Shape { get; set; } = new int[3];
        internal double[] Scales { get; set; } = new double[3];
        internal char Order { get; set; } = 'C';
    }

    /// <summary>A point set: <see cref="Dims"/> axes of <see cref="Count"/> points, and its grid when it was made as one.</summary>
    internal sealed class PointSet
    {
        internal string Name { get; set; } = "";
        internal int Dims { get; set; }
        internal int Count { get; set; }
        internal float[][] Axes { get; set; } = Array.Empty<float[]>();
        internal Grid? From { get; set; }
    }

    /// <summary>One case of the manifest: its record, its point set, its output, its rule and its values.</summary>
    internal sealed class Case
    {
        internal string Id { get; set; } = "";
        internal string Set { get; set; } = "";
        internal NoiseParams Params { get; set; } = new NoiseParams();
        internal string PointSet { get; set; } = "";
        internal string Output { get; set; } = "";
        internal string File { get; set; } = "";
        internal JsonElement Compare { get; set; }
        internal float[] Values { get; set; } = Array.Empty<float>();
    }

    /// <summary>The vectors under <c>vectors/</c> (format 2), every file checked against the manifest's sha256 before it
    /// is read (<c>vectors/README.md</c>, <i>The manifest</i>), as the Rust harness's <c>load</c> reads them.</summary>
    internal sealed class Vectors
    {
        internal string Root { get; private set; } = "";
        internal Dictionary<string, PointSet> PointSets { get; } = new Dictionary<string, PointSet>(StringComparer.Ordinal);
        internal List<Case> Cases { get; } = new List<Case>();

        /// <summary>The manifest format this reader reads.</summary>
        internal const long Format = 2;

        private static readonly string[] Outputs = { "noise", "warp", "gradient" };
        private static readonly string[] Kinds = { "points", "shape", "advisory" };

        /// <summary>The repository's <c>vectors/</c>.</summary>
        internal static string Folder => Path.Combine(Repository.Root, "vectors");

        /// <summary>Read a vectors folder, checking every file against the manifest's digest before reading it.</summary>
        /// <exception cref="InvalidDataException">Naming what is wrong, for anything the reader refuses.</exception>
        internal static Vectors Load(string root)
        {
            string path = Path.Combine(root, "manifest.json");
            byte[] text;
            try
            {
                text = File.ReadAllBytes(path);
            }
            catch (Exception e) when (e is IOException || e is UnauthorizedAccessException)
            {
                throw new InvalidDataException($"{path}: cannot be read ({e.Message})", e);
            }
            JsonElement manifest;
            try
            {
                manifest = Json.Parse(text);
            }
            catch (JsonException e)
            {
                throw new InvalidDataException($"{path}: not JSON ({e.Message})", e);
            }
            if (manifest.ValueKind != JsonValueKind.Object)
            {
                throw new InvalidDataException($"{path}: not a JSON object");
            }
            string format = manifest.TryGetProperty("format", out JsonElement f) ? f.GetRawText() : "null";
            if (!string.Equals(format, Format.ToString(CultureInfo.InvariantCulture), StringComparison.Ordinal))
            {
                throw new InvalidDataException($"{root}: manifest format {format}, this reads {Format}");
            }
            if (!manifest.TryGetProperty("files", out JsonElement digests) || digests.ValueKind != JsonValueKind.Object)
            {
                throw new InvalidDataException("the manifest's 'files' is not an object");
            }
            var reader = new Reader(root, digests);
            var vectors = new Vectors { Root = root };
            if (!manifest.TryGetProperty("point_sets", out JsonElement sets) || sets.ValueKind != JsonValueKind.Object)
            {
                throw new InvalidDataException("the manifest's 'point_sets' is not an object");
            }
            foreach (JsonProperty set in sets.EnumerateObject())
            {
                vectors.PointSets[set.Name] = ReadPointSet(set.Name, set.Value, reader);
            }
            if (!manifest.TryGetProperty("cases", out JsonElement cases) || cases.ValueKind != JsonValueKind.Array)
            {
                throw new InvalidDataException("the manifest's 'cases' is not a list");
            }
            var ids = new HashSet<string>(StringComparer.Ordinal);
            foreach (JsonElement c in cases.EnumerateArray())
            {
                string id = c.ValueKind == JsonValueKind.Object
                    && c.TryGetProperty("id", out JsonElement i) && i.ValueKind == JsonValueKind.String
                    ? i.GetString()!
                    : "<no id>";
                Case read;
                try
                {
                    read = ReadCase(c, vectors.PointSets, reader);
                }
                catch (InvalidDataException e)
                {
                    throw new InvalidDataException($"{id}: {e.Message}", e);
                }
                if (!ids.Add(read.Id))
                {
                    throw new InvalidDataException($"duplicate case id {read.Id}");
                }
                vectors.Cases.Add(read);
            }
            return vectors;
        }

        /// <summary>The superscript digits Windows also takes after COM and LPT.</summary>
        private static readonly string[] Superscripts = { "\u00B9", "\u00B2", "\u00B3" };

        /// <summary>Windows' device names, which no part of a manifest path may be, ignoring case.</summary>
        private static readonly HashSet<string> Devices = new HashSet<string>(
            new[] { "CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$" }
                .Concat(Enumerable.Range(1, 9).Select(i => i.ToString(CultureInfo.InvariantCulture)).Concat(Superscripts)
                    .SelectMany(n => new[] { $"COM{n}", $"LPT{n}" })),
            StringComparer.OrdinalIgnoreCase);

        /// <summary>A manifest path, refused before use when it is empty, uses <c>\</c>, is absolute, has a <c>:</c> (a
        /// drive, or an NTFS stream), has a <c>..</c>, names a device, resolves through a link to outside the folder, or
        /// through a link that cannot be resolved.</summary>
        private static string Inside(string root, string rel)
        {
            string refusal = $"\"{rel}\": a manifest path is relative, uses '/', and stays inside the folder";
            if (rel.Length == 0 || rel.Contains('\\', StringComparison.Ordinal) || rel.Contains('\0', StringComparison.Ordinal)
                || rel.Contains(':', StringComparison.Ordinal) || rel.StartsWith('/')
                || Array.IndexOf(rel.Split('/'), "..") >= 0)
            {
                throw new InvalidDataException(refusal);
            }
            foreach (string part in rel.Split('/'))
            {
                // Windows opens a device for its name, whatever follows the first '.', and with trailing spaces or dots
                string stem = part.Split('.')[0].TrimEnd(' ');
                if (Devices.Contains(stem))
                {
                    throw new InvalidDataException($"\"{rel}\": {part} names a device, not a file, on Windows");
                }
            }
            string baseFull = Path.GetFullPath(root);
            string path = Path.Combine(baseFull, rel);
            // Each part of the path that is a link must resolve inside the folder; one that does not exist is the
            // reader's to report as missing
            string walked = baseFull;
            foreach (string part in rel.Split('/'))
            {
                walked = Path.Combine(walked, part);
                FileSystemInfo info = Directory.Exists(walked) ? new DirectoryInfo(walked) : new FileInfo(walked);
                if (info.LinkTarget == null)
                {
                    continue;
                }
                FileSystemInfo? target;
                try
                {
                    target = info.ResolveLinkTarget(returnFinalTarget: true);
                }
                catch (IOException e)
                {
                    // A cycle, or a chain too long to follow
                    throw new InvalidDataException($"\"{rel}\": a link that cannot be resolved ({e.Message})", e);
                }
                catch (UnauthorizedAccessException e)
                {
                    throw new InvalidDataException($"\"{rel}\": a link that cannot be resolved ({e.Message})", e);
                }
                string real = target == null ? "" : Path.GetFullPath(target.FullName);
                string prefix = baseFull.EndsWith(Path.DirectorySeparatorChar) ? baseFull : baseFull + Path.DirectorySeparatorChar;
                if (!real.StartsWith(prefix, StringComparison.Ordinal))
                {
                    throw new InvalidDataException($"\"{rel}\": resolves outside {baseFull}, so it stays inside the folder only by name");
                }
            }
            return path;
        }

        /// <summary>The reader of the manifest's float32 files, each checked against its digest first.</summary>
        private sealed class Reader
        {
            private readonly string _root;
            private readonly JsonElement _digests;

            internal Reader(string root, JsonElement digests)
            {
                _root = root;
                _digests = digests;
            }

            internal float[] Read(string rel, int count)
            {
                if (!_digests.TryGetProperty(rel, out JsonElement want) || want.ValueKind != JsonValueKind.String)
                {
                    throw new InvalidDataException($"{rel} is named in the manifest but has no digest in files");
                }
                string path = Inside(_root, rel);
                byte[] data;
                try
                {
                    data = File.ReadAllBytes(path);
                }
                catch (Exception e) when (e is FileNotFoundException || e is DirectoryNotFoundException)
                {
                    throw new InvalidDataException($"{rel}: missing", e);
                }
                catch (Exception e) when (e is IOException || e is UnauthorizedAccessException)
                {
                    throw new InvalidDataException($"{rel}: cannot be read ({e.Message})", e);
                }
                if (!string.Equals(PortSpec.Sha256(data), want.GetString(), StringComparison.Ordinal))
                {
                    throw new InvalidDataException($"{rel}: its sha256 does not match the manifest");
                }
                if (data.Length != (long)count * 4)
                {
                    throw new InvalidDataException($"{rel}: {data.Length / 4} float32 values, expected {count}");
                }
                var values = new float[count];
                for (int i = 0; i < count; i++)
                {
                    values[i] = BitConverter.ToSingle(data, 4 * i);
                }
                return values;
            }
        }

        private static int Positive(string name, JsonElement value, string what)
        {
            if (value.ValueKind == JsonValueKind.Number && Json.Value(value) is long n && n >= 1 && n <= int.MaxValue)
            {
                return (int)n;
            }
            string shown = value.ValueKind == JsonValueKind.Undefined ? "null" : value.GetRawText();
            throw new InvalidDataException($"point set {name}: {what} is {shown}, not a positive integer");
        }

        private static JsonElement Get(JsonElement obj, string key) =>
            obj.ValueKind == JsonValueKind.Object && obj.TryGetProperty(key, out JsonElement v) ? v : default;

        private static PointSet ReadPointSet(string name, JsonElement ps, Reader reader)
        {
            int dims = Positive(name, Get(ps, "dims"), "dims");
            int count = Positive(name, Get(ps, "count"), "count");
            if (dims != 2 && dims != 3)
            {
                throw new InvalidDataException($"point set {name}: dims is {dims}; a point set is 2 or 3 dimensional");
            }
            JsonElement axesNames = Get(ps, "axes");
            if (axesNames.ValueKind != JsonValueKind.Array)
            {
                throw new InvalidDataException($"point set {name}: no 'axes' list");
            }
            if (axesNames.GetArrayLength() != dims)
            {
                throw new InvalidDataException($"point set {name}: {axesNames.GetArrayLength()} axes for {dims} dims");
            }
            var axes = new List<float[]>();
            foreach (JsonElement axis in axesNames.EnumerateArray())
            {
                if (axis.ValueKind != JsonValueKind.String)
                {
                    throw new InvalidDataException($"point set {name}: an axis is not a path");
                }
                axes.Add(reader.Read(axis.GetString()!, count));
            }
            return new PointSet
            {
                Name = name,
                Dims = dims,
                Count = count,
                Axes = axes.ToArray(),
                From = ReadGrid(name, Get(ps, "from"), count),
            };
        }

        private static Grid? ReadGrid(string name, JsonElement from, int count)
        {
            if (from.ValueKind == JsonValueKind.Undefined || from.ValueKind == JsonValueKind.Null)
            {
                return null;
            }
            List<object?> Three(string key)
            {
                JsonElement v = Get(from, key);
                if (v.ValueKind != JsonValueKind.Array || v.GetArrayLength() != 3
                    || v.EnumerateArray().Any(e => e.ValueKind != JsonValueKind.Number))
                {
                    throw new InvalidDataException($"point set {name}: from.{key} is not three numbers");
                }
                return v.EnumerateArray().Select(Json.Value).ToList();
            }
            InvalidDataException Bad(string key) => new InvalidDataException($"point set {name}: from.{key} is not three numbers");
            long[] start = Three("start").Select(v => v is long n ? n : throw Bad("start")).ToArray();
            int[] shape = Three("shape").Select(v => v is long n && n >= 1 && n <= int.MaxValue ? (int)n : throw Bad("shape")).ToArray();
            double[] scales = Three("scales").Select(v => v is long n ? n : (double)v!).ToArray();
            if ((long)shape[0] * shape[1] * shape[2] != count)
            {
                throw new InvalidDataException($"point set {name}: from.shape [{string.Join(", ", shape)}] is not {count} points");
            }
            JsonElement order = Get(from, "order");
            char o;
            if (order.ValueKind == JsonValueKind.Undefined || (order.ValueKind == JsonValueKind.String && order.GetString() == "C"))
            {
                o = 'C';
            }
            else if (order.ValueKind == JsonValueKind.String && order.GetString() == "F")
            {
                o = 'F';
            }
            else
            {
                throw new InvalidDataException($"point set {name}: from.order is not 'C' or 'F'");
            }
            return new Grid { Start = start, Shape = shape, Scales = scales, Order = o };
        }

        private static Case ReadCase(JsonElement c, Dictionary<string, PointSet> pointSets, Reader reader)
        {
            string Text(string key)
            {
                JsonElement v = Get(c, key);
                return v.ValueKind == JsonValueKind.String
                    ? v.GetString()!
                    : throw new InvalidDataException($"its \"{key}\" is not a string");
            }
            string id = Text("id");
            string set = Text("set");
            string pointSet = Text("point_set");
            string output = Text("output");
            string file = Text("file");
            JsonElement raw = Get(c, "params");
            if (raw.ValueKind != JsonValueKind.Object)
            {
                throw new InvalidDataException("its 'params' is not an object");
            }
            var fields = new List<KeyValuePair<string, object?>>();
            foreach (JsonProperty field in raw.EnumerateObject())
            {
                JsonValueKind kind = field.Value.ValueKind;
                if (kind != JsonValueKind.Number && kind != JsonValueKind.String && kind != JsonValueKind.True
                    && kind != JsonValueKind.False)
                {
                    throw new InvalidDataException($"params.{field.Name} is {field.Value.GetRawText()}, not a value a record holds");
                }
                fields.Add(new KeyValuePair<string, object?>(field.Name, Json.Value(field.Value)));
            }
            NoiseParams p;
            try
            {
                p = NoiseParams.FromFields(fields);
            }
            catch (NoiseParamsException e)
            {
                throw new InvalidDataException($"malformed params ({e.Message})", e);
            }
            if (!pointSets.TryGetValue(pointSet, out PointSet? ps))
            {
                throw new InvalidDataException($"unknown point set \"{pointSet}\"");
            }
            if (Array.IndexOf(Outputs, output) < 0)
            {
                throw new InvalidDataException($"unknown output \"{output}\"");
            }
            JsonElement compare = Get(c, "compare");
            JsonElement kindOf = Get(compare, "kind");
            if (kindOf.ValueKind != JsonValueKind.String || Array.IndexOf(Kinds, kindOf.GetString()) < 0)
            {
                string shown = compare.ValueKind == JsonValueKind.Undefined ? "null" : compare.GetRawText();
                throw new InvalidDataException($"unknown comparison {shown}");
            }
            int width = output == "noise" ? 1 : ps.Dims;
            return new Case
            {
                Id = id,
                Set = set,
                Params = p,
                PointSet = pointSet,
                Output = output,
                File = file,
                Compare = compare,
                Values = reader.Read(file, ps.Count * width),
            };
        }
    }
}
