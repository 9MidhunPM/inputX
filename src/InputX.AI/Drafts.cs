using System.Text;
using InputX.Core;
using static InputX.Core.SafeJson;

namespace InputX.AI;

public static class Drafts
{
    private const string Invalid = "Response did not match the reviewed request.";

    public static Discovery Discover(string text)
    {
        var d=Read<Discovery>(Encoding.UTF8.GetBytes(text));
        Require(!d.Rows.IsDefault && d.Rows.Length<=24 && Text(d.PageNote,160,true),Invalid);
        foreach (var row in d.Rows)
            Require(row != null && row.Status is "visible" or "ambiguous" or "unsupported" &&
                Text(row.Label,60,true) && Text(row.BindingText,40,true) && Text(row.Evidence,120,true),Invalid);
        return d;
    }

    public static ProposedBoard Arrange(string text,IReadOnlyCollection<string> ids)
    {
        var b=Read<ProposedBoard>(Encoding.UTF8.GetBytes(text));
        Require(ids.Count is >= 1 and <= 64 && !b.Tiles.IsDefault && b.Tiles.Length==ids.Count,Invalid);
        HashSet<string> remaining=new(ids), used=[];
        foreach (var t in b.Tiles)
            Require(t != null && remaining.Remove(t.ActionId) && Profiles.Slots.Contains(t.Slot) &&
                (t.Slot=="custom" || used.Add(t.Slot)),Invalid);
        Require(remaining.Count==0,Invalid);
        return b;
    }

    public static Advice Suggest(string text,IReadOnlyCollection<string> ids,bool explain)
    {
        var a=Read<Advice>(Encoding.UTF8.GetBytes(text));
        Require(Text(a.Message,160) && Text(a.Evidence,120,true),Invalid);
        if (a.Kind=="suggest") Require(!explain && ids.Count(id=>id==a.ActionId)==1 && Text(a.Evidence,120),Invalid);
        else Require(a.Kind is "hint" or "clarify" or "unsupported" && a.ActionId=="",Invalid);
        return a;
    }

    public static VisualPlan Navigate(string text,IReadOnlyCollection<string> ids)
    {
        var p=Read<VisualPlan>(Encoding.UTF8.GetBytes(text));
        Require(Text(p.Target,80,true) && Text(p.Evidence,160) && p.Confidence is >=0 and <=1 &&
            p.Kind is "locate" or "face" or "approach" or "follow" or "act" or "stop" or "clarify" or "unsupported" &&
            p.After is "none" or "look_up" or "interact" or "enter" &&
            (p.After=="none" || p.Kind=="approach") &&
            (p.Kind=="act" ? ids.Count(id=>id==p.ActionId)==1 : p.ActionId==""),Invalid);
        var b=p.Box;
        Require(b.Left is >=0 and <=1 && b.Right is >=0 and <=1 && b.Top is >=0 and <=1 && b.Bottom is >=0 and <=1 &&
            p.Anchor.U is >=0 and <1 && p.Anchor.V is >=0 and <1,Invalid);
        if (p.Kind is "locate" or "face" or "approach" or "follow")
            Require(Text(p.Target,80) && b.Right-b.Left>=.01 && b.Bottom-b.Top>=.01 &&
                p.Anchor.U>=b.Left && p.Anchor.U<=b.Right && p.Anchor.V>=b.Top && p.Anchor.V<=b.Bottom,Invalid);
        return p;
    }
}
