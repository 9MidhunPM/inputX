using System.Collections.Immutable;
using System.Diagnostics.CodeAnalysis;
using System.Globalization;
using System.Text;
using System.Text.Json;
using System.Text.Json.Serialization;
using System.Text.RegularExpressions;

namespace InputX.Core;

public sealed record Binding(string Code, string Mode, int DurationMs)
{
    [JsonIgnore] public bool Mouse => Code is "MouseLeft" or "MouseRight";
    [JsonIgnore] public bool Valid => Profiles.Codes.Contains(Code) &&
        (Mode == "tap" && DurationMs == 0 || Mode == "hold" && !Mouse && DurationMs is >= 50 and <= 750);
}

public sealed record Tile(string Id, string Slot, string Label, string Icon, ImmutableArray<string> Aliases,
    Binding Binding, string Source, bool Verified);
public sealed record Profile(int SchemaVersion, string ProfileId, string Name, int Revision, ImmutableArray<Tile> Actions);

public static class SafeJson
{
    private static readonly JsonSerializerOptions Options = new()
    {
        AllowDuplicateProperties = false, MaxDepth = 12, RespectNullableAnnotations = true,
        RespectRequiredConstructorParameters = true, PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower,
        UnmappedMemberHandling = JsonUnmappedMemberHandling.Disallow
    };

    public static T Read<T>(ReadOnlySpan<byte> data, int limit = 65536)
    {
        if (data.Length > limit) throw new InvalidDataException("File is too large.");
        try { return JsonSerializer.Deserialize<T>(data, Options) ?? throw new InvalidDataException("Missing data."); }
        catch (Exception e) when (e is JsonException or ArgumentException or InvalidOperationException or FormatException)
        { throw new InvalidDataException("Check the file format and required fields."); }
    }

    public static byte[] Write<T>(T value) => JsonSerializer.SerializeToUtf8Bytes(value, Options);

    public static bool Text([NotNullWhen(true)] string? s, int max, bool allowEmpty = false) =>
        s is not null && s.Length <= max && (allowEmpty || !string.IsNullOrWhiteSpace(s)) &&
        !s.Any(c => char.IsControl(c) || char.GetUnicodeCategory(c) is UnicodeCategory.Format or
            UnicodeCategory.LineSeparator or UnicodeCategory.ParagraphSeparator);

    public static string Phrase(string value) => string.Join(' ', value.Normalize(NormalizationForm.FormKC)
        .ToUpperInvariant().Split((char[]?)null, StringSplitOptions.RemoveEmptyEntries));
    public static void Require([DoesNotReturnIf(false)] bool valid, string reason)
    {
        if (!valid) throw new InvalidDataException(reason);
    }
}

public static class Profiles
{
    public static ImmutableArray<string> Codes { get; } =
        [.. "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789".Select(c => c.ToString()), "Up","Down","Left","Right","Space","MouseLeft","MouseRight"];
    public static ImmutableArray<string> Slots { get; } =
        ["custom","up","down","left","right","forward","backward","interact","jump","inventory","open","undo","select"];
    public static string NewId() => "a_" + Guid.NewGuid().ToString("N");
    public static Profile Empty(string name) => new(1, "p_" + Guid.NewGuid().ToString("N"), name, 1, []);
    public static Profile Read(ReadOnlySpan<byte> data) => Validate(SafeJson.Read<Profile>(data));
    public static Profile Import(ReadOnlySpan<byte> data)
    {
        var parsed = Read(data);
        return Empty(parsed.Name) with { Actions = [.. parsed.Actions.Select(x => x with { Verified = false })] };
    }

    public static byte[] Write(Profile value)
    {
        var bytes = SafeJson.Write(Validate(value));
        SafeJson.Require(bytes.Length <= 65536, "Profile exceeds 64 KiB.");
        return bytes;
    }

    public static bool ValidId(string? id, char prefix) => id is {Length: >= 6 and <= 38} && id[0] == prefix &&
        id[1] == '_' && id.Skip(2).All(c => char.IsAsciiLetterLower(c) || char.IsAsciiDigit(c));

    public static Profile Validate(Profile p)
    {
        SafeJson.Require(p.SchemaVersion == 1 && ValidId(p.ProfileId, 'p') && p.Revision >= 1, "Unsupported profile or revision.");
        SafeJson.Require(SafeJson.Text(p.Name, 60), "Choose a profile name up to 60 characters.");
        SafeJson.Require(!p.Actions.IsDefault && p.Actions.Length is >= 1 and <= 64, "Choose 1 to 64 actions.");
        HashSet<string> ids = [], slots = [], codes = [], names = ["STOP", "STOP NOW", "CANCEL", "CONFIRM", "HELP", "CHANGE"];
        foreach (var a in p.Actions)
        {
            SafeJson.Require(a != null && ValidId(a.Id, 'a') && ids.Add(a.Id), "Invalid or repeated action ID.");
            SafeJson.Require(Slots.Contains(a.Slot) && (a.Slot == "custom" || slots.Add(a.Slot)), "Choose an unused role or custom.");
            SafeJson.Require(SafeJson.Text(a.Icon, 32) && Regex.IsMatch(a.Icon, "^[a-zA-Z0-9_-]+$"), "Choose a local picture.");
            SafeJson.Require(a.Source is "manual" or "reviewed_capture", "Unrecognised source.");
            SafeJson.Require(a.Binding is { Valid: true } && codes.Add(a.Binding.Code), "Choose one unused key or button. Holds need a keyboard key and 50–750 ms.");
            SafeJson.Require(SafeJson.Text(a.Label, 36) && names.Add(SafeJson.Phrase(a.Label)), "Choose a unique, non-reserved label up to 36 characters.");
            SafeJson.Require(!a.Aliases.IsDefault && a.Aliases.Length <= 8, "Keep up to eight phrases per action.");
            foreach (var alias in a.Aliases)
                SafeJson.Require(SafeJson.Text(alias, 32) && names.Add(SafeJson.Phrase(alias)), "Each phrase must be unique, non-reserved and up to 32 characters.");
        }
        return p;
    }
}
