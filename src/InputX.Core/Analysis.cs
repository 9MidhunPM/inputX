using System.Collections.Immutable;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace InputX.Core;

public enum Analysis { Discover, Arrange, Explain, Suggest, Navigate, Decide }
public enum Problem { None, Access, Consent, Limit, Busy, Cancelled, Timeout, Invalid, Offline }
public sealed record RowDraft(string Label,string BindingText,string Evidence,string Status)
{
    [JsonIgnore] public string? Candidate => Status == "visible" && !string.IsNullOrWhiteSpace(Label) &&
        !string.IsNullOrWhiteSpace(Evidence) ? Profiles.Codes.FirstOrDefault(c =>
            string.Equals(c,BindingText.Trim(),StringComparison.OrdinalIgnoreCase)) : null;
}
public sealed record Discovery(ImmutableArray<RowDraft> Rows,string PageNote);
public sealed record ProposedTile(string ActionId,string Slot);
public sealed record ProposedBoard(ImmutableArray<ProposedTile> Tiles);
public sealed record Advice(string Kind,string ActionId,string Message,string Evidence);
public sealed record Answer(Problem Problem=Problem.None,Discovery? Discovery=null,ProposedBoard? Board=null,
    Advice? Advice=null,VisualPlan? Plan=null,VisualDecision? Decision=null);
public sealed record Mark(double U,double V);
public sealed record NormalBox(double Left,double Top,double Right,double Bottom);
public sealed record VisualPlan(string Kind,string Target,string Evidence,double Confidence,NormalBox Box,
    Mark Anchor,string ActionId,string After);
public sealed record VisualDecision(double Visible,string Side,double SideConfidence,double Near,double Blocked,
    string Next,double NextConfidence,double Ready=0);

/// Only these exact fields can be reviewed for a single request. The local catalogue is projected, never serialized.
public sealed class Payload
{
    private int consent;
    public Analysis Task { get; }
    public ImmutableArray<string> Ids { get; }
    public string Text { get; }
    public ImmutableArray<byte> Png { get; }
    public string After { get; }
    public Payload(Analysis task, IEnumerable<Tile> catalog, string request,string goal, ImmutableArray<byte> png,
        Mark? point=null,string after="none")
    {
        Task=task;
        SafeJson.Require(after=="none" || task==Analysis.Decide && after is "interact" or "look_up" or "enter",
            "Unknown visual check.");
        After=after;
        SafeJson.Require(Enum.IsDefined(task) && SafeJson.Text(request,300,true) && SafeJson.Text(goal,120,true),"Check the request length.");
        var actions = catalog.Where(a=>a.Verified).Select(a=>new { id=a.Id,label=a.Label }).ToArray();
        Ids=[..actions.Select(a=>a.id)];
        SafeJson.Require(Ids.Length<=64 && Ids.Distinct().Count()==Ids.Length &&
            actions.All(a=>Profiles.ValidId(a.id,'a') && SafeJson.Text(a.label,36)), "Review your controls.");
        SafeJson.Require(!png.IsDefault && png.Length<=2*1024*1024 && (png.IsEmpty ||
            png.AsSpan().StartsWith(new byte[]{137,80,78,71,13,10,26,10})), "Choose a smaller PNG crop.");
        SafeJson.Require(point == null || !png.IsEmpty && point.U is >= 0 and < 1 && point.V is >= 0 and < 1,"Point outside the crop.");
        Png=png;
        var fields = new Dictionary<string,object> { ["operation"]=task.ToString().ToLowerInvariant() };
        if (task==Analysis.Discover)
            SafeJson.Require(!png.IsEmpty && point==null && actions.Length==0,"Approve a controls crop.");
        if (task==Analysis.Arrange)
            SafeJson.Require(png.IsEmpty && actions.Length>0,"Review controls before arranging.");
        if (task is Analysis.Navigate or Analysis.Decide)
            SafeJson.Require(!png.IsEmpty && SafeJson.Text(request,300) && (task==Analysis.Navigate ?
                point==null : point!=null && actions.Length==0),"Check the command and its picture.");
        if (task is Analysis.Suggest or Analysis.Arrange or Analysis.Navigate) fields["actions"]=actions;
        if (task is Analysis.Suggest or Analysis.Explain or Analysis.Navigate or Analysis.Decide)
        {
            if (request.Length>0) fields["request"]=request;
            if (goal.Length>0) fields["goal"]=goal;
            if (point!=null) fields["point"]=new { u=point.U,v=point.V };
        }
        Text=JsonSerializer.Serialize(fields);
    }
    public Payload Approve() { Interlocked.CompareExchange(ref consent,1,0); return this; }
    public bool TakeConsent() => Interlocked.CompareExchange(ref consent,2,1)==1;
}

public interface IPlanner
{
    Task<Answer> PlanAsync(Payload reviewed,CancellationToken token);
}

public sealed class FixturePlanner(Func<Payload,Answer> resolve) : IPlanner
{
    public Task<Answer> PlanAsync(Payload reviewed, CancellationToken token) =>
        System.Threading.Tasks.Task.FromResult(token.IsCancellationRequested ? new(Problem.Cancelled) :
            !reviewed.TakeConsent() ? new(Problem.Consent) : resolve(reviewed));
}
