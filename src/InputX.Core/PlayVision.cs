namespace InputX.Core;

public sealed class CaptureUnavailableException() : Exception("A current game view is unavailable.");

/// A single submitted intent. Model output never contains timing, OS inputs or a queue.
public sealed partial class PlayVision(IClock clock, TargetLease lease, Profile profile, IFrameSource frames,
    IPlanner planner, Func<bool> current, Func<Frame,CancellationToken,Task<byte[]>> encode,
    Func<GameStep,long,CancellationToken,Task<bool>> send, Func<string,Frame?,VisualPlan?,Task> present)
{
    private int started;
    private long lastFrame;
    private void Check(CancellationToken token)
    {
        token.ThrowIfCancellationRequested();
        if (!current()) throw new OperationCanceledException("The command is no longer active.");
    }

    private async Task<Frame> Capture(CancellationToken token)
    {
        Check(token);
        try
        {
            using var raw=await frames.CaptureAsync(lease,token).ConfigureAwait(false);
            Check(token);
            SafeJson.Require(raw.Id>lastFrame && raw.Fresh(lease,clock.Milliseconds),"The current view could not be verified.");
            lastFrame=raw.Id;
            return Scene.Client(raw);
        }
        catch (OperationCanceledException) when (token.IsCancellationRequested || !current()) { throw; }
        catch (Exception e) when (e is InvalidDataException or InvalidOperationException or OperationCanceledException or
            UnauthorizedAccessException or System.Runtime.InteropServices.COMException) { throw new CaptureUnavailableException(); }
    }

    private async Task<Answer> Ask(Frame picture, string request, Mark? mark,CancellationToken token,string after="none",bool facing=false)
    {
        Check(token);
        byte[] png=await encode(picture,token).ConfigureAwait(false);
        try
        {
            var payload=mark==null ?
                new Payload(Analysis.Navigate,profile.Actions,request,"",[..png]) :
                new Payload(Analysis.Decide,[],request,"",[..png],mark,after,facing);
            Check(token);
            var answer=await planner.PlanAsync(payload.Approve(),token).ConfigureAwait(false);
            Check(token);
            return answer;
        }
        finally { Array.Clear(png); }
    }

    private static string Failure(Problem reason,bool checkpoint=false) => reason switch
    {
        Problem.Limit=>"Request limit reached. Use a local command.",
        Problem.Access=>"Check Luna access in Edit controls → Access.",
        Problem.Rejected=>checkpoint ? "OpenAI rejected the Decisions request. Stopped." :
            "OpenAI rejected the visual request. Stopped.",
        Problem.Timeout=>"Luna timed out. Movement stopped.",
        Problem.Invalid=>checkpoint ? "Couldn’t verify the movement decision." : "Couldn’t verify the visual response.",
        _=>"Luna unavailable. Local commands still work."
    };

    public async Task<string> RunAsync(string input,bool consent,CancellationToken token)
    {
        if (GameCommands.VisualIssue(input) is { } issue) return issue;
        if (!consent) return "Enable vision to use a visual command.";
        if (Interlocked.Exchange(ref started,1)!=0) return "This command has ended.";
        Check(token);
        await present("Looking at the game…",null,null);
        using var observed=await Capture(token).ConfigureAwait(false);
        var answer=await Ask(observed,input,null,token).ConfigureAwait(false);
        if (answer.Problem!=Problem.None) return Failure(answer.Problem);
        if (answer.Plan is not { } plan) return "No verified target.";
        if (plan.Kind is "unsupported" or "clarify") return plan.Evidence;
        if (!Scene.Permits(input,plan)) return "I’m unsure. Try a clearer target or action.";
        using var check=await Capture(token).ConfigureAwait(false);
        if (!Scene.SameView(observed,check,plan,clock.Milliseconds)) return "View changed. I stopped.";
        Check(token);
        if (plan.Kind=="act")
        {
            var tile=profile.Actions.SingleOrDefault(a=>a.Id==plan.ActionId && a.Verified);
            if (tile==null || !GameCommands.RequestedRole(input,tile)) return "That action needs a matching control.";
            bool sent=await send(new(tile.Id),check.Timestamp,token).ConfigureAwait(false);
            return sent ? $"Sent {tile.Label}. Check the game." : "Command blocked.";
        }
        await present($"Found {plan.Target}.",check,plan).ConfigureAwait(false);
        Check(token);
        if (plan.Kind=="locate") return $"Located {plan.Target}. No movement.";
        if (plan.After=="interact" && Interaction==null) return "Choose a verified interaction control first.";
        using var route=new Route(this,check,plan,token);
        return await route.Execute().ConfigureAwait(false);
    }
}
