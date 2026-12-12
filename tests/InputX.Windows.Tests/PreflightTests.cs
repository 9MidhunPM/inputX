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

    public sealed class ShortcutFactAttribute : FactAttribute
    {
        public ShortcutFactAttribute()
        {
            if (Environment.GetEnvironmentVariable("INPUTX_CHECK_CHORDS")!="1")
                Skip="Opt in to a registration check without pressing any shortcut.";
        }
    }

    [ShortcutFact]
    [Trait("Category","Device")]
    public void DefaultPlayChordsAreAvailableAndExclusive()
    {
        // No executor, window selection or key events. Listen only for the life of the test.
        var probe=new TargetLease(Guid.NewGuid(),0,Environment.ProcessId,0,default,96,0);
        var focus=new CommandFocus(0,0);
        SafetyLoop Register(int stop,int editor)=>new(probe,stop,0,(_,_)=>{},()=>{},focus,editor,()=>{});
        using (var stop=Register(10,0))
        {
            if (!stop.Ready)
            {
                using var alternate=Register(9,8);
                Assert.Fail(alternate.Ready ? "Ctrl+Shift+F10 is unavailable. The listener with F9 and F8 succeeded." :
                    "Unable to register Stop or the foreground listener.");
            }
        }
        using var pair=Register(10,8);
        Assert.True(pair.Ready,"Ctrl+Shift+F8 or the Stop shortcut is unavailable.");
        using var collision=Register(10,8);
        Assert.False(collision.Ready);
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
