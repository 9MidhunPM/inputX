using System.IO;
using InputX.Core;

namespace InputX.App;

internal sealed record Preferences(int Version, bool Left, bool Large, bool Contrast, int StopKey, int ScanMs, string[] Order,
    int SwitchKey=0, bool Voice=false, bool Narrate=false)
{
    public static Preferences Default => new(1, false, false, false, 10, 1500, []);
}

internal sealed class LocalStore(string root) : IProfileStore
{
    public string? Warning { get; private set; }
    public static byte[] ReadBytes(string path)
    {
        using var file = File.OpenRead(path);
        SafeJson.Require(file.Length <= 65536, "Choose a file under 64 KiB.");
        var bytes = new byte[file.Length];
        file.ReadExactly(bytes);
        return bytes;
    }

    public static void Replace(string path, byte[] data)
    {
        var folder = Path.GetDirectoryName(path)!;
        Directory.CreateDirectory(folder);
        var temp = Path.Combine(folder, Path.GetRandomFileName());
        try
        {
            using (var file = new FileStream(temp, FileMode.CreateNew, FileAccess.Write, FileShare.None))
            {
                file.Write(data);
                file.Flush(true);
            }
            File.Move(temp,path,true);
        }
        finally { if (File.Exists(temp)) File.Delete(temp); }
    }

    public T? Read<T>(string name, Func<byte[],T> parse) where T:class
    {
        string path = Path.Combine(root, name);
        if (!File.Exists(path)) return null;
        try { return parse(ReadBytes(path)); }
        catch (InvalidDataException)
        {
            Warning = "Unsupported local data. Review the quarantined file in your InputX data folder.";
            File.Move(path, path + "." + Guid.NewGuid().ToString("N") + ".invalid");
            return null;
        }
    }

    public void SaveData<T>(string name, T value) => Replace(Path.Combine(root,name), SafeJson.Write(value));
    public void Forget(string name) => File.Delete(Path.Combine(root,name));

    public Preferences PreferencesOrDefault() => Read("preferences.json", bytes =>
    {
        var p = SafeJson.Read<Preferences>(bytes);
        SafeJson.Require(p.Version == 1 && p.StopKey is >= 6 and <= 11 && p.ScanMs is >= 500 and <= 5000 &&
            (p.SwitchKey==0 || p.SwitchKey is >=6 and <=11 && p.SwitchKey!=p.StopKey) &&
            p.Order.Length <= 64 && p.Order.All(Profiles.Slots.Contains), "Check preferences.");
        return p;
    }) ?? Preferences.Default;

    public IEnumerable<Profile> ProfilesOnDisk()
    {
        if (!Directory.Exists(root)) yield break;
        foreach (var path in Directory.EnumerateFiles(root, "p_*.json"))
        {
            var data = Read(Path.GetFileName(path), b => Profiles.Read(b));
            if (data != null && path == Path.Combine(root, data.ProfileId+".json")) yield return data;
        }
    }

    public void Delete(string id)
    {
        if (Profiles.ValidId(id,'p')) Forget(id+".json");
    }

    public void Save(Profile profile)
    {
        var bytes = Profiles.Write(profile);
        string path = Path.Combine(root,profile.ProfileId+".json");
        if (File.Exists(path))
        {
            var current = Profiles.Read(ReadBytes(path));
            SafeJson.Require(current.Revision < profile.Revision || bytes.SequenceEqual(Profiles.Write(current)),
                "A different version is saved. Open it to review before saving.");
        }
        Replace(path,bytes);
    }
}
