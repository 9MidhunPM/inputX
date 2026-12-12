using InputX.Core;
using System.Runtime.InteropServices;

namespace InputX.Windows.Tests;

public class DispatchTests
{
    private sealed class Rig : IClock, IOutputPort, IDeadline
    {
        public long Milliseconds { get; set; }
        public bool Ready = true, Held, Focus = true;
        public int Checks, AllowChecks = 4, Due;
        public bool Camera=true;
        public bool CanMove(TargetLease target) => Camera && !Held;
        public Queue<int> Counts = new();
        public List<Stroke[]> Writes = [];
        public Action? Alarm;
        public bool Eligible(TargetLease target) => Ready && Focus && ++Checks <= AllowChecks;
        public bool Resolve(TargetLease target, Binding binding, out Stroke stroke)
        {
            stroke = new(30, false, 0, false);
            return !Held;
        }
        public int Write(params Stroke[] events)
        {
            Writes.Add(events);
            return Counts.Count > 0 ? Counts.Dequeue() : events.Length;
        }
        public IDisposable Schedule(int ms, Action release)
        {
            Due=ms; Alarm=release;
            return new Noop();
        }
        private sealed class Noop : IDisposable { public void Dispose() {} }
    }

    private readonly Rig rig = new();
    private readonly ApprovalPolicy policy;
    private readonly SerialExecutor executor;
    private readonly TargetLease lease = new(Guid.NewGuid(), 1, 2, 3, new(0,0,900,600), 96, 1);
    public DispatchTests()
    {
        policy = new(rig);
        executor = new(policy,rig,rig,rig);
    }
    private Permit Permit(int ms = 0)
    {
        var tile = new Tile("a_test","custom","Test","hand",[],new("A",ms == 0 ? "tap" : "hold",ms),"manual",true);
        policy.Configure(lease,new(1,"p_test","Example",1,[tile]),PlayMode.Assist);
        Assert.True(policy.Arm(true,true));
        return policy.Direct(tile.Id)!;
    }

    [Fact]
    public void ACameraCommandIsASingleRelativeMoveWithNoKeyRelease()
    {
        var tile = new Tile("a_test","custom","Test","hand",[],new("A","tap",0),"manual",true);
        policy.Configure(lease,new(1,"p_test","Example",1,[tile]),PlayMode.Assist,true);
        Assert.True(policy.Arm(true,true));
        var ticket=policy.BeginCommand(policy.Generation)!;
        var p=policy.Step(ticket,new(null,new(-9,0)))!;
        Assert.Equal(Delivery.Sent,executor.Send(p));
        var native=Assert.Single(Assert.Single(rig.Writes)).Native();
        Assert.Equal(0U,native.Type);
        Assert.Equal(-9,native.Data.Mouse.X);
        Assert.Equal(0,native.Data.Mouse.Y);
        Assert.Equal(1,native.Data.Mouse.Flags);
        rig.Camera=false;
        var blocked=policy.Step(ticket,new(null,new(0,8)))!;
        Assert.Equal(Delivery.Blocked,executor.Send(blocked));
        executor.Stop();
        Assert.Single(rig.Writes);
    }

    [Fact]
    public void CancellationBeforeTheLastGuardDoesNotWrite()
    {
        var p=Permit(200);
        using var interrupt=new CancellationTokenSource();
        interrupt.Cancel();
        Assert.Equal(Delivery.Blocked,executor.Send(p,null,interrupt.Token));
        Assert.Empty(rig.Writes);
    }

    [Fact]
    public void NativeShapeAndExtendedKeys()
    {
        Assert.Equal(40,Marshal.SizeOf<NativeInput>());
        Assert.Equal(8,Marshal.OffsetOf<NativeInput>(nameof(NativeInput.Data)).ToInt32());
        Assert.Equal(0xB, new Stroke(0x4D,true,0,true).Native().Data.Key.Flags);
        Assert.Equal(0x8, new Stroke(0x4D,false,0,false).Native().Data.Key.Flags);
    }

    [Fact]
    public void DoesNotConsumeAStaleScene()
    {
        var permit=Permit();
        rig.Milliseconds=251;
        Assert.Equal(Delivery.Blocked,executor.Send(permit,0));
        Assert.Empty(rig.Writes);
    }

    [Fact]
    public void PairedTapCannotReplay()
    {
        var permit = Permit();
        Assert.Equal(Delivery.Sent, executor.Send(permit));
        Assert.NotEqual(Delivery.Sent, executor.Send(permit));
        executor.Stop();
        var events = Assert.Single(rig.Writes);
        Assert.False(events[0].Up);
        Assert.True(events[1].Up);
    }

    [Fact]
    public void CheckFocusAtLastMomentAndRefuseHeldKeys()
    {
        rig.AllowChecks = 1;
        Assert.Equal(Delivery.Blocked, executor.Send(Permit()));
        Assert.False(policy.Armed);
        rig.AllowChecks = 10;
        rig.Held = true;
        Assert.Equal(Delivery.Blocked, executor.Send(Permit()));
        Assert.Empty(rig.Writes);
    }

    [Fact]
    public void StopBeforeDispatchCannotReleasePhysicalInput()
    {
        var permit = Permit(700);
        executor.Stop();
        Assert.NotEqual(Delivery.Holding, executor.Send(permit));
        Assert.Empty(rig.Writes);
    }

    [Theory]
    [InlineData(0,0,1)]
    [InlineData(1,0,2)]
    [InlineData(1,1,2)]
    public void ShortWriteFaultsAndOnlyReleasesOwned(int accepted,int released,int expected)
    {
        rig.Counts = new([accepted,released]);
        Assert.Equal(Delivery.Fault,executor.Send(Permit()));
        Assert.False(policy.Armed);
        Assert.Equal(expected,rig.Writes.Count);
        if (expected == 2) Assert.True(Assert.Single(rig.Writes[1]).Up);
        Assert.True(executor.Faulted);
        Assert.Equal(Delivery.Fault, executor.Send(Permit()));
        Assert.Equal(expected,rig.Writes.Count);
    }

    [Theory]
    [InlineData(true)]
    [InlineData(false)]
    public void HoldHasIndependentDeadlineAndOneRelease(bool stop)
    {
        var p = Permit(750);
        Assert.Equal(Delivery.Holding,executor.Send(p));
        Assert.InRange(rig.Due,1,750);
        Assert.Single(rig.Writes);
        if (stop) executor.Stop();
        rig.Milliseconds = 750;
        rig.Alarm!();
        executor.Lift();
        Assert.Equal(2,rig.Writes.Count);
        Assert.True(Assert.Single(rig.Writes[1]).Up);
        Assert.Equal(!stop,policy.Armed);
    }

    [Fact]
    public void OldTimerCannotReleaseNextPress()
    {
        executor.Send(Permit(250));
        var old=rig.Alarm!;
        executor.Lift();
        executor.Send(Permit(500));
        old();
        Assert.Equal(3,rig.Writes.Count);
        executor.Stop();
        Assert.Equal(4,rig.Writes.Count);
    }

    [Fact]
    public void LateCommandCompletionCannotLiftTheNextPress()
    {
        var old=Permit(200);
        Assert.Equal(Delivery.Holding,executor.Send(old));
        rig.Alarm!();
        var current=Permit(240);
        Assert.Equal(Delivery.Holding,executor.Send(current));
        executor.Release(old);
        Assert.True(executor.Holding);
        Assert.Equal(3,rig.Writes.Count);
        executor.Release(current);
        Assert.False(executor.Holding);
        Assert.Equal(4,rig.Writes.Count);
    }

    [Fact]
    public void FailedReleaseLatchesFault()
    {
        executor.Send(Permit(150));
        rig.Counts.Enqueue(0);
        executor.Lift();
        Assert.True(executor.Faulted);
        Assert.False(policy.Armed);
    }
}
