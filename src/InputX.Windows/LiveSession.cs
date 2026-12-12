using InputX.Core;

namespace InputX.Windows;

public sealed class LiveSession : IDisposable
{
    private readonly ApprovalPolicy policy;
    private readonly SerialExecutor executor;
    private readonly SafetyLoop listener;
    private readonly Targets targets;
    private readonly CommandFocus focus;
    private readonly Timer watchdog;
    private readonly Lock gate = new();
    private volatile bool invalid;
    private int disposed, checking;
    public TargetLease Lease { get; }
    public bool Armed => policy.Armed;
    public bool Ready => !invalid && !executor.Faulted && listener.Ready;
    public bool Faulted => executor.Faulted;
    public bool Holding => executor.Holding;
    public bool Foreground => targets.Foreground(Lease);
    public long Generation => policy.Generation;
    public event Action<string>? Stopped;
    public event Action? Switch;
    public event Action? ToggleBar;
    public LiveSession(IClock clock, Targets targets, TargetLease lease, Profile profile, PlayMode mode, int stopKey, int switchKey=0,
        nint editor=0, int commandKey=0)
    {
        Lease = lease;
        this.targets = targets;
        policy = new(clock);
        policy.Configure(lease,profile,mode,allowCommands:editor!=0 && commandKey!=0);
        executor = new(policy, new Win32Output(targets, () => Ready),clock,new Deadline());
        focus = new(lease.Window,editor);
        listener = new(lease,stopKey,switchKey,Revoke,SwitchPress,focus,commandKey,() =>
        {
            if (focus.Allows(Native.GetForegroundWindow())) ToggleBar?.Invoke();
        });
        watchdog = new(_ => Watch(),null,16,16);
    }
    private void Watch()
    {
        if (invalid || Interlocked.Exchange(ref checking,1) != 0) return;
        try
        {
            if (!targets.Matches(Lease)) Revoke("Window or layout changed. Select it again.", true);
            else if (executor.Faulted) Revoke("Input fault. Check for held keys.",true);
            else if (Armed && !focus.Allows(Native.GetForegroundWindow())) Stop("Focus lost. Input is off.");
        }
        finally { Volatile.Write(ref checking,0); }
    }
    private void SwitchPress()
    {
        if (executor.Holding) { Stop("Switch stopped the hold."); return; }
        if (Foreground && Ready) Switch?.Invoke();
    }

    public bool Arm()
    {
        lock (gate) return Ready && policy.Arm(listener.Ready, Foreground);
    }
    public bool BeginEditing()
    {
        lock (gate) return Ready && Armed && targets.Matches(Lease) && focus.Edit(Native.GetForegroundWindow());
    }
    public bool ReturnToTarget() => Ready && targets.Matches(Lease) && focus.ReturnToTarget();
    public CommandTicket? BeginCommand(long generation)
    {
        lock (gate)
        {
            if (!Ready || !Armed || Generation!=generation || !targets.Matches(Lease) ||
                !focus.Start(Native.GetForegroundWindow())) return null;
            var ticket=policy.BeginCommand(generation);
            if (ticket==null) focus.Finish();
            return ticket;
        }
    }
    public void EndCommand(CommandTicket ticket)
    {
        lock (gate) if (policy.EndCommand(ticket)) focus.Finish();
    }
    public async Task<bool> StepAsync(CommandTicket ticket, GameStep step, long? sceneTime, CancellationToken token)
    {
        token.ThrowIfCancellationRequested();
        using var registration=token.Register(()=>Stop("Command cancelled."));
        var permit=policy.Step(ticket,step);
        if (permit==null) return false;
        var result=executor.Send(permit,sceneTime,token);
        if (result is Delivery.Blocked or Delivery.Fault)
        {
            Revoke("Blocked. Check focus, held keys and pointer location.",result==Delivery.Fault);
            return false;
        }
        if (result==Delivery.Holding)
        {
            // The independent deadline releases the key even if this continuation or WPF stalls.
            await Task.Delay(permit.Tile!.Binding.DurationMs,token).ConfigureAwait(false);
            executor.Release(permit);
        }
        return !token.IsCancellationRequested && Ready && Armed && Generation==permit.Generation && Foreground;
    }
    public Delivery Direct(string id) => Send(policy.Direct(id));
    public Request BeginRequest() => policy.BeginRequest();
    public void Cancel() => policy.CancelRequest();
    public bool Preview(Request request,string id) => policy.Preview(request,id);
    public Delivery Confirm(Request request,long? observed=null) => Send(policy.Confirm(request),observed);

    private Delivery Send(Permit? permit,long? observed=null)
    {
        if (permit == null) return Delivery.Blocked;
        var result = executor.Send(permit,observed);
        if (result is Delivery.Blocked or Delivery.Fault)
            Revoke("Blocked. Check focus, held keys and pointer location.",result == Delivery.Fault);
        return result;
    }
    public void Lift() => executor.Lift();
    public void Stop(string reason) => Revoke(reason,false);
    private void Revoke(string reason,bool lost)
    {
        lock (gate)
        {
            if (invalid && !Armed) return;
            if (lost) invalid = true;
            executor.Stop();
            focus.Finish();
        }
        Stopped?.Invoke(executor.Faulted ? "Input fault. Check for stuck keys. Restart after checking." : reason);
    }
    public void Dispose()
    {
        if (Interlocked.Exchange(ref disposed,1) != 0) return;
        Revoke("Disarmed.",true);
        watchdog.Dispose();
        listener.Dispose();
    }
}
