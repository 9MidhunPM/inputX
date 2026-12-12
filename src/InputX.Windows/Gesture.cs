namespace InputX.Windows;

public enum Phase { None, Pressed, Hold, Lift, Commit, Stop }

public sealed class Gesture
{
    private int owner;
    private string? action;
    private bool holding;
    public bool Active => action != null;
    public static bool Promoted(nint extraInfo) => ((long)extraInfo & 0xFFFFFF00L) == 0xFF515700L;

    public Phase Down(int id, string? hit, bool hold, bool stop)
    {
        if (stop) { Cancel(); return Phase.Stop; }
        if (Active || hit == null) return Phase.None;
        owner = id;
        action = hit;
        holding = hold;
        return hold ? Phase.Hold : Phase.Pressed;
    }

    public Phase Move(int id, string? hit) => owner == id && hit != action ? Cancel() : Phase.None;
    public Phase Up(int id, string? hit)
    {
        if (!Active || owner != id) return Phase.None;
        var commit = !holding && hit == action;
        var end = Cancel();
        return commit ? Phase.Commit : end;
    }

    public Phase Cancel()
    {
        action = null;
        var release = holding;
        holding = false;
        return release ? Phase.Lift : Phase.None;
    }
}
