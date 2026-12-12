using System.Collections.Immutable;
using static InputX.Core.SafeJson;

namespace InputX.Core;

public enum Change { New, Changed, Same, Duplicate, Conflict, Unclear }
public sealed record Difference(RowDraft Row,Tile? Existing,Change Status);

public static class Board
{
    public static Difference[] Changes(Profile profile, Discovery page)
    {
        return page.Rows.Select(r =>
        {
            string name=Phrase(r.Label);
            var old = profile.Actions.SingleOrDefault(a=>Phrase(a.Label)==name);
            var sameLabel=page.Rows.Where(other=>Phrase(other.Label)==name).ToArray();
            var status = r.Candidate==null || r.Label.Length>36 ? Change.Unclear :
                sameLabel.Length>1 ? sameLabel.Any(d=>d.Candidate!=r.Candidate) ? Change.Conflict : Change.Duplicate :
                old?.Binding.Code==r.Candidate ? Change.Same :
                profile.Actions.Any(a=>a.Binding.Code==r.Candidate && a.Id!=old?.Id) ||
                page.Rows.Count(x=>x.Candidate==r.Candidate)>1 ? Change.Conflict :
                old==null ? Change.New : Change.Changed;
            return new Difference(r,old,status);
        }).ToArray();
    }

    public static Profile Build(Profile profile, ProposedBoard? suggestion, IEnumerable<string> pinned)
    {
        Profiles.Validate(profile);
        Require(profile.Revision<int.MaxValue && profile.Actions.All(a=>a.Verified),"Review each control first.");
        var proposed=suggestion?.Tiles ?? [..profile.Actions.Select(a=>new ProposedTile(a.Id,a.Slot))];
        var positions=pinned.ToList();
        var byId=profile.Actions.ToDictionary(x=>x.Id);
        HashSet<string> slots=[], ids=[];
        Require(proposed.Length==profile.Actions.Length && proposed.All(t=>t!=null &&
            byId.ContainsKey(t.ActionId) && ids.Add(t.ActionId) && Profiles.Slots.Contains(t.Slot) &&
            (t.Slot=="custom" || slots.Add(t.Slot))),"Check board roles and controls.");
        var reserved=profile.Actions.Select(a=>a.Slot).Where(s=>s!="custom").ToHashSet();
        var arranged=proposed.Select(t=>
        {
            var a=byId[t.ActionId];
            var slot=a.Slot=="custom" && !reserved.Contains(t.Slot) ? t.Slot : a.Slot;
            return a with { Slot=slot,Icon=a.Icon=="custom" ? slot : a.Icon };
        }).OrderBy(a=>a.Slot!="custom" && positions.Contains(a.Slot) ? positions.IndexOf(a.Slot) : int.MaxValue);
        return Profiles.Validate(profile with { Actions=[..arranged],Revision=profile.Revision+1 });
    }

    public static bool CanApply(Profile current,Profile draft) =>
        current.ProfileId==draft.ProfileId && draft.Revision==current.Revision+1 &&
        current.Actions.Length==draft.Actions.Length && current.Actions.All(a=>a.Verified &&
            draft.Actions.Count(d=>d.Id==a.Id && d.Binding==a.Binding && a.Label==d.Label &&
                a.Aliases.SequenceEqual(d.Aliases) && a.Source==d.Source && d.Verified)==1);
}
