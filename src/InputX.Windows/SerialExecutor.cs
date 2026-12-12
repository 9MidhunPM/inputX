using System.Runtime.CompilerServices;
using System.Runtime.InteropServices;
using InputX.Core;

[assembly: InternalsVisibleTo("InputX.Windows.Tests")]

namespace InputX.Windows;

public enum Delivery { Blocked, Sent, Holding, Fault }

internal interface IOutputPort
{
    bool Eligible(TargetLease target);
    bool Resolve(TargetLease target, Binding binding, out Stroke stroke);
    bool CanMove(TargetLease target);
    int Write(params Stroke[] events);
}

internal interface IDeadline { IDisposable Schedule(int ms, Action release); }
internal sealed class Deadline : IDeadline
{
    public IDisposable Schedule(int ms, Action release) => new Timer(_ => release(), null, ms, Timeout.Infinite);
}

[StructLayout(LayoutKind.Sequential)]
internal struct NativeInput
{
    public uint Type;
    public NativeUnion Data;
}

[StructLayout(LayoutKind.Explicit)]
internal struct NativeUnion
{
    [FieldOffset(0)] public KeyboardInput Key;
    [FieldOffset(0)] public MouseInput Mouse;
}
[StructLayout(LayoutKind.Sequential)]
internal struct KeyboardInput
{
    public ushort Virtual, Scan;
    public int Flags, Time;
    public nuint Extra;
}
[StructLayout(LayoutKind.Sequential)]
internal struct MouseInput
{
    public int X,Y,Data,Flags,Time;
    public nuint Extra;
}

internal readonly record struct Stroke(ushort Scan, bool Extended, int Mouse, bool Up, CameraMove? Move=null)
{
    public NativeInput Native() => Move is {Valid:true} motion ?
        new() { Type = 0, Data = new() { Mouse = new() { Flags = 1, X = motion.X, Y = motion.Y } } } :
        Mouse != 0 ?
        new() { Type = 0, Data = new() { Mouse = new() { Flags = Mouse << (Up ? 1 : 0) } } } :
        new() { Type = 1, Data = new() { Key = new() { Scan=Scan, Flags=8 | (Extended ? 1 : 0) | (Up ? 2 : 0) } } };
}

/// Only the executor owns synthetic downs. Stop revokes permission before waiting for this short native critical section.
internal sealed class SerialExecutor(IApprovalPolicy policy, IOutputPort port, IClock clock, IDeadline timer) : IStopSignal
{
    private readonly Lock gate = new();
    private Permit? active;
    private Stroke? owned;
    private IDisposable? deadline;
    private volatile bool fault;
    public bool Faulted => fault;
    public bool Holding { get { lock (gate) return active != null; } }
    public Delivery Send(Permit p,long? observed=null,CancellationToken token=default)
    {
        lock (gate)
        {
            if (fault) { policy.Stop(); return Delivery.Fault; }
            if (active != null || !policy.Consume(p)) return Delivery.Blocked;
            bool EligibleNow() => port.Eligible(p.Target) && clock.Milliseconds-p.Issued is >=0 and <=500 &&
                (!observed.HasValue || clock.Milliseconds-observed.Value is >=0 and <=250) &&
                policy.Current(p) && !token.IsCancellationRequested;
            try
            {
                if (token.IsCancellationRequested || !port.Eligible(p.Target)) return Block();
                if (p.Motion is { } motion)
                {
                    if (!motion.Valid || p.Tile!=null || !port.CanMove(p.Target) || !EligibleNow()) return Block();
                    if (port.Write(new Stroke(0,false,0,false,motion))!=1) return Fault();
                    policy.Finish(p);
                    return Delivery.Sent;
                }
                if (p.Tile?.Binding is not {Valid:true} binding || !port.Resolve(p.Target,binding,out var down))
                    return Block();
                var hold = binding.Mode == "hold";
                var up = down with { Up = true };
                var start = clock.Milliseconds;
                if (hold) deadline = timer.Schedule(binding.DurationMs, () => Release(p));
                if (!EligibleNow() || hold && clock.Milliseconds - start >= binding.DurationMs) return Block();
                int count = hold ? port.Write(down) : port.Write(down,up);
                if (count == 1) owned = up;
                if (count != (hold ? 1 : 2)) return Fault();
                if (!hold) { policy.Finish(p); return Delivery.Sent; }
                active = p;
                if (!policy.Current(p)) return Block();
                return Delivery.Holding;
            }
            catch { return Fault(); }
        }
    }

    private Delivery Block()
    {
        policy.Stop();
        ReleaseCore();
        return fault ? Delivery.Fault : Delivery.Blocked;
    }

    private Delivery Fault()
    {
        fault = true;
        return Block();
    }

    public void Stop()
    {
        policy.Stop();
        Lift();
    }
    public void Lift() { lock (gate) ReleaseCore(); }
    internal void Release(Permit p) { lock (gate) if (ReferenceEquals(active, p)) ReleaseCore(); }

    private void ReleaseCore()
    {
        deadline?.Dispose();
        deadline = null;
        if (owned is Stroke up)
        {
            owned = null;
            try { if (port.Write(up) != 1) fault = true; }
            catch { fault = true; }
        }
        if (fault) policy.Stop();
        if (active != null) policy.Finish(active);
        active = null;
    }
}
