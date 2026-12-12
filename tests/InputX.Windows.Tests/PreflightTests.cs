using System.Diagnostics;
using InputX.Core;

namespace InputX.Windows.Tests;

/// Opt-in local metadata and registration probe. Never activates, arms or writes to any target.
public class PreflightTests
{
    private sealed class Time : IClock { public long Milliseconds=>Environment.TickCount64; }

    public sealed class DeviceFactAttribute : FactAttribute
    {
        public DeviceFactAttribute()
        {
            if (Environment.GetEnvironmentVariable("INPUTX_PREFLIGHT")!="1") Skip="Run the isolated receiver preflight explicitly.";
        }
    }

    [DeviceFact]
    [Trait("Category","Device")]
    public void DisarmedReceiverAndShortcut()
    {
        var targets=new Targets();
        var windows=targets.List();
        Assert.True(windows.All(w=>w.Lease.ProcessId!=Environment.ProcessId));
        var pid=int.Parse(Environment.GetEnvironmentVariable("INPUTX_RECEIVER_PID")!);
        using var process=Process.GetProcessById(pid);
        Assert.Equal("InputX.InputReceiver",process.ProcessName);
        var target=Assert.Single(windows,w=>w.Lease.ProcessId==pid);
        Assert.True(targets.Matches(target.Lease));
        Assert.False(targets.Matches(target.Lease with { Started=0 }));
        var map=Profiles.Empty("Empty") with { Actions=[new("a_temp","custom","Check","hand",[],new("C","tap",0),"manual",false)] };
        using var session=new LiveSession(new Time(),targets,target.Lease,map,PlayMode.Teach,10);
        Assert.True(session.Ready);
        Assert.False(session.Armed);
        using var collision=new LiveSession(new Time(),targets,target.Lease,map,PlayMode.Teach,10);
        Assert.False(collision.Ready);
        Assert.False(collision.Armed);
    }
}
