namespace InputX.Core;

public interface IClock { long Milliseconds { get; } }
public readonly record struct RectI(int X, int Y, int Width, int Height)
{
    public bool Contains(int x, int y) => x >= X && y >= Y && x < (long)X + Width && y < (long)Y + Height;
}
public sealed record TargetLease(Guid Id, nint Window, int ProcessId, long Started, RectI Client, uint Dpi, nint Layout);
public enum PlayMode { Teach, Guide, Assist }
public readonly record struct Request(long Generation, long Sequence);
public interface IStopSignal { void Stop(); }
public interface IApprovalPolicy : IStopSignal
{
    long Generation { get; }
    bool Armed { get; }
    Permit? Direct(string id);
    Request BeginRequest();
    bool Preview(Request context, string id);
    Permit? Confirm(Request context);
    bool Consume(Permit permit);
    bool Current(Permit permit);
    void Finish(Permit permit);
}

/// A capability by reference. No serializable form of a permit is accepted.
public sealed class Permit
{
    internal Permit(long generation, long issued, TargetLease target, Tile tile, bool confirmed)
        => (Generation, Issued, Target, Tile, Confirmed) = (generation, issued, target, tile, confirmed);
    public long Generation { get; }
    public long Issued { get; }
    public TargetLease Target { get; }
    public Tile Tile { get; }
    public bool Confirmed { get; }
}

/// Each generation binds immutable target, profile, board and mode. No callbacks or I/O under this lock.
public sealed class ApprovalPolicy(IClock clock) : IApprovalPolicy
{
    private readonly Lock gate = new();
    private long generation, sequence;
    private bool armed, consumed;
    private Profile? profile;
    private TargetLease? target;
    private PlayMode mode;
    private Permit? permit;
    private Tile? preview;
    private Request? pending;

    public bool Armed { get { lock (gate) return armed; } }
    public long Generation { get { lock (gate) return generation; } }

    public void Configure(TargetLease selected, Profile reviewed, PlayMode value)
    {
        lock (gate)
        {
            Revoke();
            profile = null;
            target = selected;
            mode = value;
            profile = Profiles.Validate(reviewed);
        }
    }

    public bool Arm(bool stopReady, bool foreground)
    {
        lock (gate)
        {
            if (armed || permit != null) return false;
            Revoke();
            return armed = stopReady && foreground && mode == PlayMode.Assist && target is { Window: not 0 } &&
                target.Id != Guid.Empty && profile != null && profile.Actions.All(a => a.Verified);
        }
    }

    public Request BeginRequest()
    {
        lock (gate)
        {
            preview = null;
            var request = new Request(generation, ++sequence);
            pending = armed && permit == null ? request : null;
            return request;
        }
    }

    public void CancelRequest()
    {
        lock (gate) { pending = null; preview = null; }
    }

    public bool Preview(Request context, string id)
    {
        lock (gate)
        {
            if (!armed || pending != context || preview != null || permit != null) return false;
            preview = Resolve(id);
            if (preview == null) pending = null;
            return preview != null;
        }
    }

    public Permit? Confirm(Request context)
    {
        lock (gate) return pending == context && preview != null ? Issue(preview, true) : null;
    }

    public Permit? Direct(string id)
    {
        lock (gate) return preview != null ? null : Issue(Resolve(id), false);
    }

    private Tile? Resolve(string id) => profile?.Actions.SingleOrDefault(a => a.Verified && a.Id == id);

    private Permit? Issue(Tile? tile, bool confirmed)
    {
        if (!armed || permit != null || tile == null || target == null) return null;
        pending = null;
        preview = null;
        consumed = false;
        return permit = new(generation, clock.Milliseconds, target, tile, confirmed);
    }

    public bool Consume(Permit candidate)
    {
        lock (gate)
        {
            if (consumed || !Current(candidate) || clock.Milliseconds - candidate.Issued is < 0 or > 500) return false;
            return consumed = true;
        }
    }

    public bool Current(Permit candidate)
    {
        lock (gate) return armed && candidate != null && ReferenceEquals(candidate, permit) && generation == candidate.Generation;
    }

    public void Finish(Permit candidate)
    {
        lock (gate) if (ReferenceEquals(permit, candidate)) permit = null;
    }

    public void Stop() { lock (gate) Revoke(); }
    private void Revoke()
    {
        ++generation;
        armed = false;
        permit = null;
        pending = null;
        preview = null;
    }
}

public sealed class RecordingSink
{
    private long last;
    public bool FailNext { get; set; }
    public int Count { get; private set; }
    public Tile? Last { get; private set; }
    public bool Record(long gesture, Tile? tile)
    {
        if (gesture <= last) return false;
        last = gesture;
        if (FailNext) { FailNext = false; return false; }
        Last = tile;
        Count++;
        return true;
    }
}
