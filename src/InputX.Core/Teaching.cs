using System.Collections.Immutable;

namespace InputX.Core;

public interface IProfileStore
{
    IEnumerable<Profile> ProfilesOnDisk();
    void Save(Profile profile);
    void Delete(string profileId);
}

public sealed class Teaching
{
    private readonly HashSet<string> tried = [];
    public Profile Map { get; private set; }
    public bool Reviewed => Map.Actions.Length > 0 && Map.Actions.All(a => a.Verified);
    public Teaching(Profile data)
    {
        if (!data.Actions.IsEmpty) Profiles.Validate(data);
        Map = data with { Actions = [..data.Actions.Select(a => a with { Verified = false })] };
    }

    public void Edit(Tile proposed)
    {
        var tile = proposed with { Verified = false };
        var old = Map.Actions.SingleOrDefault(a => a.Id == tile.Id);
        Update(old == null ? Map.Actions.Add(tile) : Map.Actions.Replace(old, tile));
        tried.Remove(tile.Id);
    }

    public void Rename(string name)
    {
        SafeJson.Require(SafeJson.Text(name,60), "Choose a profile name.");
        Map = Map with { Name=name };
        Update(Map.Actions);
    }

    public void Remove(string id)
    {
        Update(Map.Actions.RemoveAll(a => a.Id == id));
        tried.Remove(id);
    }

    public void Move(string id, int direction)
    {
        var a = Map.Actions.Single(x => x.Id == id);
        int index = Math.Clamp(Map.Actions.IndexOf(a) + direction, 0, Map.Actions.Length-1);
        Update(Map.Actions.Remove(a).Insert(index, a));
    }

    public void ApplyBoard(Profile proposal)
    {
        SafeJson.Require(Board.CanApply(Map,proposal),"Your controls changed. Arrange again.");
        Map=Profiles.Validate(proposal);
        tried.Clear();
    }

    public void ApplyReviewedRows(ImmutableArray<Tile> rows, HashSet<string> chosen, RecordingSink sink, Func<long> next)
    {
        Profiles.Validate(Map with { Actions=rows });
        SafeJson.Require(chosen.Count>0 && chosen.Count==rows.Count(a=>chosen.Contains(a.Id)) &&
            Map.Actions.All(a=>rows.Any(r=>r.Id==a.Id)) &&
            rows.All(a=>chosen.Contains(a.Id) ? !a.Verified && a.Source=="reviewed_capture" :
                Map.Actions.Contains(a)), "Only the checked rows can change.");
        foreach (var tile in rows.Where(a=>chosen.Contains(a.Id)))
            SafeJson.Require(sink.Record(next(),tile),"Practice failed. Review again.");
        Update([..rows.Select(a=>chosen.Contains(a.Id) ? a with {Verified=true}:a)]);
        tried.Clear();
    }

    public void ApplyOrder(IEnumerable<string> preferred)
    {
        var order = preferred.ToList();
        var sorted = Map.Actions.OrderBy(a => a.Slot != "custom" && order.Contains(a.Slot) ? order.IndexOf(a.Slot) : int.MaxValue);
        if (!Map.Actions.SequenceEqual(sorted)) Update([..sorted]);
    }

    public bool Rehearse(string id, RecordingSink sink, long gesture)
    {
        var tile = Map.Actions.SingleOrDefault(a => a.Id == id);
        if (tile == null || !sink.Record(gesture, tile)) return false;
        tried.Add(id);
        return true;
    }
    public bool Approve(string id)
    {
        if (!tried.Remove(id)) return false;
        SetVerification(id, true);
        return true;
    }
    public void Reject(string id)
    {
        tried.Remove(id);
        SetVerification(id, false);
    }

    private void SetVerification(string id, bool value) =>
        Update([.. Map.Actions.Select(a => a.Id == id ? a with { Verified = value } : a)]);

    private void Update(ImmutableArray<Tile> actions)
    {
        SafeJson.Require(Map.Revision < int.MaxValue, "Revision limit reached. Import as a new profile.");
        var next = Map with { Actions = actions, Revision = Map.Revision + 1 };
        Map = actions.IsEmpty ? next : Profiles.Validate(next);
    }
}
